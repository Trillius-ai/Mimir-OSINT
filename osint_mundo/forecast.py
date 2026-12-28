"""Registo prospetivo de previsões, linhas de base e anomalias por país."""
import math
from datetime import timedelta

from .forecast_eval import (
    daily_index_prior,
    earthquake_observation,
    finite,
    model_version_for,
    seismic_outcome,
    timestamp,
)
from .history import FORMULA_VERSION
from .rss_quota import rss_quota_fresh
from .source_cache import cache_age_hours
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


# Fase 30: gate de degradação declarada para tensao7/composto7. Antes,
# qualquer provisional (ex.: timeline GDELT stale com peso 0,25 e
# cobertura 96,2%) bloqueava emissão e resolução indefinidamente:
# 0 janelas novas desde 2026-12-21. Agora emite/resolve sob degradação
# declarada nas features, só com cobertura >= 90, nenhum componente
# indisponível e peso GDELT conhecido > 0 quando a news está stale.
# Probabilidades/baselines/shadow inalterados; a mudança de regime sobe
# model_version destas perguntas (coorte nova, forecast_eval.py).
DEGRADED_MIN_COVERAGE = 90.0
# quota30 depende directamente da timeline GDELT: suspensa enquanto ela
# não estiver fresca (TIMELINE_MAX_AGE=30 h em source_health.py), em vez
# de emitir/resolver sobre quota velha ou zero inventado.
QUOTA_TIMELINE_MAX_AGE_HOURS = 30.0
# Contexto KEV/IODA nas features: só valores com idade conhecida dentro
# destes limites; stale/desconhecido -> None, nunca zero. Sem uso em
# probabilidade, baseline, shadow, índice ou alertas.
CONTEXT_MAX_AGE_HOURS = {"kev": 6.0, "ioda": 2.0}


def _iso_epoch(value):
    ts = timestamp(value) if isinstance(value, str) else None
    if ts is not None:
        return ts.isoformat()
    if finite(value):
        from datetime import datetime, timezone
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    return None


def _quality_features(quality, detail):
    stale = sorted(quality.get("stale") or [])
    degraded = quality.get("degraded") if isinstance(quality.get("degraded"), dict) else {}
    return {
        "quality_coverage": _feature(quality.get("coverage")),
        "quality_status": "provisional" if quality.get("provisional") else "complete",
        "quality_stale": ",".join(stale) if stale else "none",
        "quality_stale_n": len(stale),
        "quality_carried": ",".join(sorted(quality.get("carried") or [])) or "none",
        "quality_unavailable": ",".join(sorted(quality.get("unavailable") or [])) or "none",
        "quality_degraded_news_weight": _feature(degraded.get("news")),
        "gdelt_age_hours": _feature(detail.get("gdelt_age_hours")),
        "gdelt_weight": _feature(detail.get("gdelt_weight_factor")),
        "headline_domains": _feature(quality.get("headline_domains")),
        "headline_top_domain_share": _feature(quality.get("headline_top_domain_share")),
    }


