"""Índice de risco local canónico no servidor (todas as zonas suportadas).

A fórmula (pesos soma 100, ver docs/RISCO-LOCAL.md) vive só aqui: a UI
consome ``local_risks`` do /api para qualquer cidade pré-definida e não
recalcula nada. Lisboa é a referência persistida no histórico.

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

# Zonas suportadas = cidades pré-definidas da UI (FOCUS). Cidade livre
# por geocoding não tem score canónico: a UI mostra provisório/sem
# dados em vez de inventar uma fórmula no browser.
SUPPORTED_ZONES = [
    # (cidade, país, lat, lon)
    ("Lisboa", "Portugal", 38.72, -9.14), ("Porto", "Portugal", 41.16, -8.63),
    ("Faro", "Portugal", 37.02, -7.93), ("Funchal", "Portugal", 32.67, -16.92),
    ("Ponta Delgada", "Portugal", 37.74, -25.67),
    ("Madrid", "Espanha", 40.42, -3.70), ("Barcelona", "Espanha", 41.39, 2.17),
    ("Valência", "Espanha", 39.47, -0.38), ("Sevilha", "Espanha", 37.39, -5.99),
    ("Londres", "Reino Unido", 51.51, -0.13),
    ("Manchester", "Reino Unido", 53.48, -2.24),
    ("Edimburgo", "Reino Unido", 55.95, -3.19),
    ("Cardiff", "Reino Unido", 51.48, -3.18),
    ("Nova Iorque", "Estados Unidos", 40.71, -74.01),
    ("Washington", "Estados Unidos", 38.91, -77.04),
    ("Chicago", "Estados Unidos", 41.88, -87.63),
    ("Los Angeles", "Estados Unidos", 34.05, -118.24),
    ("Berlim", "Alemanha", 52.52, 13.40), ("Munique", "Alemanha", 48.14, 11.58),
    ("Hamburgo", "Alemanha", 53.55, 9.99),
    ("Paris", "França", 48.86, 2.35), ("Lyon", "França", 45.76, 4.83),
    ("Marselha", "França", 43.30, 5.37),
    ("Kyiv", "Ucrânia", 50.45, 30.52), ("Lviv", "Ucrânia", 49.84, 24.03),
    ("Odesa", "Ucrânia", 46.48, 30.72),
    ("Jerusalém", "Israel", 31.77, 35.21), ("Tel Aviv", "Israel", 32.09, 34.78),
    ("Haifa", "Israel", 32.79, 34.99),
]
# Áreas de aviso IPMA (código -> lat/lon), espelho da UI antiga.
IPMA_AREAS = {
    "VCT": (41.69, -8.83), "BRG": (41.55, -8.42), "PTO": (41.16, -8.63),
    "VRL": (41.30, -7.74), "BGC": (41.81, -6.76), "AVR": (40.64, -8.65),
    "VIS": (40.66, -7.91), "GDA": (40.54, -7.27), "CBR": (40.20, -8.41),
    "LRA": (39.74, -8.81), "CBO": (39.82, -7.49), "STM": (39.24, -8.69),
    "PTG": (39.29, -7.43), "LSB": (38.72, -9.14), "STB": (38.52, -8.89),
    "EVR": (38.57, -7.91), "BJA": (38.02, -7.86), "FAR": (37.02, -7.93),
    "ACE": (37.74, -25.67), "AOC": (38.60, -28.00), "AOR": (39.45, -31.20),
    "MCN": (32.80, -17.00), "MCS": (32.65, -16.90), "MRM": (32.72, -16.98),
    "MPS": (33.06, -16.35),
}

# chave curta -> máximo (peso)
LOCAL_PART_MAX = {
    "quakes": 15, "ipma": 20, "sea": 20, "gdacs": 5, "env": 10,
    "cost": 5, "housing": 5, "unemployment": 5, "immigration": 5,
    "external": 10,
}


def _dist_km(lat, lon, ref_lat=REF_LAT, ref_lon=REF_LON):
    r = math.pi / 180
    h = (math.sin((lat - ref_lat) * r / 2) ** 2
         + math.cos(ref_lat * r) * math.cos(lat * r)
         * math.sin((lon - ref_lon) * r / 2) ** 2)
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


def local_risk(state, tension_parts, now=None, fetched_ok=None,
               city=REF_CITY, country="Portugal", lat=REF_LAT, lon=REF_LON):
    """Risco local canónico de uma zona suportada.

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
                and _dist_km(q["lat"], q["lon"], lat, lon) < 800]
        parts["quakes"] = 15.0 if any((q.get("mag") or 0) >= 5.5 for q in near) \
            else 6.0 if near else 0.0
    else:
        parts["quakes"] = None

    ipma = None
    ipma_area = None
    if country == "Portugal" and "ipma" in state:
        # Área de aviso mais próxima (<=180 km), como a UI fazia.
        nearest = min(IPMA_AREAS.items(),
                      key=lambda kv: _dist_km(kv[1][0], kv[1][1], lat, lon))
        if _dist_km(nearest[1][0], nearest[1][1], lat, lon) <= 180:
            ipma_area = nearest[0]
            ipma = [w for w in state.get("ipma") or []
                    if w.get("area") == ipma_area]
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
    if wave is not None and city == REF_CITY:
        sea_candidates.append(min(20.0, max(0.0, (wave - 2) * 4)))
    parts["sea"] = max(sea_candidates) if sea_candidates else None

    if "alerts" in fetched_ok:
        gd = [a for a in state.get("alerts") or []
              if (a.get("level") or "").lower() != "green"
              and a.get("lat") is not None and a.get("lon") is not None
              and _dist_km(a["lat"], a["lon"], lat, lon) <= 750]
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

    pt = country == "Portugal"
    hicp = _socio_row(state, "prc_hicp_minr") if pt else None
    parts["cost"] = _clamp5((hicp["value"] - 2) / 8 * 5) \
        if hicp and _period_age_months(hicp.get("period"), now) <= 6 else None
    hpi = _socio_row(state, "prc_hpi_q") if pt else None
    parts["housing"] = _clamp5((hpi["value"] - 3) / 17 * 5) \
        if hpi and _period_age_months(hpi.get("period"), now) <= 15 else None
    unemp = _socio_row(state, "une_rt_m") if pt else None
    parts["unemployment"] = _clamp5((unemp["value"] - 4) / 11 * 5) \
        if unemp and _period_age_months(unemp.get("period"), now) <= 6 else None

    imm = _socio_row(state, "migr_imm1ctz") if pt else None
    pop = _socio_row(state, "demo_pjan") if pt else None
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
        "ref": city, "country": country, "ipma_area": ipma_area,
        "ts": now.isoformat(),
        "parts": {k: (round(v, 1) if v is not None else None)
                  for k, v in parts.items()},
    }


def local_risks(state, tension_parts, now=None, fetched_ok=None):
    """Mapa cidade -> risco canónico para todas as zonas suportadas."""
    return {city: local_risk(state, tension_parts, now=now,
                             fetched_ok=fetched_ok, city=city,
                             country=country, lat=lat, lon=lon)
            for city, country, lat, lon in SUPPORTED_ZONES}
