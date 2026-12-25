"""Fase 28: calibração por versão/horizonte com abstinência explícita."""
from datetime import datetime, timedelta, timezone

from osint_mundo.forecast_eval import THRESHOLDS, calibration

START = datetime(2026, 12, 1, tzinfo=timezone.utc)


def forecast(day, horizon=7, topic="sismo7", **changes):
    start = START + timedelta(days=day)
    end = start + timedelta(days=horizon)
    return {"id": f"{topic}-{day}", "created": start.isoformat(), "resolve_at": end.isoformat(),
            "resolved_at": end.isoformat(), "model_version": 2, "formula_version": 5,
            "horizon_days": horizon, "prob": .7, "baseline": .5, "outcome": 1, **changes}


def review(rows):
    return calibration(rows, as_of=START + timedelta(days=900))


def test_all_same_outcome_abstains_despite_30_windows():
    cohort = review([forecast(i * 7) for i in range(30)])["cohorts"][0]
    selected = cohort["non_overlapping"]
    assert selected["resolved"] == 30 and selected["positives"] == 30
    assert cohort["verdict"] == "abstain"
    assert cohort["abstain_reasons"] == ["negatives"]
    assert cohort["remaining_to_descriptive"] == {"windows": 0, "positives": 0, "negatives": 5}
    assert selected["skill"] is None
    assert selected["expected_calibration_error"] is None
    assert selected["brier_delta_ci95_illustrative"] is None
    # Raw Brier stays visible with its denominator; only the claim abstains.
    assert selected["brier"] == .09 and selected["baseline"] == .25


def test_descriptive_with_diversity_has_ece_and_delta_interval():
    cohort = review([forecast(i * 7, outcome=i % 2) for i in range(30)])["cohorts"][0]
    selected = cohort["non_overlapping"]
    assert cohort["verdict"] == "descriptive" and cohort["abstain_reasons"] == []
    assert selected["base_rate"] == .5 and selected["mean_probability"] == .7
    assert selected["calibration_in_the_large"] == .2
    assert selected["expected_calibration_error"] == .2
    low, high = selected["brier_delta_ci95_illustrative"]
    assert low < selected["brier_delta"] < high
    assert not cohort["validated"]


def test_reviewable_never_auto_validates():
    result = review([forecast(i * 7, outcome=i % 2) for i in range(100)])
    cohort = result["cohorts"][0]
    assert cohort["verdict"] == "reviewable"
    assert cohort["sample"] == "reviewable"
    assert not cohort["validated"] and not result["validated"]
    assert result["verdict_counts"] == {"abstain": 0, "descriptive": 0, "reviewable": 1}
    assert result["thresholds"] == THRESHOLDS
    assert result["evaluation_version"] == 4


def test_version_and_horizon_cohorts_judged_separately():
    rows = ([forecast(i * 7, outcome=i % 2) for i in range(30)]
            + [forecast(-1000 + i * 7, outcome=1, formula_version=4) for i in range(30)]
            + [forecast(i, horizon=1, topic="pais1", country="PT", outcome=i % 2)
               for i in range(30)])
    result = review(rows)
    by_key = {(c["formula_version"], c["horizon_days"]): c for c in result["cohorts"]}
    assert by_key[(5, 7.0)]["verdict"] == "descriptive"
    assert by_key[(4, 7.0)]["verdict"] == "abstain"
    assert by_key[(5, 1.0)]["verdict"] == "descriptive"
    assert result["verdict_counts"] == {"abstain": 1, "descriptive": 2, "reviewable": 0}


def test_zero_baseline_error_abstains_with_reason():
    cohort = review([forecast(i * 7, outcome=1, baseline=1) for i in range(30)])["cohorts"][0]
    assert cohort["verdict"] == "abstain"
    assert "baseline_zero_error" in cohort["abstain_reasons"]
    assert cohort["non_overlapping"]["skill"] is None


def test_small_sample_reports_exact_shortfall():
    cohort = review([forecast(i * 7, outcome=i % 2) for i in range(4)])["cohorts"][0]
    assert cohort["verdict"] == "abstain"
    assert cohort["remaining_to_descriptive"] == {"windows": 26, "positives": 3, "negatives": 3}