def _context_features(now):
    """KEV/IODA já recolhidos, com fetched_at/idade/denominadores.

    Stale ou idade desconhecida devolve valores None (ausência nunca é
    zero medido); fetched_at/idade/estado ficam para auditoria.
    """
    now_ts = now.timestamp()
    kev = state.get("cyber_kev") if isinstance(state.get("cyber_kev"), dict) else {}
    kev_age = cache_age_hours(kev.get("fetched_at"), now_ts)
    kev_fresh = bool(kev) and kev_age is not None and kev_age <= CONTEXT_MAX_AGE_HOURS["kev"]
    ioda = state.get("ioda") if isinstance(state.get("ioda"), list) else []
    ioda_age = cache_age_hours(state.get("ioda_fetched_at"), now_ts)
    ioda_fresh = ioda_age is not None and ioda_age <= CONTEXT_MAX_AGE_HOURS["ioda"]
    scores = [r.get("score") for r in ioda if isinstance(r, dict) and finite(r.get("score"))]
    ucdp = state.get("ucdp_candidate") if isinstance(state.get("ucdp_candidate"), dict) else {}
    ucdp_age = cache_age_hours(ucdp.get("fetched_at"), now_ts)
    ucdp_fresh = bool(ucdp) and ucdp_age is not None and ucdp_age <= 45 * 24
    return {
        "kev_status": "fresh" if kev_fresh else "stale" if kev_age is not None else "unknown",
        "kev_fetched_at": _iso_epoch(kev.get("fetched_at")),
        "kev_age_hours": kev_age,
        "kev_total": _feature(kev.get("total")) if kev_fresh else None,
        "kev_new7": _feature(kev.get("new7")) if kev_fresh else None,
        "kev_new30": _feature(kev.get("new30")) if kev_fresh else None,
        "kev_baseline_week": _feature(kev.get("baseline_week")) if kev_fresh else None,
        "kev_ratio": _feature(kev.get("ratio")) if kev_fresh else None,
        "kev_ransomware30": _feature(kev.get("ransomware30")) if kev_fresh else None,
        "ioda_status": "fresh" if ioda_fresh else "stale" if ioda_age is not None else "unknown",
        "ioda_fetched_at": _iso_epoch(state.get("ioda_fetched_at")),
        "ioda_age_hours": ioda_age,
        "ioda_countries_n": len(ioda) if ioda_fresh else None,
        "ioda_limit": 10,
        "ioda_bad_n": sum(1 for v in scores if v > 50000) if ioda_fresh else None,
        "ioda_max_score": _feature(max(scores)) if ioda_fresh and scores else None,
        "ucdp_status": "fresh" if ucdp_fresh else "stale" if ucdp_age is not None else "unknown",
        "ucdp_version": _feature_text(ucdp.get("version")) if ucdp_fresh else None,
        "ucdp_fetched_at": _iso_epoch(ucdp.get("fetched_at")),
        "ucdp_age_hours": ucdp_age,
        "ucdp_period_from": _feature_text(ucdp.get("period_from")) if ucdp_fresh else None,
        "ucdp_period_to": _feature_text(ucdp.get("period_to")) if ucdp_fresh else None,
        "ucdp_lag_days": _feature(ucdp.get("lag_days")) if ucdp_fresh else None,
        "ucdp_events_n": _feature(ucdp.get("events_n")) if ucdp_fresh else None,
        "ucdp_events_per_day": _feature(ucdp.get("events_per_day")) if ucdp_fresh else None,
        "ucdp_deaths_best": _feature(ucdp.get("deaths_best")) if ucdp_fresh else None,
        "ucdp_countries_n": _feature(ucdp.get("countries_n")) if ucdp_fresh else None,
    }


