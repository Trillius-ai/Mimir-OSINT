"""Fase 30: candidatos registados, degradação declarada, quota suspensa.

Nenhum teste afirma precisão: validated=false sempre, ausência nunca é
zero, e probs golden das perguntas não bumpadas ficam iguais.
"""
from datetime import datetime, timedelta, timezone

from osint_mundo import backfill as backfill_mod
from osint_mundo import forecast
from osint_mundo.forecast_eval import calibration, model_version_for
from osint_mundo.history import FORMULA_VERSION
from osint_mundo.source_cache import cache_fresh, record_cache
from osint_mundo.validate import validate_state

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)


def _state(**changes):
    daily = [{"t": (NOW - timedelta(days=8 - i)).isoformat(), "index": v,
              "v": FORMULA_VERSION, "countries": {}, "m6": 0}
             for i, v in enumerate([60, 60, 60, 60, 40, 40, 40, 40])]
    state = {
        "forecast_observations": daily,
        "tension": {"detail": {"war_escalation": 1.4, "war24_events": 100,
                               "markets_drawdown": 20, "news_share30": 10,
                               "gdelt_age_hours": 181.2, "gdelt_weight_factor": 0.25}},
        "composite": {"hot": 2},
        "signal_series": [{"oil": 70}],
        "backfill": {"m6_per_day": 0.2, "days": 180, "window_days": 180,
                     "m6_total": 36, "from": "2026-06-30", "to": "2026-12-26",
                     "fetched_at": "2026-12-26T00:00:00+00:00"},
        "cyber_kev": {"total": 1500, "new7": 9, "new30": 40, "baseline_week": 7,
                      "ratio": 1.29, "ransomware30": 3,
                      "fetched_at": (NOW - timedelta(hours=1)).timestamp()},
        "ioda": [{"country": "A", "score": 90000}, {"country": "B", "score": 10}],
        "ioda_fetched_at": (NOW - timedelta(minutes=30)).timestamp(),
    }
    state.update(changes)
    return state


DEGRADED = {"provisional": True, "coverage": 96.2, "stale": ["news"],
            "carried": [], "unavailable": [], "degraded": {"news": 0.25},
            "headline_domains": 6, "headline_top_domain_share": 0.2}
COMPLETE = {"provisional": False, "coverage": 100, "stale": [],
            "carried": [], "unavailable": [], "degraded": {}}


def _run(state, monkeypatch, quality=DEGRADED, now=NOW, index=60):
    monkeypatch.setattr(forecast, "state", state)
    forecast.update_forecasts(now, index, [], [], [{"country": "Xland"}] * 3,
                              quality, quake_complete=True)
    issued = {f["id"].split("-")[0]: f for f in state.get("forecasts") or []}
    candidates = {c["topic"]: c for c in state.get("forecast_candidates") or []}
    return issued, candidates


def test_degraded_emission_and_quota_suspension(monkeypatch):
    issued, candidates = _run(_state(), monkeypatch)
    # Gate degradado: tensao/composto emitem com prob golden inalterada.
    assert issued["tensao7"]["prob"] == 0.639
    assert issued["composto7"]["prob"] == 0.33
    assert issued["tensao7"]["model_version"] == 4
    assert issued["composto7"]["model_version"] == 4
    feats = issued["tensao7"]["features"]
    assert feats["quality_coverage"] == 96.2
    assert feats["quality_status"] == "provisional"
    assert feats["quality_stale"] == "news"
    assert feats["gdelt_age_hours"] == 181.2
    assert feats["gdelt_weight"] == 0.25
    # Contexto KEV/IODA fresco com denominadores, sem uso na prob.
    assert feats["kev_status"] == "fresh" and feats["kev_new7"] == 9
    assert feats["kev_total"] == 1500 and feats["kev_age_hours"] == 1.0
    assert feats["ioda_status"] == "fresh"
    assert feats["ioda_countries_n"] == 2 and feats["ioda_bad_n"] == 1
    assert feats["ioda_limit"] == 10
    # Fase 31: quota30 aposentada; quotarss7 bloqueada sem quota RSS.
    assert "quota30" not in issued and "quota30" not in candidates
    assert candidates["quotarss7"]["status"] == "blocked"
    assert candidates["quotarss7"]["reason"] == "missing_rss_quota"
    assert candidates["quotarss7"]["prob"] is None
    assert candidates["quotarss7"]["quality"]["coverage"] == 96.2
    assert candidates["tensao7"]["status"] == "issued"
    assert candidates["tensao7"]["reason"] is None
    # Denominador diário completo: 8 candidatos registados.
    assert len(candidates) == 8


