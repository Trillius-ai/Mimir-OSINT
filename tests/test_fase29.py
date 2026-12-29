"""Fase 29: features point-in-time, shadow pré-registado e log loss.

Nenhum teste aqui afirma precisão: o shadow é uma hipótese registada na
emissão para ser julgada só quando o seu subconjunto passar sozinho os
limiares da fase 28. prob/baseline golden são os da fórmula anterior.
"""
import copy
from datetime import datetime, timedelta, timezone

from osint_mundo import forecast
from osint_mundo.forecast_eval import EVALUATION_VERSION, LOG_LOSS_EPSILON, calibration
from osint_mundo.history import FORMULA_VERSION
from osint_mundo.storage import read_forecast_archive, record_snapshot
from osint_mundo.validate import validate_state

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
START = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _golden_state():
    daily = [{"t": (NOW - timedelta(days=8 - i)).isoformat(), "index": value,
              "v": FORMULA_VERSION, "countries": {}, "m6": 0}
             for i, value in enumerate([60, 60, 60, 60, 40, 40, 40, 40])]
    return {
        "forecast_observations": daily,
        "tension": {"detail": {"war_escalation": 1.4, "war24_events": 100,
                               "markets_drawdown": 20, "news_share30": 10}},
        "composite": {"hot": 2},
        "signal_series": [{"oil": 70}],
        "backfill": {"m6_per_day": 0.2, "days": 180, "m6_total": 36,
                     "from": "2026-06-30", "to": "2026-12-26"},
    }


def _issue(state, monkeypatch):
    monkeypatch.setattr(forecast, "state", state)
    forecast.update_forecasts(
        NOW, 60, [], [], [{"country": "Xland"}] * 3,
        {"provisional": False, "stale": []}, quake_complete=True)
    return {f["id"].split("-")[0]: f for f in state["forecasts"]}


def test_golden_prob_baseline_unchanged_with_features_and_shadow(monkeypatch):
    issued = _issue(_golden_state(), monkeypatch)
    # Golden da fórmula pré-fase-29, calculado à mão a partir das entradas.
    expected = {
        "tensao7": (0.639, 0.5, 0.5695),
        "sismo7": (0.753, 0.753, 0.753),
        # Fase 34: shrinkage 50% para baseline empírica (=constante sem prior)
        "petroleo7": (0.37, 0.30, 0.335),
        "composto7": (0.33, 0.25, 0.29),
        "pais1": (0.645, 0.5, 0.5725),
        "guerra7": (0.33, 0.3, 0.315),
        "drawdown7": (0.475, 0.2, 0.3375),
    }
    assert set(issued) == set(expected)
    for topic, (prob, baseline, shadow) in expected.items():
        f = issued[topic]
        assert (f["prob"], f["baseline"]) == (prob, baseline), topic
        assert f["shadow_version"] == 1
        assert f["shadow_probs"] == {"ensemble_mean": shadow}, topic
        assert isinstance(f["features"], dict) and f["features"], topic
    # Fase 30 acrescenta quality/contexto às features; os valores
    # específicos da pergunta e as probs golden ficam iguais.
    for key, value in {"index": 60, "index_threshold": 50, "base_rate": 0.5,
                       "base_rate_source": "daily_index_prior", "daily_n": 8,
                       "daily_above_threshold_n": 4}.items():
        assert issued["tensao7"]["features"][key] == value
    assert issued["sismo7"]["features"]["rate_source"] == "backfill_m6_per_day"
    assert issued["sismo7"]["features"]["backfill_days"] == 180
    assert issued["sismo7"]["features"]["backfill_from"] == "2026-06-30"
    assert issued["petroleo7"]["features"]["composite_hot"] == 2
    assert issued["guerra7"]["features"]["war_escalation"] == 1.4
    assert issued["drawdown7"]["features"]["markets_drawdown"] == 20
    assert "quota30" not in issued  # aposentada na fase 31
    assert issued["pais1"]["features"]["country_events_today"] == 3


def test_features_and_shadow_are_deterministic(monkeypatch):
    first = _issue(_golden_state(), monkeypatch)
    second = _issue(_golden_state(), monkeypatch)
    assert first == second


