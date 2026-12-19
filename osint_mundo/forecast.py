"""Registo prospetivo de previsões, linhas de base e anomalias por país."""
import math
from datetime import datetime, timedelta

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


def update_forecasts(now, index, news, quakes, war24=None, quality=None):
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
            return "disasters" not in stale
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
    state["tension_percentile"] = (
        round(100 * sum(1 for v in idx_hist if v <= index) / len(idx_hist))
        if len(idx_hist) >= 8 and not provisional else None)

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
    base_rate = (sum(1 for v in idx_hist if v > 50) / len(idx_hist)) if len(idx_hist) >= 8 else 0.35
    p_tension = _clamp(0.5 * base_rate + 0.5 * (1 / (1 + math.exp(-(index - 50) / 8))))
    candidates.append({
        "id": f"tensao7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Índice de tensão acima de 50 daqui a 7 dias?",
        "prob": p_tension, "baseline": _clamp(base_rate),
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None})
    # Sismo M6+ em 7 dias: prior global ~0,35/dia, ajustado pela taxa observada
    obs = [s["m6"] for s in series if s.get("m6") is not None]
    bf = (state.get("backfill") or {}).get("m6_per_day")
    rate = bf if bf else (0.65 * 0.35 + 0.35 * (sum(obs) / len(obs)) if obs else 0.35)
    candidates.append({
        "id": f"sismo7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Pelo menos um sismo M6+ no mundo nos próximos 7 dias?",
        "prob": _clamp(1 - math.exp(-rate * 7)), "baseline": _clamp(1 - math.exp(-(bf or 0.35) * 7)),
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "watch_m6_from": now.isoformat()})
    hot = (state.get("composite") or {}).get("hot", 0)
    candidates.append({
        "id": f"petroleo7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Petróleo WTI sobe mais de 3% nos próximos 7 dias?",
        "prob": _clamp(0.30 + 0.07 * hot), "baseline": 0.30,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "oil_from": (state.get("signal_series") or [{}])[-1].get("oil")})
    candidates.append({
        "id": f"composto7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Índice de tensão sobe 10+ pontos em 7 dias?",
        "prob": _clamp(0.25 + 0.08 * hot), "baseline": 0.25,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "index_from": index})
    if anomalies:
        top = anomalies[0]
        candidates.append({
            "id": f"pais1-{today}", "created": now.isoformat(), "horizon_days": 1,
            "question": f"{top['country']} volta a ter eventos de conflito ativo amanhã?",
            "prob": _clamp(0.55 + 0.08 * top["today"]), "baseline": 0.5,
            "resolve_at": (now + timedelta(days=1)).isoformat(), "outcome": None,
            "country": top["country"]})

    # Previsões ligadas ao índice: conflitos ativos, drawdown e quota de manchetes
    esc = detail.get("war_escalation") or 1
    candidates.append({
        "id": f"guerra7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Eventos de conflito ativo (24 h) sobem 20%+ em 7 dias?",
        "prob": _clamp(0.3 + 0.15 * max(0, esc - 1)), "baseline": 0.3,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None,
        "war_from": detail.get("war24_events")})
    candidates.append({
        "id": f"drawdown7-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Drawdown médio dos índices aprofunda além de 15% em 7 dias?",
        "prob": _clamp(0.15 + 0.03 * (detail.get("markets_drawdown") or 0)), "baseline": 0.2,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None})
    candidates.append({
        "id": f"quota30-{today}", "created": now.isoformat(), "horizon_days": 7,
        "question": "Quota de manchetes de conflito (30 dias) sobe acima de 14% em 7 dias?",
        "prob": _clamp(0.2 + 0.04 * (detail.get("news_share30") or 0)), "baseline": 0.25,
        "resolve_at": (now + timedelta(days=7)).isoformat(), "outcome": None})
    forecasts.extend(f for f in candidates if f["id"] not in prior_ids and usable(f["id"].split("-")[0])
                     and (not f["id"].startswith("petroleo7") or f.get("oil_from") is not None))
    # Resolução das previsões vencidas
    for f in forecasts:
        if f["outcome"] is None and not f.get("indeterminate") and now.isoformat() >= f["resolve_at"]:
            if now - datetime.fromisoformat(f["resolve_at"]) > timedelta(hours=2):
                f["indeterminate"] = True
                f["resolution_reason"] = "resolution window missed"
                continue
            if not usable(f["id"].split("-")[0]):
                continue  # wait for the missing source within the resolution window
            if f["id"].startswith("tensao7"):
                f["outcome"] = 1 if index > 50 else 0
            elif f["id"].startswith("sismo7"):
                observations = [s.get("m6") for s in series if s["t"] >= f.get("watch_m6_from", "")]
                if any(v is not None and v > 0 for v in observations):
                    f["outcome"] = 1
                elif not observations or any(v is None for v in observations):
                    f["indeterminate"] = True
                    f["resolution_reason"] = "incomplete observation window"
                else:
                    f["outcome"] = 0
            elif f["id"].startswith("petroleo7"):
                oil_now = (state.get("signal_series") or [{}])[-1].get("oil")
                if oil_now is None or f.get("oil_from") is None:
                    f["indeterminate"] = True
                    continue
                f["outcome"] = int(oil_now > f["oil_from"] * 1.03)
            elif f["id"].startswith("composto7"):
                f["outcome"] = 1 if index >= (f.get("index_from") or 0) + 10 else 0
            elif f["id"].startswith("guerra7"):
                cur = ((state.get("tension") or {}).get("detail") or {}).get("war24_events")
                f["outcome"] = 1 if cur and f.get("war_from") and cur >= f["war_from"] * 1.2 else 0
            elif f["id"].startswith("drawdown7"):
                cur = ((state.get("tension") or {}).get("detail") or {}).get("markets_drawdown") or 0
                f["outcome"] = 1 if cur > 15 else 0
            elif f["id"].startswith("quota30"):
                cur = ((state.get("tension") or {}).get("detail") or {}).get("news_share30") or 0
                f["outcome"] = 1 if cur > 14 else 0
            elif f["id"].startswith("pais1"):
                f["outcome"] = 1 if by_country.get(f.get("country"), 0) > 0 else 0
            if f["outcome"] is not None:
                f["brier"] = round((f["prob"] - f["outcome"]) ** 2, 4)
                f["brier_baseline"] = round((f["baseline"] - f["outcome"]) ** 2, 4)
    state["forecasts"] = forecasts[-400:]
    done = [f for f in forecasts if f["outcome"] is not None]
    state["forecast_score"] = {
        "resolved": len(done), "open": sum(f["outcome"] is None and not f.get("indeterminate") for f in forecasts),
        "indeterminate": sum(bool(f.get("indeterminate")) for f in forecasts),
        "brier": round(sum(f["brier"] for f in done) / len(done), 4) if done else None,
        "brier_baseline": round(sum(f["brier_baseline"] for f in done) / len(done), 4) if done else None}
