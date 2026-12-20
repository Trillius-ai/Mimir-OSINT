"""Offline regression fixtures for humanitarian and seismic data."""
import unittest
from datetime import datetime, timezone

from osint_mundo.context import parse_indicator
from osint_mundo.humanitarian import API, FILTERS, parse_asylum
from osint_mundo.seismic import compare_catalogues, parse_catalog

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def feature(source, event_id, lat=38, lon=-9, seconds=0, mag=5):
    stamp = datetime.fromtimestamp(NOW.timestamp() + seconds, timezone.utc)
    props = {"mag": mag, "time": stamp.isoformat(), "flynn_region": "Test region",
             "unid": event_id}
    if source == "USGS":
        props.update(time=stamp.timestamp() * 1000, place="Test region",
                     url="https://earthquake.usgs.gov/earthquakes/eventpage/" + event_id,
                     tsunami=1)
    return {"id": event_id, "properties": props, "geometry": {"coordinates": [lon, lat, 10]}}


def catalogue(source, *features):
    return parse_catalog({"features": list(features)}, source, 40)


def eurostat():
    codes = {k: [v] for k, v in FILTERS.items()}
    codes.update(time=["2024", "2025"], geo=["PT", "EU27_2020"])
    # Force time ahead of geo to catch fixed dimension index assumptions.
    ids = ["time", "geo", *FILTERS]
    return {"id": ids, "size": [len(codes[k]) for k in ids],
            "dimension": {k: {"category": {"index": {x: i for i, x in enumerate(codes[k])}}}
                          for k in ids},
            "value": {"0": 100, "1": 500, "2": 0, "3": 600},
            "status": {"2": "p"}}


class SeismicTests(unittest.TestCase):
    def test_match(self):
        usgs = catalogue("USGS", feature("USGS", "a"))
        emsc = catalogue("EMSC", feature("EMSC", "b", lat=38.1, seconds=12, mag=5.2))
        result = compare_catalogues(usgs, emsc, NOW)
        match = result["matches"][0]
        self.assertEqual(match["relation"], "candidate_same_event")
        self.assertEqual(match["difference"]["seconds"], 12)
        self.assertEqual(match["difference"]["magnitude"], 0.2)
        self.assertTrue(match["usgs"]["tsunami"])
        self.assertIn("eventid=b", match["emsc"]["url"])

    def test_ambiguous_pairs_are_excluded(self):
        a = catalogue("USGS", feature("USGS", "a"), feature("USGS", "aa", seconds=5))
        b = catalogue("EMSC", feature("EMSC", "b"))
        result = compare_catalogues(a, b, NOW)
        self.assertEqual(result["matches"], [])
        self.assertEqual(result["ambiguous"], 2)

    def test_distant_events_and_aftershocks(self):
        a = catalogue("USGS", feature("USGS", "a"))
        for kwargs in ({"lat": 39}, {"seconds": 50}, {"mag": 5.7}):
            b = catalogue("EMSC", feature("EMSC", "b", **kwargs))
            self.assertFalse(compare_catalogues(a, b, NOW)["matches"])

    def test_dateline(self):
        a = catalogue("USGS", feature("USGS", "a", lat=0, lon=179.9))
        b = catalogue("EMSC", feature("EMSC", "b", lat=0, lon=-179.9))
        self.assertLess(compare_catalogues(a, b, NOW)["matches"][0]["difference"]["km"], 23)

    def test_unavailable_not_empty(self):
        result = compare_catalogues(None, [], NOW)
        self.assertEqual(result["sources"], {"USGS": "unavailable", "EMSC": "ok"})
        self.assertEqual(result["counts"], {"USGS": None, "EMSC": 0})
        self.assertEqual(result["matches"], [])

    def test_malformed_and_duplicate_records(self):
        valid = feature("USGS", "a")
        invalid = feature("USGS", "b", lat=91)
        self.assertEqual(len(catalogue("USGS", invalid, valid, valid)), 1)
        with self.assertRaises(ValueError):
            catalogue("USGS", invalid)
        with self.assertRaises(ValueError):
            parse_catalog({}, "USGS", 40)

    def test_nonfinite_values(self):
        with self.assertRaises(ValueError):
            catalogue("EMSC", feature("EMSC", "b", mag=float("nan")))


class HumanitarianTests(unittest.TestCase):
    def test_eurostat_applicant_dimension(self):
        # Live API dimension is applicant=FRST; asyl_app/FST_APP returns no cube.
        self.assertEqual(FILTERS["applicant"], "FRST")
        self.assertIn("&applicant=FRST&", API)
        self.assertNotIn("asyl_app", API)

    def test_latest_by_region_zero_and_flags(self):
        rows = {r["region"]: r for r in parse_asylum(eurostat())}
        self.assertEqual(rows["PRT"]["value"], 0)
        self.assertEqual(rows["PRT"]["flag"], "p")
        self.assertEqual(rows["EUU"]["value"], 600)
        self.assertEqual(rows["PRT"]["year"], "2025")

    def test_missing_not_zero_and_dense_values(self):
        data = eurostat()
        data["value"] = [100, 500, None, 600]
        rows = {r["region"]: r for r in parse_asylum(data)}
        self.assertEqual(rows["PRT"]["year"], "2024")
        self.assertEqual(rows["PRT"]["value"], 100)

    def test_reject_wrong_demographic_slice(self):
        data = eurostat()
        data["dimension"]["sex"]["category"]["index"] = {"M": 0}
        with self.assertRaises(ValueError):
            parse_asylum(data)

    def test_reject_wrong_cube(self):
        data = eurostat()
        data["size"][0] = 10000000
        with self.assertRaises(ValueError):
            parse_asylum(data)

    def test_world_bank_archived_indicator_not_requested(self):
        # SM.POP.REFG was archived by the World Bank (API message id 175,
        # revalidated 2026-12-20); it must not be requested again.
        from osint_mundo.context import INDICATORS
        self.assertNotIn("SM.POP.REFG", INDICATORS)

    def test_world_bank_error_payload_rejected(self):
        payload = [{"message": [{"id": "175", "key": "Invalid format",
                                 "value": "The indicator was not found."}]}]
        with self.assertRaises(ValueError):
            parse_indicator(payload, "SM.POP.TOTL")
