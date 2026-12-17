"""Aeronaves militares: fonte única de contagens (adsb.lol /v2/mil).

Antes havia dois regimes para a mesma fonte: a recolha de 30 em 30 min
ordenava as aeronaves "quentes" primeiro e truncava a lista de exibição a
300, enquanto o loop de trajetos de 5 em 5 min truncava a 300 na ordem da
API. As contagens por região dos sinais eram feitas sobre essa lista
truncada (somavam 300 mesmo com 342 aeronaves reais) e o componente do
índice usava o total bruto (``mil_total / 60``), que segue o ciclo diurno
da aviação militar — à noite na Europa o total é quase só EUA diurno.

Agora os dois caminhos chamam ``summarize_military`` sobre a lista
completa: as contagens (total, zonas quentes, regiões) são calculadas
antes de qualquer truncagem, e a lista de exibição (máx. 300, quentes
primeiro) é só para o mapa/API. O componente do índice já não usa o total
bruto: usa aeronaves em zonas quentes, regiões de tensão (Médio Oriente +
Ásia-Pacífico), escalada face à linha de base da mesma hora em dias
anteriores e navios militares, tudo com saturação.
"""
import math
import time
from datetime import datetime

DISPLAY_LIMIT = 300

# Zonas quentes (lat_min, lat_max, lon_min, lon_max). A ordem interessa:
# uma aeronave na sobreposição (35-42N, 32-45E) conta para o Médio Oriente.
HOT_BOXES = (
    ("Médio Oriente", 12, 42, 32, 63),
    ("Europa de Leste", 35, 70, 20, 45),
    ("Ásia-Pacífico", 15, 40, 105, 130),
)

REGIONS = ("Europa", "Médio Oriente", "Ásia-Pacífico", "Américas", "Outros")


def hot_box(lat, lon):
    """Nome da zona quente onde a aeronave está, ou None."""
    for name, la0, la1, lo0, lo1 in HOT_BOXES:
        if la0 <= lat <= la1 and lo0 <= lon <= lo1:
            return name
    return None


def is_hot(lat, lon):
    return hot_box(lat, lon) is not None


def region_of(lat, lon):
    """Região para os sinais físicos (partição completa do globo)."""
    if 35 <= lat <= 70 and -12 <= lon <= 45:
        return "Europa"
    if 12 <= lat <= 42 and 32 <= lon <= 63:
        return "Médio Oriente"
    if -10 <= lat <= 55 and 63 < lon <= 180:
        return "Ásia-Pacífico"
    if lon < -30:
        return "Américas"
    return "Outros"


def _valid(a):
    lat, lon = a.get("lat"), a.get("lon")
    return (isinstance(lat, (int, float)) and isinstance(lon, (int, float))
            and -90 <= lat <= 90 and -180 <= lon <= 180)


def summarize_military(ac, fetched=None):
    """Lista completa da fonte -> exibição truncada + contagens completas.

    Devolve dict pronto a fundir no estado: ``mil`` (máx. 300, quentes
    primeiro, para mapa/trajetos), ``mil_count`` (total real) e
    ``mil_stats`` (total, hot, hot_boxes, regions, fetched) calculado
    sobre a lista completa, antes da truncagem.
    """
    rows = [a for a in (ac or []) if isinstance(a, dict) and _valid(a)]
    regions = {name: 0 for name in REGIONS}
    boxes = {name: 0 for name, *_ in HOT_BOXES}
    for a in rows:
        regions[region_of(a["lat"], a["lon"])] += 1
        box = hot_box(a["lat"], a["lon"])
        if box:
            boxes[box] += 1
    # Quentes primeiro e depois por hex: regime determinístico, igual nos
    # dois coletores (30 min e 5 min) e independente da ordem da API —
    # a mesma aeronave não entra/sai da exibição por a fonte reordenar.
    ordered = sorted(rows, key=lambda a: (not is_hot(a["lat"], a["lon"]),
                                          a.get("hex") or ""))
    display = [{"hex": a.get("hex"), "lat": a["lat"], "lon": a["lon"],
                "flight": (a.get("flight") or "").strip(), "type": a.get("t") or a.get("type") or "",
                "track": a.get("track"), "gs": a.get("gs"),
                "alt": a.get("alt_baro", a.get("alt"))} for a in ordered[:DISPLAY_LIMIT]]
    stats = {"total": len(rows), "hot": sum(boxes.values()), "hot_boxes": boxes,
             "regions": regions, "fetched": fetched if fetched is not None else time.time()}
    return {"mil": display, "mil_count": len(rows), "mil_stats": stats}


def stats_from_display(mil):
    """Fallback para cache antiga sem mil_stats: contagens da lista guardada.

    A lista pode estar truncada a 300, por isso marca ``truncated`` para a
    validação/histórico saberem que não é a lista completa.
    """
    out = summarize_military(mil or [])
    stats = out["mil_stats"]
    stats["truncated"] = True
    stats["fetched"] = None
    return stats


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


def hot_baseline(signal_series, now):
    """Valores de mil_hot da mesma hora (±2 h) em dias anteriores.

    Só entradas do regime novo (``mil_v`` 2, contagens sobre a lista
    completa); as antigas vinham da lista truncada e não são comparáveis.
    Comparar com a mesma hora retira o ciclo diurno da escalada: um pico
    às 11h só conta se for anormal para as 11h, não por ser de dia.
    """
    out = []
    for s in signal_series or []:
        if s.get("mil_v") != 2 or s.get("mil_hot") is None:
            continue
        try:
            t = datetime.fromisoformat(s["t"])
        except (KeyError, TypeError, ValueError):
            continue
        if (now - t).total_seconds() < 12 * 3600:
            continue  # mesmo dia: ainda é o ciclo diurno, não linha de base
        hour_diff = abs(t.hour - now.hour)
        if min(hour_diff, 24 - hour_diff) <= 2:
            out.append(s["mil_hot"])
    return out


def military_points(stats, ships_mil=0, baseline_hot=None):
    """Componente "Movimentos militares" (0-10), sem total bruto diurno.

    - zonas quentes: 3,5 saturante em mil_hot (5 -> 0,4; 60 -> 2,7; 150 -> 3,4)
    - regiões de tensão: 3,0 saturante em Médio Oriente + Ásia-Pacífico
    - escalada: até 2,5 pelo z robusto de mil_hot vs mesma hora de dias
      anteriores (sem linha de base suficiente, 0 — neutro, não inventado)
    - navios militares: até 1,0
    O total só entra como contexto (detail/histórico), nunca como pontos.
    """
    stats = stats or {}
    hot = stats.get("hot") or 0
    regions = stats.get("regions") or {}
    tension_regions = (regions.get("Médio Oriente") or 0) + (regions.get("Ásia-Pacífico") or 0)
    z = _robust_z(hot, baseline_hot or [])
    breakdown = {
        "hot": 3.5 * (1 - math.exp(-hot / 40)),
        "regions": 3.0 * (1 - math.exp(-tension_regions / 30)),
        "escalation": min(2.5, max(0.0, z) * 0.8) if z is not None else 0.0,
        "ships": min(1.0, (ships_mil or 0) * 0.2),
    }
    points = min(10.0, sum(breakdown.values()))
    detail = {"mil_total": stats.get("total") or 0, "mil_hot": hot,
              "mil_regions": regions, "mil_hot_boxes": stats.get("hot_boxes") or {},
              "mil_esc_z": z,
              "mil_pts": {k: round(v, 2) for k, v in breakdown.items()}}
    return points, detail
