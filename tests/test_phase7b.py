"""Chronological, versioned forecast review without optimistic pooling."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from osint_mundo.forecast_eval import calibration as review_forecasts
from osint_mundo.forecast_eval import daily_index_prior, model_version_for
from osint_mundo.storage import read_forecast_archive, record_snapshot

START = datetime(2026, 12, 1, tzinfo=timezone.utc)


def calibration(rows, as_of=START + timedelta(days=400)):
    return review_forecasts(rows, as_of=as_of)


def forecast(day, horizon=7, topic="sismo7", **changes):
    start = START + timedelta(days=day)
    end = start + timedelta(days=horizon)
    return {"id": f"{topic}-{day}", "created": start.isoformat(), "resolve_at": end.isoformat(),
            "resolved_at": end.isoformat(), "model_version": model_version_for(topic), "formula_version": 4,
            "horizon_days": horizon, "prob": .7, "baseline": .5, "outcome": 1, **changes}


def test_overlapping_windows_not_counted_as_independent_evidence():
    review = calibration([forecast(i) for i in range(30)])
    cohort = review["cohorts"][0]
    assert cohort["resolved"] == 30 and cohort["brier"] == .09
    assert cohort["non_overlapping"]["resolved"] == 5
    assert cohort["non_overlapping"]["excluded_overlap"] == 25
    assert cohort["sample"] == "limited" and cohort["skill"] is None
    assert not cohort["validated"]


def test_nonoverlap_selected_without_using_outcomes():
    rows = [forecast(0, outcome=None), forecast(1), forecast(7, outcome=None, indeterminate=True),
            forecast(8), forecast(14)]
    summary = calibration(list(reversed(rows)))["cohorts"][0]["non_overlapping"]
    assert summary["issued"] == 3 and summary["resolved"] == 1
    assert summary["overdue"] == 1 and summary["indeterminate"] == 1


def test_horizon_formula_model_and_country_not_pooled():
    rows = [forecast(0), forecast(1, horizon=1), forecast(2, formula_version=5),
            forecast(3, model_version=99), forecast(4, topic="pais1", country="PT"),
            forecast(5, topic="pais1", country="ES")]
    result = calibration(rows)
    assert len(result["cohorts"]) == 6 and result["legacy_count"] == 1
    assert result["groups"]["sismo7"]["mixed_cohorts"]
    assert result["groups"]["sismo7"]["brier"] is None
    assert result["groups"]["pais1"]["mixed_cohorts"]


def test_invalid_or_unverified_outcomes_do_not_count():
    rows = [forecast(0, resolved_at=None), forecast(1, resolved_at=START.isoformat()),
            forecast(2, outcome=True), forecast(3, prob=float("nan")), forecast(4, horizon_days=1),
            forecast(5, outcome=None, indeterminate=True), forecast(6, formula_version=None)]
    review = calibration(rows)
    cohort = review["cohorts"][0]
    assert cohort["resolved"] == 0 and cohort["unverified"] == 1
    assert cohort["invalid"] == 2 and cohort["indeterminate"] == 1
    assert review["excluded_records"] == 3 and cohort["brier"] is None


def test_descriptive_skill_and_intervals_only_for_selected_windows():
    # Phase 28: skill also needs outcome diversity (>=5 yes and >=5 no).
    review = calibration([forecast(i * 7, outcome=i % 2) for i in range(30)])
    selected = review["cohorts"][0]["non_overlapping"]
    assert selected["resolved"] == 30 and selected["sample"] == "descriptive"
    assert selected["positives"] == 15 and selected["negatives"] == 15
    assert selected["skill"] == -0.16 and selected["brier_delta"] == 0.04
    assert selected["bins"][3]["observed_rate_wilson95"] is not None
    assert selected["bins"][0]["observed_rate_wilson95"] is None
    assert not review["validated"]


def test_zero_reference_error_has_no_skill():
    cohort = calibration([forecast(i * 7, baseline=1) for i in range(30)])["cohorts"][0]
    assert cohort["non_overlapping"]["skill"] is None


def test_duplicate_issuance_cannot_inflate_sample():
    first = forecast(0)
    review = calibration([first, dict(first), forecast(1)])
    assert review["cohorts"][0]["resolved"] == 2
    review = calibration([first, {**first, "prob": .1}, forecast(1)])
    assert review["cohorts"][0]["resolved"] == 1 and review["conflicting_ids"] == 1


def test_daily_baseline_does_not_use_explicit_partial_observations():
    prior = START - timedelta(days=1)
    rows = [{"t": prior.isoformat(), "index": 40, "v": 4, "coverage": 100},
            {"t": (prior + timedelta(hours=5)).isoformat(), "index": 80, "v": 4, "coverage": 90},
            {"t": (prior + timedelta(hours=6)).isoformat(), "index": 90, "v": 4, "stale": ["news"]}]
    assert daily_index_prior(rows, START, 4) == [40]


def test_archive_rejects_changes_to_target_or_horizon():
    with TemporaryDirectory() as tmp:
        cache = Path(tmp) / "cache.json"
        original = forecast(0, topic="pais1", country="PT", outcome=None)
        record_snapshot(cache, {"forecasts": [original]})
        for altered in ({**original, "country": "ES", "outcome": 1},
                        {**original, "horizon_days": 1, "outcome": 1}):
            record_snapshot(cache, {"forecasts": [altered]})
        assert read_forecast_archive(cache)[0]["outcome"] is None



def test_future_issuance_and_future_resolution_excluded():
    rows = [forecast(0), forecast(1, outcome=None), forecast(30)]
    review = calibration(rows, as_of=START + timedelta(days=2))
    cohort = review["cohorts"][0]
    assert cohort["resolved"] == 0 and cohort["invalid"] == 1 and cohort["open"] == 1
    assert review["excluded_records"] == 1


def test_different_questions_with_same_prefix_separate():
    result = calibration([forecast(0, question="At least one event?"),
                          forecast(1, question="At least two events?")])
    assert len(result["cohorts"]) == 2 and result["groups"]["sismo7"]["brier"] is None
