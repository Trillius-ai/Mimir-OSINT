"""Sinais físicos e anomalia composta multi-domínio."""
from .forecast import _robust_z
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
    mil = state.get("mil") or []
    regions = {"Europa": 0, "Médio Oriente": 0, "Ásia-Pacífico": 0, "Américas": 0, "Outros": 0}
    for a in mil:
        lat, lon = a["lat"], a["lon"]
        if 35 <= lat <= 70 and -12 <= lon <= 45:
            regions["Europa"] += 1
        elif 12 <= lat <= 42 and 32 <= lon <= 63:
            regions["Médio Oriente"] += 1
        elif -10 <= lat <= 55 and 63 <= lon <= 180:
            regions["Ásia-Pacífico"] += 1
        elif lon < -30:
            regions["Américas"] += 1
        else:
            regions["Outros"] += 1
    oil = next((m for m in markets if m["name"] == "Petróleo WTI"), None)
    sig_series = state.get("signal_series") or []
    entry = {"t": now.isoformat(), "zones": {k: v["tankers"] for k, v in zone_stats.items()},
             "mil_regions": regions, "mil_total": len(mil),
             "conflict": sum(1 for n in news if n.get("cat") == "Conflito"),
             "oil": oil["close"] if oil else None, "index": index}
    sig_series.append(entry)
    state["signal_series"] = sig_series[-2000:]

    def z_of(key_fn, value):
        base = [key_fn(s) for s in sig_series[:-1]]
        base = [b for b in base if b is not None]
        return _robust_z(value, base)

    signals = []
    for zone, v in sorted(zone_stats.items()):
        z = z_of(lambda s, zn=zone: s.get("zones", {}).get(zn), v["tankers"])
        signals.append({"name": f"Petroleiros em {zone}", "value": v["tankers"],
                        "extra": f"vel. média {v['avg_speed']} kt" if v["avg_speed"] else "", "z": z})
    for region, count in regions.items():
        z = z_of(lambda s, r=region: s.get("mil_regions", {}).get(r), count)
        signals.append({"name": f"Aeronaves militares: {region}", "value": count, "extra": "", "z": z})
    z_conf = z_of(lambda s: s.get("conflict"), entry["conflict"])
    signals.append({"name": "Manchetes de conflito", "value": entry["conflict"], "extra": "", "z": z_conf})
    state["signals"] = signals
    hot = [s for s in signals if s["z"] is not None and abs(s["z"]) >= 2]
    state["composite"] = {"hot": len(hot), "domains": [s["name"] for s in hot],
                          "note": "Domínios em anomalia simultânea (|z|>=2). Dois ou mais é o sinal forte."}
    return zone_stats, regions, hot
