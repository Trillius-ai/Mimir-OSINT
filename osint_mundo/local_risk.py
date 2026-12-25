"""Índice de risco local canónico (referência: Lisboa) para histórico.

A UI calcula o risco local no browser para a cidade escolhida; isso não
é persistível nem comparável ao longo do tempo. Este módulo espelha a
mesma fórmula (pesos soma 100, ver docs/RISCO-LOCAL.md) no servidor,
para a cidade de referência Lisboa, e cada recolha guarda o resultado
na entrada de histórico — gráfico comparável ao sparkline global.

Componente sem dados sai do denominador (nunca zero); sem nenhum
componente, index é None e o gráfico mostra lacuna, não zero.
"""
import math
import re
from datetime import datetime, timedelta, timezone

LOCAL_FORMULA_VERSION = 1
REF_CITY = "Lisboa"
REF_LAT, REF_LON = 38.72, -9.14
REF_IPMA_AREA = "LSB"

# chave curta -> máximo (peso)
LOCAL_PART_MAX = {
    "quakes": 15, "ipma": 20, "sea": 20, "gdacs": 5, "env": 10,
    "cost": 5, "housing": 5, "unemployment": 5, "immigration": 5,
    "external": 10,
}


def _dist_km(lat, lon):
    r = math.pi / 180
    h = (math.sin((lat - REF_LAT) * r / 2) ** 2
         + math.cos(REF_LAT * r) * math.cos(lat * r)
         * math.sin((lon - REF_LON) * r / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))


def _level_pts(warnings, maximum):
    levels = {(w.get("level") or "").lower() for w in warnings}
    if "red" in levels:
        return float(maximum)
    if "orange" in levels:
        return maximum * 0.625
    return maximum * 0.25 if warnings else 0.0


def _clamp5(v):
    return min(5.0, max(0.0, v))


def _period_age_months(period, now):
    m = re.match(r"^(\d{4})-(?:Q([1-4])|(\d{2}))", period or "")
    if not m:
        return math.inf
    month = (int(m.group(2)) - 1) * 3 + 1 if m.group(2) else int(m.group(3))
    return (now.year - int(m.group(1))) * 12 + (now.month - month)


def _socio_row(state, key):
    rows = ((state.get("socioeconomic") or {}).get(key) or {}).get("rows") or []
    return rows[0] if rows else None


