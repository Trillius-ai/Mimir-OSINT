"""Local analytical notices, not official emergency warnings or predictions."""
from datetime import timedelta

from .forecast_eval import finite, timestamp


def update_notices(history, previous=None):
    """Transition-only notices. Retain the last 50; no external messaging."""
    previous = previous or {}
    active = dict(previous.get("active") or {})
    events = list(previous.get("events") or [])
    if not history:
        return {"active": active, "events": events[-50:]}
    current = history[-1]
    now = timestamp(current.get("t"))
    if not now:
        return {"active": active, "events": events[-50:]}
    coverage = current.get("coverage")
    conditions = {}
    if finite(coverage):
        conditions["coverage"] = (coverage < 80, {"coverage": coverage})
    base = []
    if coverage == 100 and not current.get("stale") and finite(current.get("index")):
        for row in history[:-1]:
            dt = timestamp(row.get("t"))
            if (dt and timedelta(hours=23) <= now - dt <= timedelta(hours=25)
                    and row.get("v") == current.get("v") and row.get("coverage") == 100
                    and not row.get("stale") and finite(row.get("index"))):
                base.append((abs((now - dt).total_seconds() - 86400), dt, row))
    if base:
        ref = min(base, key=lambda a: (a[0], a[1]))[2]
        delta = current["index"] - ref["index"]
        conditions["index_rise"] = (delta >= 10, {"change": delta, "score": current["index"],
                                                  "reference": ref["t"], "version": current.get("v")})
    else:
        # Missing comparison is unknown, not a recovery. Preserve episode state.
        conditions["index_rise"] = None
    for key, condition in conditions.items():
        if condition is None:
            continue
        flag, evidence = condition
        prior = active.get(key)
        if flag and not prior:
            events.append({"kind": key, "status": "active", "time": now.isoformat(), **evidence})
        elif not flag and prior:
            events.append({"kind": key, "status": "cleared", "time": now.isoformat(), **evidence})
        active[key] = flag
    return {"active": active, "events": events[-50:], "observed": now.isoformat(),
            "comparison_available": bool(base)}