def test_absent_composite_hot_is_none_not_zero(monkeypatch):
    state = {"tension": {"detail": {"war24_events": 50, "markets_drawdown": 20,
                                    "news_share30": 10}},
             "signal_series": [{"oil": 70}]}
    issued = _issue(state, monkeypatch)
    # A fórmula histórica usa 0 e a prob não muda; a feature crua é None.
    assert issued["petroleo7"]["prob"] == 0.30
    assert issued["composto7"]["prob"] == 0.25
    for topic in ("petroleo7", "composto7"):
        assert issued[topic]["features"]["composite_hot"] is None
        assert issued[topic]["features"]["composite_hot_used"] == 0
    # Proveniência de fallback explícita, denominadores a zero medidos.
    assert issued["tensao7"]["features"]["base_rate_source"] == "fallback_constant"
    assert issued["tensao7"]["features"]["daily_n"] == 0
    assert issued["sismo7"]["features"]["rate_source"] == "fallback_constant"
    assert issued["sismo7"]["features"]["backfill_m6_per_day"] is None
    assert issued["sismo7"]["features"]["backfill_days"] is None
    assert issued["guerra7"]["features"]["war_escalation"] is None
    assert issued["guerra7"]["features"]["war_escalation_used"] == 1
    assert issued["guerra7"]["prob"] == 0.3


def _row(day, horizon=7, topic="petroleo7", **changes):
    start = START + timedelta(days=day)
    end = start + timedelta(days=horizon)
    return {"id": f"{topic}-{day}", "created": start.isoformat(),
            "resolve_at": end.isoformat(), "resolved_at": end.isoformat(),
            "model_version": 2, "formula_version": FORMULA_VERSION,
            "horizon_days": horizon, "prob": .7, "baseline": .5,
            "outcome": 1, **changes}


def _shadow_row(day, **changes):
    return _row(day, shadow_version=1, shadow_probs={"ensemble_mean": .6}, **changes)


def _cohort(rows, as_of=None):
    result = calibration(rows, as_of=as_of or START + timedelta(days=900))
    assert result["evaluation_version"] == EVALUATION_VERSION == 9
    assert result["validated"] is False
    assert result["log_loss_epsilon"] == LOG_LOSS_EPSILON == 1e-6
    return result["cohorts"][0]


def test_legacy_without_shadow_has_none_metrics_never_zero():
    cohort = _cohort([_row(i * 7, outcome=i % 2) for i in range(30)])
    shadow = cohort["shadow"]
    assert shadow["n"] == 0 and shadow["distinct_n"] == 0
    assert shadow["brier"] is None and shadow["log_loss"] is None
    assert shadow["model_brier"] is None and shadow["model_log_loss"] is None
    assert shadow["brier_delta"] is None
    assert shadow["brier_delta_ci95_illustrative"] is None
    assert shadow["verdict"] == "abstain"
    assert shadow["abstain_reasons"][0] == "no_shadow"
    assert shadow["validated"] is False
    # Log loss cru do modelo/baseline com denominador e clip declarado.
    selected = cohort["non_overlapping"]
    assert selected["log_loss"] == .7803
    assert selected["baseline_log_loss"] == .6931
    assert selected["log_loss_n"] == 30
    assert selected["log_loss_epsilon"] == 1e-6


def test_shadow_synthetic_30_windows_delta_matches_hand_calculation():
    cohort = _cohort([_shadow_row(i * 7, outcome=i % 2) for i in range(30)])
    shadow = cohort["shadow"]
    # À mão: shadow .6 -> Brier (.16+.36)/2=.26; modelo .7 -> (.09+.49)/2=.29.
    assert shadow["n"] == 30 and shadow["distinct_n"] == 30
    assert shadow["positives"] == 15 and shadow["negatives"] == 15
    assert shadow["brier"] == .26 and shadow["model_brier"] == .29
    assert shadow["brier_delta"] == -.03
    assert shadow["log_loss"] == .7136 and shadow["model_log_loss"] == .7803
    assert shadow["brier_delta_ci95_illustrative"] == [-.0664, .0064]
    assert shadow["verdict"] == "descriptive"
    assert shadow["abstain_reasons"] == []
    assert shadow["validated"] is False
    # O bloco vive nas mesmas janelas não sobrepostas da coorte.
    assert cohort["non_overlapping"]["shadow"] == shadow


def test_shadow_same_outcome_abstains_despite_30_windows():
    cohort = _cohort([_shadow_row(i * 7, outcome=1) for i in range(30)])
    shadow = cohort["shadow"]
    assert shadow["n"] == 30 and shadow["positives"] == 30
    assert shadow["verdict"] == "abstain"
    assert shadow["abstain_reasons"] == ["negatives"]
    assert shadow["brier_delta_ci95_illustrative"] is None
    assert shadow["validated"] is False


