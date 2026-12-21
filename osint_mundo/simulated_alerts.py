"""Phase 11: coverage report and simulated alerts.

Evaluates the already-approved high-impact thresholds against the current
state and records what *would* fire. Delivery is hard-disabled: no push,
email, webhook or external messaging is performed here, and no new alert
channel is activated. Unknown/missing inputs are reported as unknown,
never as a genuine negative.
"""
import math
import unicodedata

RULES = ("ipma", "quake_pt", "gdacs_iberia", "markets_drop", "vix",
         "oil_move", "tension", "portugal_headlines")
_PT_TERMS = ("portugal", "lisboa", "porto", "acores", "madeira", "algarve")
_IMPACT_TERMS = ("ataque", "guerra", "explosao", "sismo", "terremoto",
                 "incendio", "inundacao", "tempestade", "evacuacao",
                 "attack", "war", "explosion", "earthquake", "wildfire",
                 "flood", "storm", "evacuation")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or "").lower())
                   if not unicodedata.combining(c))


def _km(lat1, lon1, lat2, lon2):
    p = math.radians
    a = (math.sin(p(lat2 - lat1) / 2) ** 2
         + math.cos(p(lat1)) * math.cos(p(lat2)) * math.sin(p(lon2 - lon1) / 2) ** 2)
    return 6371 * 2 * math.asin(min(1, math.sqrt(a)))


def _pct(row):
    if isinstance(row, dict) and _num(row.get("close")) and _num(row.get("open")) and row["open"]:
        return (row["close"] - row["open"]) / row["open"] * 100
    return None


def evaluate(state):
    """Return {rule: (would_fire|None, evidence)}; None means unknown."""
    state = state if isinstance(state, dict) else {}
    quality = state.get("quality") or {}
    stale = set(quality.get("stale") or [])
    out = {}

    ipma = state.get("ipma")
    if isinstance(ipma, list):
        hits = [r for r in ipma if isinstance(r, dict)
                and str(r.get("level", "")).lower() in ("orange", "red")]
        out["ipma"] = (bool(hits), {"count": len(hits)})
    else:
        out["ipma"] = (None, {})

    quakes = state.get("quakes")
    if isinstance(quakes, list) and "disasters" not in stale:
        hits = []
        for q in quakes:
            if not isinstance(q, dict) or not _num(q.get("mag")) or q["mag"] < 5:
                continue
            if _num(q.get("lat")) and _num(q.get("lon")) and min(
                    _km(q["lat"], q["lon"], 38.72, -9.14),
                    _km(q["lat"], q["lon"], 38.7, -27.2),
                    _km(q["lat"], q["lon"], 32.65, -16.9)) <= 1500:
                hits.append(q["mag"])
        out["quake_pt"] = (bool(hits), {"count": len(hits),
                                        "max_mag": max(hits) if hits else None})
    else:
        out["quake_pt"] = (None, {})

    alerts = state.get("alerts")
    if isinstance(alerts, list) and "disasters" not in stale:
        hits = 0
        for a in alerts:
            if not isinstance(a, dict) or str(a.get("level", "")).lower() not in ("orange", "red"):
                continue
            title = _fold(a.get("title"))
            iberia = any(t in title for t in ("portugal", "spain", "espana"))
            if _num(a.get("lat")) and _num(a.get("lon")):
                iberia = iberia or (35 <= a["lat"] <= 44.5 and -10 <= a["lon"] <= 4) \
                    or (36 <= a["lat"] <= 40 and -32 <= a["lon"] <= -24) \
                    or (31.5 <= a["lat"] <= 33.5 and -18 <= a["lon"] <= -15.5)
            hits += bool(iberia)
        out["gdacs_iberia"] = (bool(hits), {"count": hits})
    else:
        out["gdacs_iberia"] = (None, {})

    markets = {m.get("name"): m for m in state.get("markets") or []
               if isinstance(m, dict)}
    drops = {n: _pct(markets.get(n)) for n in ("S&P 500", "Nasdaq")}
    if all(v is not None for v in drops.values()) and "markets" not in stale:
        worst = min(drops.values())
        out["markets_drop"] = (worst <= -3, {"worst_pct": round(worst, 2)})
    else:
        out["markets_drop"] = (None, {})

    vix_row = markets.get("VIX") or {}
    vix, vix_pct = vix_row.get("close"), _pct(vix_row)
    if _num(vix) and vix_pct is not None and "markets" not in stale:
        out["vix"] = (vix > 35 or vix_pct >= 40,
                      {"level": vix, "change_pct": round(vix_pct, 2)})
    else:
        out["vix"] = (None, {})

    oil_pct = _pct(markets.get("Petróleo WTI"))
    if oil_pct is not None and "markets" not in stale:
        out["oil_move"] = (abs(oil_pct) > 8, {"change_pct": round(oil_pct, 2)})
    else:
        out["oil_move"] = (None, {})

    index = (state.get("tension") or {}).get("index")
    if _num(index) and quality.get("coverage") == 100 and not quality.get("provisional"):
        out["tension"] = (index > 75, {"index": index})
    else:
        out["tension"] = (None, {})

    news = state.get("news")
    if isinstance(news, list) and news and "news" not in stale:
        hits = 0
        for n in news:
            title = _fold(n.get("title") if isinstance(n, dict) else "")
            if any(t in title for t in _PT_TERMS) and any(t in title for t in _IMPACT_TERMS):
                hits += 1
        out["portugal_headlines"] = (bool(hits), {"count": hits})
    else:
        out["portugal_headlines"] = (None, {})
    return out


def update_simulated_alerts(state, previous=None, observed=None):
    """Transition-only simulated episodes; delivery always disabled."""
    previous = previous if isinstance(previous, dict) else {}
    active = dict(previous.get("active") or {})
    events = list(previous.get("events") or [])
    results = evaluate(state)
    rules = {}
    for rule in RULES:
        flag, evidence = results[rule]
        rules[rule] = {"status": "unknown" if flag is None else
                       "would_fire" if flag else "clear", "evidence": evidence}
        if flag is None:
            continue  # unknown preserves episode, never clears it
        if flag and not active.get(rule):
            events.append({"rule": rule, "status": "would_fire",
                           "time": observed, **evidence})
        elif not flag and active.get(rule):
            events.append({"rule": rule, "status": "cleared",
                           "time": observed, **evidence})
        active[rule] = flag
    evaluable = sum(1 for r in rules.values() if r["status"] != "unknown")
    return {"mode": "simulated", "delivery_enabled": False,
            "observed": observed, "rules": rules, "active": active,
            "events": events[-50:],
            "coverage": {"evaluable": evaluable, "total": len(RULES),
                         "pct": round(evaluable / len(RULES) * 100),
                         "unknown": [r for r in RULES
                                     if rules[r]["status"] == "unknown"]}}
