"""Preenchimento retroativo de 180 dias a partir dos arquivos públicos."""
import os
from datetime import datetime, timedelta, timezone

from .fetch import fetch_json
from .state import state

def backfill():
    """Preenche retroativamente 180 dias: USGS, mercados e CISA têm arquivo público.
    GDELT histórico fica pendente enquanto a API limitar pedidos."""
    if state.get("backfill"):
        return
    from collections import Counter
    daily = {}
    def day(d):
        return daily.setdefault(d, {"date": d, "m6": 0, "quakes45": 0, "kev": 0, "spx_chg": None})
    try:
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=180)
        d = fetch_json("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
                       f"&starttime={start}&endtime={end}&minmagnitude=4.5&limit=20000", timeout=60)
        for f in d.get("features", []):
            dt = datetime.fromtimestamp(f["properties"]["time"] / 1000, timezone.utc).date().isoformat()
            day(dt)["quakes45"] += 1
            if f["properties"]["mag"] >= 6:
                day(dt)["m6"] += 1
    except Exception as e:
        state.setdefault("errors", []).append(f"Backfill USGS: {e}")
    try:
        d = fetch_json("https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=6mo&interval=1d", timeout=30)
        r = d["chart"]["result"][0]
        closes = r["indicators"]["quote"][0]["close"]
        prev = None
        for ts, close in zip(r["timestamp"], closes):
            if close is None:
                continue
            dt = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
            if prev:
                day(dt)["spx_chg"] = round((close - prev) / prev * 100, 3)
            prev = close
    except Exception as e:
        state.setdefault("errors", []).append(f"Backfill mercados: {e}")
    try:
        d = fetch_json("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", timeout=30)
        for v in d.get("vulnerabilities", []):
            if v.get("dateAdded"):
                day(v["dateAdded"])["kev"] += 1
    except Exception as e:
        state.setdefault("errors", []).append(f"Backfill CISA: {e}")
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=180)).isoformat()
    rows = [daily[k] for k in sorted(daily) if k >= cutoff]
    if rows:
        state["backfill"] = {"days": len(rows), "from": rows[0]["date"], "to": rows[-1]["date"],
                             "m6_total": sum(r["m6"] for r in rows),
                             "m6_per_day": round(sum(r["m6"] for r in rows) / max(1, len(rows)), 3),
                             "daily": rows}
