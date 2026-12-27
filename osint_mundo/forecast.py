"""Registo prospetivo de previsões, linhas de base e anomalias por país."""
import math
from datetime import timedelta

from .forecast_eval import (
    MODEL_VERSION,
    daily_index_prior,
    earthquake_observation,
    finite,
    seismic_outcome,
    timestamp,
)
from .history import FORMULA_VERSION
from .state import state


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2 if n else 0


def _robust_z(value, series):
    if len(series) < 8:
        return None
    med = _median(series)
    mad = max(_median([abs(x - med) for x in series]), abs(med) * 0.08, 1.0)
    return round(0.6745 * (value - med) / mad, 2)


def _clamp(p):
    return round(min(0.97, max(0.03, p)), 3)


# Fase 29: shadow pré-registado, nunca usado para emitir nem alertar.
# ensemble_mean é shrinkage fixo a meio caminho entre modelo e baseline;
# a hipótese (reduzir variância de heurísticas) só é testável quando o
# subconjunto shadow passar sozinho os limiares da fase 28.
SHADOW_VERSION = 1


def _feature(value):
    """Valor exacto da emissão, ou None quando ausente/inválido.

    Ausência nunca é registada como zero inventado: quando a fórmula
    histórica usa um substituto (ex.: hot ausente entra como 0), esse
    substituto vai num campo *_used separado e o campo cru fica None.
    """
    return value if finite(value) else None


def _feature_text(value):
    return value if isinstance(value, str) and value else None


