"""Sinais físicos e anomalia composta multi-domínio."""
from .forecast import _robust_z
from .military import REGIONS, stats_from_display
from .state import state


def update_signals(now, index, news, markets):
    """Sinais físicos: fluxo de petroleiros por zona, densidade militar, anomalia composta."""
    ships = state.get("ships") or []
    zones = {}
    for a in ships:
        z = zones.setdefault(a.get("zone", "?"), {"tankers": 0, "speed": []})
        if a.get("kind") == "Combustível":
            z["tankers"] += 1
            if a.get("sog"):
                z["speed"].append(a["sog"])
    zone_stats = {k: {"tankers": v["tankers"],
                      "avg_speed": round(sum(v["speed"]) / len(v["speed"]), 1) if v["speed"] else None}
                  for k, v in zones.items()}
    # Regiões militares sobre a lista COMPLETA da fonte (mil_stats, ver
    # military.py), não sobre a lista de exibição truncada a 300 — antes
    # as regiões somavam 300 mesmo com mais aeronaves reais e o regime de
    # truncagem alternava entre a recolha de 30 min e o loop de 5 min.
    stats = state.get("mil_stats")
    mil_v = 2 if stats else 1  # 1 = fallback de cache antiga (truncada)
    if not stats:
        stats = stats_from_display(state.get("mil") or [])
    regions = {name: (stats.get("regions") or {}).get(name, 0) for name in REGIONS}
    oil = next((m for m in markets if m["name"] == "Petróleo WTI"), None)
    sig_series = state.get("signal_series") or []
    entry = {"t": now.isoformat(), "zones": {k: v["tankers"] for k, v in zone_stats.items()},
             "mil_regions": regions, "mil_total": stats.get("total") or 0,
             "mil_hot": stats.get("hot") or 0, "mil_v": mil_v,
             "conflict": sum(1 for n in news if n.get("cat") == "Conflito"),
             "oil": oil["close"] if oil else None, "index": index}
    sig_series.append(entry)
    state["signal_series"] = sig_series[-2000:]

    def z_of(key_fn, value, entries=None):
        base = [key_fn(s) for s in (entries if entries is not None else sig_series[:-1])]
        base = [b for b in base if b is not None]
        return _robust_z(value, base)

    signals = []
    for zone, v in sorted(zone_stats.items()):
        z = z_of(lambda s, zn=zone: s.get("zones", {}).get(zn), v["tankers"])
        signals.append({"name": f"Petroleiros em {zone}", "value": v["tankers"],
                        "extra": f"vel. média {v['avg_speed']} kt" if v["avg_speed"] else "", "z": z})
    # Linha de base militar só com entradas do regime novo (lista completa):
    # misturar com as antigas truncadas criava anomalias falsas de regime.
    mil_base = [s for s in sig_series[:-1] if s.get("mil_v") == 2]
    for region, count in regions.items():
        z = z_of(lambda s, r=region: s.get("mil_regions", {}).get(r), count, mil_base)
        signals.append({"name": f"Aeronaves militares: {region}", "value": count, "extra": "", "z": z})
    z_conf = z_of(lambda s: s.get("conflict"), entry["conflict"])
    signals.append({"name": "Manchetes de conflito", "value": entry["conflict"], "extra": "", "z": z_conf})
    state["signals"] = signals
    hot = [s for s in signals if s["z"] is not None and abs(s["z"]) >= 2]
    state["composite"] = {"hot": len(hot), "domains": [s["name"] for s in hot],
                          "note": "Domínios em anomalia simultânea (|z|>=2). Dois ou mais é o sinal forte."}
    return zone_stats, regions, hot