def test_golden_probs_and_versions_non_bumped(monkeypatch):
    state = _state()
    state["tension"]["detail"].update(gdelt_age_hours=2, gdelt_weight_factor=1.0)
    issued, _ = _run(state, monkeypatch, quality=COMPLETE)
    expected = {"petroleo7": (0.37, 3), "pais1": (0.645, 3), "guerra7": (0.33, 3),
                "drawdown7": (0.475, 3),
                "tensao7": (0.639, 4), "composto7": (0.33, 4), "sismo7": (0.753, 4)}
    assert set(issued) == set(expected)
    for topic, (prob, version) in expected.items():
        assert issued[topic]["prob"] == prob, topic
        assert issued[topic]["model_version"] == version, topic
        assert issued[topic]["shadow_probs"]["ensemble_mean"] == round(
            (prob + issued[topic]["baseline"]) / 2, 4)
    assert model_version_for("quota30") == 2


def test_degraded_gate_blocks_below_coverage_or_unavailable(monkeypatch):
    for quality in ({**DEGRADED, "coverage": 80},
                    {**DEGRADED, "unavailable": ["news"]},
                    {**DEGRADED, "degraded": {"news": 0}}):
        state = _state()
        if quality.get("degraded", {}).get("news") == 0:
            state["tension"]["detail"]["gdelt_weight_factor"] = 0
        issued, candidates = _run(state, monkeypatch, quality=quality)
        assert "tensao7" not in issued and "composto7" not in issued
        assert candidates["tensao7"]["reason"] == "provisional_index_below_degraded_gate"


def test_degraded_resolution_and_quota_never_resolves_false(monkeypatch):
    due = (NOW - timedelta(hours=1)).isoformat()
    base = {"created": (NOW - timedelta(days=7, hours=1)).isoformat(),
            "resolve_at": due, "horizon_days": 7, "outcome": None,
            "prob": 0.6, "baseline": 0.5, "formula_version": FORMULA_VERSION}
    state = _state(forecasts=[
        {**base, "id": "tensao7-2026-12-20", "model_version": 3,
         "question": "Índice de tensão acima de 50 daqui a 7 dias?"},
        {**base, "id": "quota30-2026-12-20", "model_version": 2,
         "question": "Quota de manchetes de conflito (30 dias) sobe acima de 14% em 7 dias?"},
    ])
    _run(state, monkeypatch)
    by_id = {f["id"]: f for f in state["forecasts"]}
    assert by_id["tensao7-2026-12-20"]["outcome"] == 1  # índice 60 > 50
    assert by_id["tensao7-2026-12-20"]["resolution_quality"]["quality_coverage"] == 96.2
    quota = by_id["quota30-2026-12-20"]
    assert quota["outcome"] is None and not quota.get("indeterminate")
    # Passada a janela: indeterminada com motivo de suspensão, nunca 0.
    later = NOW + timedelta(hours=74)
    monkeypatch.setattr(forecast, "state", state)
    forecast.update_forecasts(later, 60, [], [], [], DEGRADED, quake_complete=True)
    quota = {f["id"]: f for f in state["forecasts"]}["quota30-2026-12-20"]
    assert quota["outcome"] is None and quota["indeterminate"] is True
    assert "quota30 retired" in quota["resolution_reason"]


def test_candidate_registry_blocked_then_issued_and_no_anomaly(monkeypatch):
    state = _state()
    monkeypatch.setattr(forecast, "state", state)
    forecast.update_forecasts(NOW, 60, [], [], [], DEGRADED, quake_complete=True)
    candidates = {c["topic"]: c for c in state["forecast_candidates"]}
    assert candidates["pais1"]["status"] == "blocked"
    assert candidates["pais1"]["reason"] == "no_country_anomaly"
    assert candidates["pais1"]["prob"] is None  # ausência nunca é zero
    # Mais tarde no mesmo dia, com anomalia: bloqueado -> emitido.
    forecast.update_forecasts(NOW + timedelta(hours=1), 60, [], [],
                              [{"country": "Xland"}] * 3, DEGRADED, quake_complete=True)
    candidates = {c["topic"]: c for c in state["forecast_candidates"]}
    assert candidates["pais1"]["status"] == "issued"
    assert len([c for c in state["forecast_candidates"] if c["topic"] == "pais1"]) == 1


def test_context_stale_or_unknown_is_none_never_zero(monkeypatch):
    state = _state(
        cyber_kev={"total": 1500, "new7": 9,
                   "fetched_at": (NOW - timedelta(hours=30)).timestamp()},
        ioda=[{"country": "A", "score": 90000}], ioda_fetched_at=None)
    issued, _ = _run(state, monkeypatch)
    feats = issued["tensao7"]["features"]
    assert feats["kev_status"] == "stale"
    assert feats["kev_new7"] is None and feats["kev_total"] is None
    assert feats["kev_age_hours"] == 30.0
    assert feats["ioda_status"] == "unknown"
    assert feats["ioda_countries_n"] is None and feats["ioda_bad_n"] is None
    assert feats["ioda_max_score"] is None
    # Prob inalterada sem contexto.
    assert issued["tensao7"]["prob"] == 0.639