def update_forecasts(now, index, news, quakes, war24=None, quality=None, quake_complete=None, quake_observed_at=None):
    """Registo prospetivo: previsões diárias com probabilidade, linha de base e resolução."""
    quality = quality or {}
    stale = set(quality.get("stale", []))
    provisional = bool(quality.get("provisional"))
    detail = (state.get("tension") or {}).get("detail") or {}

    def usable(prefix):
        # The global index requires full coverage. Other questions need only
        # their own relevant observations, not the unrelated availability of a source.
        if prefix in ("tensao7", "composto7"):
            return not provisional
        if prefix == "sismo7":
            return quake_complete is not None or "disasters" not in stale
        if prefix in ("petroleo7", "drawdown7"):
            return "markets" not in stale
        if prefix in ("guerra7", "pais1"):
            return "war" not in stale
        if prefix == "quota30":
            return "news" not in stale and detail.get("news_share30") is not None
        return not provisional

    series = list(state.get("forecast_observations") or state.get("series") or [])
    # Anomalia por país a partir dos eventos de conflito ativos (War Map),
    # não das manchetes: as fontes RSS não trazem país e o cartão estava morto.
    by_country = {}
    for e in (war24 or []):
        if e.get("country"):
            by_country[e["country"]] = by_country.get(e["country"], 0) + 1
    series.append({"t": now.isoformat(), "index": None if provisional else index, "v": FORMULA_VERSION,
                   "conflict": sum(1 for n in news if n.get("cat") == "Conflito") if "news" not in stale else None,
                   "countries": by_country if "war" not in stale else None,
                   "m6": sum(1 for q in quakes if q["mag"] >= 6) if usable("sismo7") else None})
    if usable("sismo7"):
        series[-1].update(earthquake_observation(quakes, quake_observed_at or now.isoformat(), quake_complete))
    state["forecast_observations"] = series[-2000:]
    # Keep the legacy series rollback-compatible: older readers assume numeric values.
    state["series"] = [s for s in series[-2000:] if s.get("index") is not None]

    # Percentil do índice face ao próprio histórico (índice de anomalia)
    # percentil só sobre a fórmula atual do índice (v3, 2026-12-17:
    # componente militar sem total bruto diurno): o histórico anterior
    # não é comparável depois da mudança de fórmula.
    idx_hist = [s["index"] for s in series if s.get("v") == FORMULA_VERSION and s.get("index") is not None] or [index]
    # Com poucas entradas da fórmula atual o percentil é ruído (a primeira
    # recolha v3 daria percentil 100): só mostrar com linha de base mínima.
    # Um índice provisório continua a ser o valor apresentado; compará-lo
    # com observações anteriores não provisórias é mais útil do que apagar
    # o percentil sempre que uma componente está stale. A observação atual
    # provisória tem index=None e não entra na linha de base.
    state["tension_percentile"] = (
        round(100 * sum(1 for v in idx_hist if v <= index) / len(idx_hist))
        if len(idx_hist) >= 8 else None)

    # Anomalia robusta por país: manchetes de conflito de hoje vs linha de base
    anomalies = []
    countries = (set(by_country) | {c for s in series for c in (s.get("countries") or {})}) if "war" not in stale else set()
    for c in countries:
        # Contagens por país não mudaram com a fórmula v3: v2 serve de base.
        base = [s.get("countries", {}).get(c, 0) for s in series[:-1] if (s.get("v") or 0) >= 2 and s.get("countries") is not None]
        z = _robust_z(by_country.get(c, 0), base)
        if by_country.get(c, 0) > 0:
            anomalies.append({"country": c, "today": by_country[c], "z": z})
    state["anomalies"] = sorted(anomalies, key=lambda a: (a["z"] is not None, a["z"] or 0, a["today"]), reverse=True)[:12]

    forecasts = state.get("forecasts") or []
    today = now.date().isoformat()
    prior_ids = {f["id"] for f in forecasts}
    candidates = []
    # Linha de base: fração histórica de dias com índice > 50; persistência: índice atual
    daily = daily_index_prior(series, now, FORMULA_VERSION)
    base_rate = sum(v > 50 for v in daily) / len(daily) if len(daily) >= 8 else 0.35
    p_tension = _clamp(0.5 * base_rate + 0.5 * (1 / (1 + math.exp(-(index - 50) / 8))))
    candidates.append({
        "id": f"tensao7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Índice de tensão acima de 50 daqui a 7 dias?",
        "prob": p_tension, "baseline": _clamp(base_rate),
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "features": {"index": _feature(index), "index_threshold": 50,
                     "base_rate": base_rate,
                     "base_rate_source": "daily_index_prior" if len(daily) >= 8 else "fallback_constant",
                     "daily_n": len(daily),
                     "daily_above_threshold_n": sum(v > 50 for v in daily)}})
    # A taxa diária do backfill, não a soma de janelas de 24 h sobrepostas.
    backfill = state.get("backfill") if isinstance(state.get("backfill"), dict) else {}
    bf = backfill.get("m6_per_day")
    rate = bf if finite(bf) and bf >= 0 else 0.35
    candidates.append({
        "id": f"sismo7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Pelo menos um sismo M6+ no mundo nos próximos 7 dias?",
        "prob": _clamp(1 - math.exp(-rate * 7)), "baseline": _clamp(1 - math.exp(-rate * 7)),
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "watch_m6_from": now.isoformat(),
        "features": {"m6_per_day_rate": rate,
                     "rate_source": "backfill_m6_per_day" if finite(bf) and bf >= 0 else "fallback_constant",
                     "backfill_m6_per_day": _feature(bf),
                     "backfill_days": _feature(backfill.get("days")),
                     "backfill_m6_total": _feature(backfill.get("m6_total")),
                     "backfill_from": _feature_text(backfill.get("from")),
                     "backfill_to": _feature_text(backfill.get("to"))}})
    # hot ausente: a fórmula histórica usa 0 (prob inalterada), mas a
    # feature crua fica None — ausência não é um zero medido.
    composite = state.get("composite") if isinstance(state.get("composite"), dict) else {}
    hot_raw = composite.get("hot")
    hot = hot_raw if finite(hot_raw) else 0
    oil_from = (state.get("signal_series") or [{}])[-1].get("oil")
    candidates.append({
        "id": f"petroleo7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Petróleo WTI sobe mais de 3% nos próximos 7 dias?",
        "prob": _clamp(0.30 + 0.07 * hot), "baseline": 0.30,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "oil_from": oil_from,
        "features": {"composite_hot": _feature(hot_raw), "composite_hot_used": hot,
                     "oil_from": _feature(oil_from), "rise_threshold_pct": 3}})
    candidates.append({
        "id": f"composto7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Índice de tensão sobe 10+ pontos em 7 dias?",
        "prob": _clamp(0.25 + 0.08 * hot), "baseline": 0.25,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "index_from": index,
        "features": {"composite_hot": _feature(hot_raw), "composite_hot_used": hot,
                     "index": _feature(index), "index_from": _feature(index),
                     "rise_threshold_points": 10}})
    if anomalies:
        top = anomalies[0]
        candidates.append({
            "id": f"pais1-{today}", "created": now.isoformat(), "horizon_days": 1,
            "question": f"{top['country']} volta a ter eventos de conflito ativo amanhã?",
            "prob": _clamp(0.55 + 0.08 * top["today"]), "baseline": 0.5,
            "resolve_at": (now + timedelta(days=1)).isoformat(), "outcome": None,
            "country": top["country"],
            "features": {"country_events_today": _feature(top.get("today")),
                         "country_anomaly_z": _feature(top.get("z"))}})

    # Previsões ligadas ao índice: conflitos ativos, drawdown e quota de manchetes
    esc_raw = detail.get("war_escalation")
    esc = esc_raw if finite(esc_raw) and esc_raw else 1
    candidates.append({
        "id": f"guerra7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Eventos de conflito ativo (24 h) sobem 20%+ em 7 dias?",
        "prob": _clamp(0.3 + 0.15 * max(0, esc - 1)), "baseline": 0.3,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "war_from": detail.get("war24_events"),
        "features": {"war_escalation": _feature(esc_raw), "war_escalation_used": esc,
                     "war24_events": _feature(detail.get("war24_events")),
                     "rise_threshold_pct": 20}})
    drawdown_raw = detail.get("markets_drawdown")
    candidates.append({
        "id": f"drawdown7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Drawdown médio dos índices aprofunda além de 15% em 7 dias?",
        "prob": _clamp(0.15 + 0.03 * (drawdown_raw or 0)), "baseline": 0.2,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "features": {"markets_drawdown": _feature(drawdown_raw),
                     "markets_drawdown_used": drawdown_raw if finite(drawdown_raw) else 0,
                     "drawdown_threshold_pct": 15}})
    share_raw = detail.get("news_share30")
    candidates.append({
        "id": f"quota30-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Quota de manchetes de conflito (30 dias) sobe acima de 14% em 7 dias?",
        "prob": _clamp(0.2 + 0.04 * (share_raw or 0)), "baseline": 0.25,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "features": {"news_share30": _feature(share_raw),
                     "news_share30_used": share_raw if finite(share_raw) else 0,
                     "share_threshold_pct": 14}})
    for f in candidates:
        prefix = f["id"].split("-")[0]
        if f["id"] in prior_ids or not usable(prefix):
            continue
        if prefix == "petroleo7" and (not finite(f.get("oil_from")) or f["oil_from"] <= 0):
            continue
        if prefix == "guerra7" and (not finite(f.get("war_from")) or f["war_from"] <= 0):
            continue  # percent increase from zero is undefined
        if prefix == "drawdown7" and not finite(detail.get("markets_drawdown")):
            continue
        f["model_version"] = MODEL_VERSION
        f["formula_version"] = FORMULA_VERSION
        # Shadow pré-registado (fase 29): registado na emissão, nunca
        # substitui prob/baseline nem alimenta alertas ou o índice.
        f["shadow_version"] = SHADOW_VERSION
        f["shadow_probs"] = {"ensemble_mean": round((f["prob"] + f["baseline"]) / 2, 4)}
        forecasts.append(f)
    # Resolução das previsões vencidas
    for f in forecasts:
        due = timestamp(f.get("resolve_at"))
        if f["outcome"] is None and not f.get("indeterminate") and due is not None and now >= due:
            if now - due > timedelta(hours=2):
                f["indeterminate"] = True
                f["resolution_reason"] = "resolution window missed"
                continue
            prefix = f["id"].split("-")[0]
            if prefix in ("tensao7", "composto7") and f.get("formula_version", FORMULA_VERSION) != FORMULA_VERSION:
                f.update(indeterminate=True, resolution_reason="index formula changed")
                continue
            if prefix != "sismo7" and not usable(prefix):
                continue  # wait for the missing source within the resolution window
            if f["id"].startswith("tensao7"):
                f["outcome"] = 1 if index > 50 else 0
            elif f["id"].startswith("sismo7"):
                outcome = seismic_outcome(f, series)
                if outcome is None:
                    # Later snapshots can fill gaps within the two-hour grace period.
                    continue
                f["outcome"] = outcome
            elif f["id"].startswith("petroleo7"):
                oil_now = (state.get("signal_series") or [{}])[-1].get("oil")
                if not finite(oil_now) or not finite(f.get("oil_from")) or f["oil_from"] <= 0:
                    f["indeterminate"] = True
                    continue
                f["outcome"] = int(oil_now > f["oil_from"] * 1.03)
            elif f["id"].startswith("composto7"):
                f["outcome"] = 1 if index >= (f.get("index_from") or 0) + 10 else 0
            elif f["id"].startswith("guerra7"):
                cur = ((state.get("tension") or {}).get("detail") or {}).get("war24_events")
                if not finite(cur) or not finite(f.get("war_from")) or f["war_from"] <= 0:
                    f.update(indeterminate=True, resolution_reason="missing or zero comparison baseline")
                    continue
                f["outcome"] = int(cur >= f["war_from"] * 1.2)
            elif f["id"].startswith("drawdown7"):
                cur = detail.get("markets_drawdown")
                if not finite(cur):
                    continue
                f["outcome"] = int(cur > 15)
            elif f["id"].startswith("quota30"):
                cur = ((state.get("tension") or {}).get("detail") or {}).get("news_share30") or 0
                f["outcome"] = 1 if cur > 14 else 0
            elif f["id"].startswith("pais1"):
                f["outcome"] = 1 if by_country.get(f.get("country"), 0) > 0 else 0
            if f["outcome"] is not None:
                f["resolved_at"] = now.isoformat()
                f["brier"] = round((f["prob"] - f["outcome"]) ** 2, 4)
                f["brier_baseline"] = round((f["baseline"] - f["outcome"]) ** 2, 4)
    state["forecasts"] = forecasts[-400:]
    done = [f for f in forecasts if f["outcome"] is not None and finite(f.get("brier")) and finite(f.get("brier_baseline"))]
    state["forecast_score"] = {
        "scope": "legacy_mixed_recent_registry",
        "resolved": len(done), "open": sum(f["outcome"] is None and not f.get("indeterminate") for f in forecasts),
        "indeterminate": sum(bool(f.get("indeterminate")) for f in forecasts),
        "brier": round(sum(f["brier"] for f in done) / len(done), 4) if done else None,
        "brier_baseline": round(sum(f["brier_baseline"] for f in done) / len(done), 4) if done else None}