def update_forecasts(now, index, news, quakes, war24=None, quality=None, quake_complete=None, quake_observed_at=None):
    """Registo prospetivo: previsões diárias com probabilidade, linha de base e resolução."""
    quality = quality or {}
    stale = set(quality.get("stale", []))
    provisional = bool(quality.get("provisional"))
    detail = (state.get("tension") or {}).get("detail") or {}

    quality_features = _quality_features(quality, detail)
    context_features = _context_features(now)

    def degraded_ok():
        """Índice completo, ou provisional dentro do gate declarado."""
        if not provisional:
            return True
        coverage = quality.get("coverage")
        if not finite(coverage) or coverage < DEGRADED_MIN_COVERAGE:
            return False
        if quality.get("unavailable"):
            return False
        weight = detail.get("gdelt_weight_factor")
        if "news" in stale and not (finite(weight) and weight > 0):
            return False
        return True

    def quota_fresh():
        age = detail.get("gdelt_age_hours")
        return ("news" not in stale and finite(detail.get("news_share30"))
                and (age is None or (finite(age) and age <= QUOTA_TIMELINE_MAX_AGE_HOURS)))

    def usable(prefix):
        # Fase 30: tensao7/composto7 emitem/resolvem sob degradação
        # declarada (gate acima); quota30 fica suspensa até a timeline
        # GDELT estar fresca. Outras perguntas só precisam das suas
        # observações relevantes, como antes.
        if prefix in ("tensao7", "composto7"):
            return degraded_ok()
        if prefix == "sismo7":
            return quake_complete is not None or "disasters" not in stale
        if prefix in ("petroleo7", "drawdown7"):
            return "markets" not in stale
        if prefix in ("guerra7", "pais1"):
            return "war" not in stale
        if prefix == "quota30":
            return quota_fresh()  # só resolução de previsões antigas
        if prefix == "quotarss7":
            return rss_quota_fresh(state.get("rss_quota"), now.timestamp())
        return not provisional

    def block_reason(prefix, f):
        """Motivo exacto do bloqueio diário, ou None se pode emitir."""
        if prefix == "quotarss7":
            quota = state.get("rss_quota") if isinstance(state.get("rss_quota"), dict) else {}
            if not quota:
                return "missing_rss_quota"
            if not quota.get("sufficient"):
                return "insufficient_rss_sample"
            if not rss_quota_fresh(quota, now.timestamp()):
                return "stale_rss_quota"
            return None
        if prefix in ("tensao7", "composto7") and not degraded_ok():
            return "provisional_index_below_degraded_gate"
        if not usable(prefix):
            relevant = {"sismo7": "disasters", "petroleo7": "markets",
                        "drawdown7": "markets", "guerra7": "war", "pais1": "war"}.get(prefix)
            return f"stale:{relevant}" if relevant else "provisional_index"
        if prefix == "petroleo7" and (not finite(f.get("oil_from")) or f["oil_from"] <= 0):
            return "missing_oil_from"
        if prefix == "guerra7" and (not finite(f.get("war_from")) or f["war_from"] <= 0):
            return "missing_war_from"
        if prefix == "drawdown7" and not finite(detail.get("markets_drawdown")):
            return "missing_markets_drawdown"
        if prefix == "pais1" and f.get("prob") is None:
            return "no_country_anomaly"
        return None

    series = list(state.get("forecast_observations") or state.get("series") or [])
    # Anomalia por país a partir dos eventos de conflito ativos (War Map),
    # não das manchetes: as fontes RSS não trazem país e o cartão estava morto.
    by_country = {}
    for e in (war24 or []):
        if e.get("country"):
            by_country[e["country"]] = by_country.get(e["country"], 0) + 1
    series.append({"t": now.isoformat(), "index": None if provisional else index, "v": FORMULA_VERSION,
                   "coverage": quality.get("coverage"), "provisional": provisional,
                   "stale": sorted(stale),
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
                     "backfill_to": _feature_text(backfill.get("to")),
                     "backfill_window_days": _feature(backfill.get("window_days")),
                     "rate_denominator_days": _feature(backfill.get("window_days") or backfill.get("days")),
                     "backfill_fetched_at": _feature_text(backfill.get("fetched_at"))}})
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

    if not anomalies:
        # Candidato diário bloqueado registado: sem anomalia não há alvo
        # nem probabilidade (None, nunca zero inventado).
        candidates.append({
            "id": f"pais1-{today}", "created": now.isoformat(), "horizon_days": 1,
            "question": "País com maior anomalia volta a ter eventos de conflito ativo amanhã?",
            "prob": None, "baseline": None,
            "resolve_at": (now + timedelta(days=1)).isoformat(), "outcome": None,
            "country": None,
            "features": {"country_events_today": None, "country_anomaly_z": None}})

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
    # Fase 31: quota30 aposentada (sem novos candidatos; antigas só
    # resolvem com timeline GDELT fresca). quotarss7 é pergunta nova:
    # share RSS única 24 h sobe >=5 pp em 7 dias, denominador auditável.
    rssq = state.get("rss_quota") if isinstance(state.get("rss_quota"), dict) else {}
    rss_share = rssq.get("share") if rss_quota_fresh(rssq, now.timestamp()) else None
    candidates.append({
        "id": f"quotarss7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Quota RSS de manchetes de conflito (24 h) sobe 5+ pontos percentuais em 7 dias?",
        "prob": 0.3 if finite(rss_share) else None, "baseline": 0.3 if finite(rss_share) else None,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "rss_share_from": rss_share,
        "features": {"rss_share": _feature(rss_share),
                     "rss_conflict_n": _feature(rssq.get("conflict_n")),
                     "rss_denominator": _feature(rssq.get("denominator")),
                     "rss_domains": _feature(rssq.get("domains")),
                     "rss_top_domain_share": _feature(rssq.get("top_domain_share")),
                     "rss_duplicate_copies": _feature(rssq.get("duplicate_copies")),
                     "rss_feeds_attempted": _feature(rssq.get("feeds_attempted")),
                     "rss_feeds_ok": _feature(rssq.get("feeds_ok")),
                     "rss_feeds_empty": _feature(rssq.get("feeds_empty")),
                     "rss_feeds_error": _feature(rssq.get("feeds_error")),
                     "rss_fetched_at": _feature_text(rssq.get("fetched_at")),
                     "rss_method": _feature_text(rssq.get("method")),
                     "rise_threshold_pp": 5}})
    # Fase 30: features de qualidade/contexto em todos os candidatos,
    # sem entrar em nenhuma probabilidade.
    for f in candidates:
        f["features"] = {**f["features"], **quality_features, **context_features}
    registry = {c["id"]: c for c in state.get("forecast_candidates") or []
                if isinstance(c, dict) and isinstance(c.get("id"), str)}
    for f in candidates:
        prefix = f["id"].split("-")[0]
        reason = block_reason(prefix, f)
        issued = reason is None and f["id"] not in prior_ids
        if issued:
            f["model_version"] = model_version_for(prefix)
            f["formula_version"] = FORMULA_VERSION
            # Shadow pré-registado (fase 29): registado na emissão, nunca
            # substitui prob/baseline nem alimenta alertas ou o índice.
            f["shadow_version"] = SHADOW_VERSION
            f["shadow_probs"] = {"ensemble_mean": round((f["prob"] + f["baseline"]) / 2, 4)}
            forecasts.append(f)
        # Registo diário de candidatos emitidos/bloqueados (fase 30):
        # denominador honesto de emissão, com motivo, features e
        # qualidade. Emitido é terminal no dia; bloqueado guarda a
        # verificação mais recente. Não alimenta índice/alertas/probs.
        previous = registry.get(f["id"])
        if previous and previous.get("status") == "issued" and not issued:
            continue
        if f["id"] in prior_ids and not issued:
            # Já emitido hoje: registar a emissão real, não o candidato
            # recalculado agora (prob/features podem ter mudado).
            real = next((x for x in forecasts if x["id"] == f["id"]), f)
            f = {**f, "prob": real.get("prob"), "baseline": real.get("baseline"),
                 "features": real.get("features") or f["features"]}
        registry[f["id"]] = {
            "id": f["id"], "topic": prefix, "date": today,
            "status": "issued" if issued or f["id"] in prior_ids else "blocked",
            "reason": None if issued or f["id"] in prior_ids else reason,
            "checked_at": now.isoformat(),
            "prob": f.get("prob"), "baseline": f.get("baseline"),
            "model_version": model_version_for(prefix),
            "formula_version": FORMULA_VERSION,
            "features": f["features"],
            "quality": {"coverage": quality.get("coverage"),
                        "provisional": provisional, "stale": sorted(stale),
                        "carried": quality.get("carried") or [],
                        "unavailable": quality.get("unavailable") or [],
                        "degraded": quality.get("degraded") or {},
                        "gdelt_age_hours": detail.get("gdelt_age_hours"),
                        "gdelt_weight": detail.get("gdelt_weight_factor")}}
    state["forecast_candidates"] = sorted(
        registry.values(), key=lambda c: (c.get("date") or "", c.get("id") or ""))[-800:]
    # Resolução das previsões vencidas
    for f in forecasts:
        due = timestamp(f.get("resolve_at"))
        if f["outcome"] is None and not f.get("indeterminate") and due is not None and now >= due:
            prefix = f["id"].split("-")[0]
            if now - due > timedelta(hours=2):
                f["indeterminate"] = True
                # Motivo explícito: suspensão/gate não é resolução falsa.
                f["resolution_reason"] = (
                    "quota30 retired: stale GDELT timeline, never resolved on RSS/old share"
                    if prefix == "quota30" and not usable(prefix)
                    else "degraded gate not met at resolution"
                    if prefix in ("tensao7", "composto7") and not usable(prefix)
                    else "resolution window missed")
                f["resolution_quality"] = dict(quality_features)
                continue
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
                if not finite(f.get("index_from")) or not finite(index):
                    f.update(indeterminate=True,
                             resolution_reason="missing index comparison baseline")
                    continue
                f["outcome"] = 1 if index >= f["index_from"] + 10 else 0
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
                cur = detail.get("news_share30")
                if not finite(cur):
                    continue  # ausência nunca resolve como quota zero
                f["outcome"] = 1 if cur > 14 else 0
            elif f["id"].startswith("quotarss7"):
                curq = state.get("rss_quota") if isinstance(state.get("rss_quota"), dict) else {}
                cur = curq.get("share") if rss_quota_fresh(curq, now.timestamp()) else None
                if not finite(cur) or not finite(f.get("rss_share_from")):
                    continue
                f["outcome"] = int(cur >= f["rss_share_from"] + 5)
            elif f["id"].startswith("pais1"):
                f["outcome"] = 1 if by_country.get(f.get("country"), 0) > 0 else 0
            if f["outcome"] is not None:
                f["resolution_quality"] = {**quality_features,
                                            "index": _feature(index),
                                            "news_share30": _feature(detail.get("news_share30")),
                                            "rss_share": _feature((state.get("rss_quota") or {}).get("share"))}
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