def test_calibration_cohorts_split_by_topic_version():
    def row(topic, version, day):
        start = datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(days=day)
        return {"id": f"{topic}-{day}", "created": start.isoformat(),
                "resolve_at": (start + timedelta(days=7)).isoformat(),
                "resolved_at": (start + timedelta(days=7)).isoformat(),
                "model_version": version, "formula_version": FORMULA_VERSION,
                "horizon_days": 7, "prob": 0.6, "baseline": 0.5, "outcome": 1,
                "question": f"{topic}?"}
    result = calibration([row("tensao7", 2, 0), row("tensao7", 4, 7),
                          row("petroleo7", 3, 0), row("sismo7", 4, 0)],
                         as_of=datetime(2027, 2, 1, tzinfo=timezone.utc))
    assert result["validated"] is False
    assert result["model_versions"]["tensao7"] == 4
    assert result["legacy_count"] == 1  # só tensao7 v2 é legacy
    assert result["groups"]["tensao7"]["model_version"] == 4
    assert result["groups"]["petroleo7"]["model_version"] == 3
    assert len([c for c in result["cohorts"] if c["topic"] == "tensao7"]) == 2
    assert all(c["validated"] is False for c in result["cohorts"])


def test_backfill_refresh_window_denominator_and_failure_keeps_previous(monkeypatch):
    state = {"backfill": {"days": 150, "from": "2026-06-18", "to": "2026-12-15",
                          "m6_total": 30, "m6_per_day": 0.2}}
    monkeypatch.setattr(backfill_mod, "state", state)
    calls = []

    def fake_fetch(url, timeout=None):
        calls.append(url)
        if "usgs" in url:
            ts = int(datetime(2026, 12, 20, tzinfo=timezone.utc).timestamp() * 1000)
            return {"features": [{"properties": {"time": ts, "mag": 6.5}}] * 36}
        if "yahoo" in url:
            return {"chart": {"result": [{"timestamp": [], "indicators": {"quote": [{"close": []}]}}]}}
        return {"vulnerabilities": []}

    assert backfill_mod.backfill(now=NOW, fetch=fake_fetch) is True
    bf = state["backfill"]
    assert bf["window_days"] == 180 and bf["days"] == 180
    assert bf["to"] == "2026-12-27" and bf["m6_total"] == 36
    assert bf["m6_per_day"] == 0.2  # 36/180, denominador declarado
    assert bf["rate_denominator_days"] == 180 and bf["fetched_at"]
    # Não devido outra vez dentro de 30 dias: sem pedidos novos.
    calls.clear()
    assert backfill_mod.backfill(now=NOW + timedelta(days=10), fetch=fake_fetch) is False
    assert calls == []
    # Falha USGS >30 dias depois: mantém o anterior, sem zeros.
    def failing(url, timeout=None):
        raise RuntimeError("down")
    assert backfill_mod.backfill(now=NOW + timedelta(days=40), fetch=failing) is False
    assert state["backfill"]["m6_total"] == 36
    assert state["backfill_status"]["status"] == "usgs_failed_kept_previous"


def test_source_cache_declared_ttl_and_counters():
    now_ts = NOW.timestamp()
    assert cache_fresh("kev", now_ts - 5 * 3600, now_ts) is True
    assert cache_fresh("kev", now_ts - 7 * 3600, now_ts) is False
    assert cache_fresh("ioda", None, now_ts) is False  # desconhecido != fresco
    state = {}
    record_cache(state, "eonet", True, now_ts - 1800, now_ts)
    entry = record_cache(state, "eonet", False, now_ts, now_ts)
    assert entry["hits"] == 1 and entry["misses"] == 1
    assert entry["ttl_hours"] == 1.0 and entry["age_hours"] == 0.0


def test_validate_candidate_registry():
    good = {"forecasts": [], "forecast_candidates": [
        {"id": "quota30-2026-12-27", "status": "blocked",
         "reason": "quota30_suspended_stale_timeline", "prob": 0.6,
         "baseline": 0.25, "features": {"news_share30": 10, "kev_new7": None}}]}
    errors = [i for i in validate_state(good, NOW)["issues"] if i["level"] == "erro"]
    assert errors == []
    bad = {"forecasts": [], "forecast_candidates": [
        {"id": "quota30-2026-12-27", "status": "blocked", "reason": None,
         "prob": 0.6, "baseline": 0.25, "features": {}}]}
    assert validate_state(bad, NOW)["ok"] is False