def test_identical_shadow_sismo_has_no_delta():
    rows = [_row(i * 7, topic="sismo7", prob=.753, baseline=.753,
                 shadow_version=1, shadow_probs={"ensemble_mean": .753},
                 outcome=i % 2) for i in range(30)]
    shadow = _cohort(rows)["shadow"]
    assert shadow["n"] == 30 and shadow["distinct_n"] == 0
    assert shadow["brier"] == shadow["model_brier"]
    assert shadow["brier_delta"] is None
    assert shadow["brier_delta_ci95_illustrative"] is None
    assert shadow["verdict"] == "abstain"
    assert shadow["abstain_reasons"] == ["identical"]


def test_log_loss_clip_is_declared_and_finite():
    cohort = _cohort([_row(0, prob=1, baseline=0, outcome=0)])
    selected = cohort["non_overlapping"]
    assert selected["log_loss"] == 13.8155  # -log(1e-6)
    assert selected["log_loss_n"] == 1
    assert selected["log_loss_epsilon"] == 1e-6


def test_resolution_rate_exact_and_none_without_due():
    rows = [
        _row(0, outcome=1),
        _row(7, outcome=None, indeterminate=True),
        _row(14, outcome=None, resolved_at=None),
        _row(28, outcome=None, resolved_at=None),
    ]
    cohort = _cohort(rows, as_of=START + timedelta(days=30))
    assert cohort["resolved"] == 1 and cohort["indeterminate"] == 1
    assert cohort["overdue"] == 1 and cohort["open"] == 1
    assert cohort["due"] == 3
    assert cohort["resolution_rate"] == .3333
    assert cohort["non_overlapping"]["due"] == 3
    assert cohort["non_overlapping"]["resolution_rate"] == .3333

    open_only = _cohort([_row(28, outcome=None, resolved_at=None)],
                         as_of=START + timedelta(days=30))
    assert open_only["due"] == 0
    assert open_only["resolution_rate"] is None


def test_archive_rejects_features_shadow_conflict_and_keeps_terminal(tmp_path):
    cache = tmp_path / "cache.json"
    issued = _row(0, outcome=None, resolved_at=None,
                  features={"composite_hot": None, "composite_hot_used": 0},
                  shadow_version=1, shadow_probs={"ensemble_mean": .6})
    record_snapshot(cache, {"forecasts": [issued]})
    conflicting = copy.deepcopy(issued)
    conflicting["features"] = {"composite_hot": 9, "composite_hot_used": 9}
    conflicting["outcome"] = 1
    conflicting["resolved_at"] = (START + timedelta(days=7)).isoformat()
    record_snapshot(cache, {"forecasts": [conflicting]})
    saved = read_forecast_archive(cache)[0]
    assert saved["outcome"] is None
    assert saved["features"]["composite_hot"] is None

    conflicting_shadow = copy.deepcopy(issued)
    conflicting_shadow["shadow_probs"] = {"ensemble_mean": .9}
    conflicting_shadow["outcome"] = 1
    conflicting_shadow["resolved_at"] = (START + timedelta(days=7)).isoformat()
    record_snapshot(cache, {"forecasts": [conflicting_shadow]})
    assert read_forecast_archive(cache)[0]["outcome"] is None

    resolved = copy.deepcopy(issued)
    resolved["outcome"] = 1
    resolved["resolved_at"] = (START + timedelta(days=7)).isoformat()
    record_snapshot(cache, {"forecasts": [resolved]})
    saved = read_forecast_archive(cache)[0]
    assert saved["outcome"] == 1 and saved["shadow_probs"] == {"ensemble_mean": .6}

    # Terminal preservado mesmo perante conflito posterior.
    record_snapshot(cache, {"forecasts": [conflicting]})
    saved = read_forecast_archive(cache)[0]
    assert saved["outcome"] == 1
    assert saved["features"]["composite_hot"] is None


def test_validate_shadow_and_features_ranges():
    good = {"forecasts": [{"prob": .7, "baseline": .5, "outcome": None,
                           "shadow_version": 1,
                           "shadow_probs": {"ensemble_mean": .6},
                           "features": {"composite_hot": None,
                                        "rate_source": "fallback_constant",
                                        "daily_n": 0}}]}
    errors = [i for i in validate_state(good, NOW)["issues"] if i["level"] == "erro"]
    assert errors == []

    for mutation in (
            {"shadow_probs": {"ensemble_mean": 1.2}},
            {"shadow_probs": {"ensemble_mean": .9}},  # incoerente com .7/.5
            {"shadow_version": 0},
            {"features": {"x": float("inf")}},
            {"features": {"x": float("nan")}},
            {"features": [1, 2]},
    ):
        bad = copy.deepcopy(good)
        bad["forecasts"][0].update(mutation)
        result = validate_state(bad, NOW)
        assert result["ok"] is False, mutation
        assert any("shadow" in i["message"] or "features" in i["message"]
                   for i in result["issues"]), mutation
