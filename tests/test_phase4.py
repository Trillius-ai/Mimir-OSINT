"""Forecast windows, calibration, durable issuance and advisory notices."""
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from osint_mundo import forecast
from osint_mundo.forecast_eval import (
    calibration,
    daily_index_prior,
    earthquake_observation,
    model_version_for,
    seismic_outcome,
)
from osint_mundo.history import FORMULA_VERSION
from osint_mundo.notices import update_notices
from osint_mundo.storage import read_forecast_archive, record_snapshot

START = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
END = START + timedelta(days=7)


def issuance(prefix="sismo7", **changes):
    return {"id": prefix + "-2026-12-01", "created": START.isoformat(),
            "resolve_at": END.isoformat(), "model_version": model_version_for(prefix),
            "formula_version": FORMULA_VERSION, "prob": .7, "baseline": .5,
            "outcome": None, **changes}


def observation(t, events=(), complete=True):
    return {"t": t.isoformat(), **earthquake_observation(
        [{"time": x.isoformat(), "mag": 6.1} for x in events], t.isoformat(), complete)}


def entry(t, score=40, coverage=100, version=FORMULA_VERSION):
    return {"t": t.isoformat(), "index": score, "coverage": coverage,
            "v": version, "stale": [] if coverage == 100 else ["war"]}


class WindowTests(unittest.TestCase):
    def test_preissue_and_postdeadline_excluded(self):
        rows = [observation(START + timedelta(hours=1), [START - timedelta(hours=1)], False),
                observation(END + timedelta(hours=1), [END + timedelta(minutes=5)], False)]
        self.assertIsNone(seismic_outcome(issuance(), rows))

    def test_event_at_deadline_counts_even_in_incomplete_feed(self):
        self.assertEqual(seismic_outcome(issuance(), [observation(END, [END], False)]), 1)

    def test_complete_coverage_no_event(self):
        rows = [observation(START + timedelta(days=i)) for i in range(1, 8)]
        self.assertEqual(seismic_outcome(issuance(), rows), 0)

    def test_gap_is_not_a_negative(self):
        rows = [observation(START + timedelta(days=i)) for i in (1, 2, 4, 5, 6, 7)]
        self.assertIsNone(seismic_outcome(issuance(), rows))
        rows.append(observation(START + timedelta(days=3), complete=False))
        self.assertIsNone(seismic_outcome(issuance(), rows))

    def test_incomplete_legacy_observation_not_negative(self):
        rows = [{"t": END.isoformat(), "m6": 0}]
        self.assertIsNone(seismic_outcome(issuance(), rows))

    def test_utc_daily_baseline_uses_only_latest_prior_observation(self):
        rows = [entry(START - timedelta(days=1, hours=2), 20),
                entry(START - timedelta(days=1), 35),
                entry(START - timedelta(hours=1), 90),
                entry(START - timedelta(days=2), 99, version=1)]
        self.assertEqual(daily_index_prior(rows, START, FORMULA_VERSION), [35])

    def test_index_formula_change_makes_forecast_indeterminate(self):
        f = issuance("tensao7", formula_version=1)
        with patch.object(forecast, "state", {"forecasts": [f]}):
            forecast.update_forecasts(END, 70, [], [], [], {"provisional": False})
            self.assertFalse(f.get("indeterminate", False))  # fase34: espera observação arquivada
            forecast.update_forecasts(END + timedelta(hours=73), 70, [], [], [], {"provisional": False})
        self.assertTrue(f["indeterminate"])
        self.assertIsNone(f["outcome"])

    def test_missing_coverage_waits_then_expires(self):
        f = issuance()
        with patch.object(forecast, "state", {"forecasts": [f]}):
            forecast.update_forecasts(END, 50, [], [], [], {}, quake_complete=False)
            self.assertFalse(f.get("indeterminate", False))
            forecast.update_forecasts(END + timedelta(hours=73), 50, [], [], [], {}, quake_complete=False)
        self.assertTrue(f["indeterminate"])
        self.assertIsNone(f["outcome"])


class ArchiveTests(unittest.TestCase):
    def test_calibration_excludes_legacy_and_reports_bins(self):
        f = issuance(outcome=1, resolved_at=END.isoformat())
        old = issuance("old", model_version=1, outcome=1)
        c = calibration([f, old, issuance("sismo7", id="sismo7-other", indeterminate=True)])
        g = c["groups"]["sismo7"]
        self.assertEqual(c["legacy_count"], 1)
        self.assertEqual(g["resolved"], 1)
        self.assertEqual(g["indeterminate"], 1)
        self.assertEqual(g["brier"], .09)
        self.assertEqual(g["baseline"], .25)
        self.assertEqual(g["bins"][3]["observed_rate"], 1)
        self.assertEqual(g["sample"], "limited")

    def test_archive_preserves_issuance_and_terminal_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "data" / "cache.json"
            f = issuance()
            record_snapshot(cache, {"forecasts": [f]})
            record_snapshot(cache, {"forecasts": [{**f, "prob": .9, "outcome": 0}]})
            self.assertIsNone(read_forecast_archive(cache)[0]["outcome"])
            result = record_snapshot(cache, {"forecasts": [{**f, "outcome": 1, "resolved_at": END.isoformat()}]})
            record_snapshot(cache, {"forecasts": [{**f, "outcome": 0}]})
            saved = read_forecast_archive(cache)[0]
            self.assertEqual(saved["prob"], .7)
            self.assertEqual(saved["outcome"], 1)
            self.assertEqual(saved["brier"], .09)
            self.assertEqual(result["groups"]["sismo7"]["resolved"], 1)

    def test_archive_empty_or_legacy_db(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache.json"
            self.assertEqual(read_forecast_archive(cache), [])
            record_snapshot(cache, {"history": []})
            self.assertEqual(read_forecast_archive(cache), [])


class NoticeTests(unittest.TestCase):
    def test_deduplicate_and_clear_quality_episode(self):
        a = update_notices([entry(START, coverage=60)])
        b = update_notices([entry(START + timedelta(minutes=30), coverage=70)], a)
        self.assertEqual(len(b["events"]), 1)
        c = update_notices([entry(START + timedelta(hours=1), coverage=90)], b)
        self.assertEqual([x["status"] for x in c["events"]], ["active", "cleared"])

    def test_index_rise_same_formula_and_full_coverage(self):
        a = update_notices([entry(START), entry(START + timedelta(days=1), 52)])
        self.assertTrue(a["active"]["index_rise"])
        self.assertEqual(a["events"][0]["change"], 12)
        for ref in (entry(START, coverage=75), entry(START, version=1)):
            b = update_notices([ref, entry(START + timedelta(days=1), 52)])
            self.assertFalse(b["comparison_available"])
            self.assertFalse(b["events"])

    def test_missing_reference_does_not_clear_active_episode(self):
        a = update_notices([entry(START), entry(END - timedelta(days=6), 55)])
        b = update_notices([entry(END, 40, 50)], a)
        self.assertTrue(b["active"]["index_rise"])
        self.assertFalse(b["comparison_available"])