def local_risk(state, tension_parts, now=None, fetched_ok=None):
    """Risco local de Lisboa a partir do estado recolhido.

    fetched_ok: fontes recolhidas neste ciclo (quakes/alerts); sem ele,
    a presença da chave no estado decide. Devolve dict compacto para o
    histórico: index (ou None = lacuna), denom (cobertura /100), v e
    parts por chave curta (None = sem dados).
    """
    now = now or datetime.now(timezone.utc)
    fetched_ok = fetched_ok if fetched_ok is not None else set(state)
    parts = {}

    if "quakes" in fetched_ok:
        near = [q for q in state.get("quakes") or []
                if q.get("lat") is not None and q.get("lon") is not None
                and _dist_km(q["lat"], q["lon"]) < 800]
        parts["quakes"] = 15.0 if any((q.get("mag") or 0) >= 5.5 for q in near) \
            else 6.0 if near else 0.0
    else:
        parts["quakes"] = None

    ipma = None
    if "ipma" in state:
        ipma = [w for w in state.get("ipma") or []
                if w.get("area") == REF_IPMA_AREA]
    def is_sea(w):
        return bool(re.search(r"agita|marítim|maritim",
                              w.get("type") or "", re.I))
    parts["ipma"] = _level_pts([w for w in ipma if not is_sea(w)], 20) \
        if ipma is not None else None

    marine = state.get("marine") or {}
    wave = marine.get("wave_height")
    sea_candidates = []
    if ipma is not None:
        sea_candidates.append(_level_pts([w for w in ipma if is_sea(w)], 20))
    if wave is not None:
        sea_candidates.append(min(20.0, max(0.0, (wave - 2) * 4)))
    parts["sea"] = max(sea_candidates) if sea_candidates else None

    if "alerts" in fetched_ok:
        gd = [a for a in state.get("alerts") or []
              if (a.get("level") or "").lower() != "green"
              and a.get("lat") is not None and a.get("lon") is not None
              and _dist_km(a["lat"], a["lon"]) <= 750]
        parts["gdacs"] = 5.0 if gd else 0.0
    else:
        parts["gdacs"] = None

    aq = state.get("air_quality") or {}
    el = state.get("electricity") or {}
    fd = state.get("food") or {}
    sw = state.get("space_weather") or {}
    if aq or el or fd or sw:
        parts["env"] = min(10.0, (max(0.0, ((aq.get("european_aqi") or 0) - 40) / 6)
                                  + max(0.0, ((el.get("pt_avg") or 100) - 150) / 15)
                                  + max(0.0, (fd.get("change_pct") or 0) * 2)
                                  + max(0.0, ((sw.get("kp") or 0) - 4) * 3)) * 0.5)
    else:
        parts["env"] = None

    hicp = _socio_row(state, "prc_hicp_minr")
    parts["cost"] = _clamp5((hicp["value"] - 2) / 8 * 5) \
        if hicp and _period_age_months(hicp.get("period"), now) <= 6 else None
    hpi = _socio_row(state, "prc_hpi_q")
    parts["housing"] = _clamp5((hpi["value"] - 3) / 17 * 5) \
        if hpi and _period_age_months(hpi.get("period"), now) <= 15 else None
    unemp = _socio_row(state, "une_rt_m")
    parts["unemployment"] = _clamp5((unemp["value"] - 4) / 11 * 5) \
        if unemp and _period_age_months(unemp.get("period"), now) <= 6 else None

    imm = _socio_row(state, "migr_imm1ctz")
    pop = _socio_row(state, "demo_pjan")
    parts["immigration"] = None
    if imm and pop and (pop.get("value") or 0) > 0:
        try:
            fresh = int(imm.get("period")) >= now.year - 3
        except (TypeError, ValueError):
            fresh = False
        if fresh:
            rate = imm["value"] / pop["value"] * 100
            prev = imm.get("previous_value")
            change = (imm["value"] / prev - 1) * 100 if prev else None
            parts["immigration"] = _clamp5(
                0.7 * _clamp5((rate - 0.5) / 3.5 * 5)
                + 0.3 * (0.0 if change is None else _clamp5(change / 50 * 5)))

    tp = tension_parts or {}
    war_g = tp.get("Conflitos ativos (War Map)")
    mkt_g = tp.get("Mercados em queda")
    ess_g = tp.get("Bens essenciais")
    cyber_g = tp.get("Cibersegurança")
    if all(isinstance(v, (int, float)) and math.isfinite(v)
           for v in (war_g, mkt_g, ess_g, cyber_g)):
        cut24 = (now - timedelta(days=1)).strftime("%Y%m%d%H%M%S")
        europe = sum(1 for e in state.get("war_events") or []
                     if (e.get("ts") or "") >= cut24
                     and 35 <= (e.get("lat") or -999) <= 72
                     and -25 <= (e.get("lon") or -999) <= 45)
        parts["external"] = min(10.0,
                                min(3.0, war_g / 28 * 3)
                                + min(2.0, math.log10(1 + europe)
                                      / math.log10(501) * 2)
                                + min(2.0, mkt_g / 15 * 2)
                                + min(2.0, ess_g / 8 * 2)
                                + min(1.0, cyber_g / 10))
    else:
        parts["external"] = None

    present = {k: v for k, v in parts.items() if v is not None}
    denom = sum(LOCAL_PART_MAX[k] for k in present)
    index = round(sum(present.values()) / denom * 100) if denom else None
    return {
        "index": index,
        "denom": denom,
        "v": LOCAL_FORMULA_VERSION,
        "ref": REF_CITY,
        "parts": {k: (round(v, 1) if v is not None else None)
                  for k, v in parts.items()},
    }
