"""Recolha principal de 30 em 30 minutos e índice de tensão."""
import json
import os
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from .backfill import backfill
from .config import CACHE_FILE, COLLECT_SECONDS
from .extra import collect_extra
from .fetch import fetch, fetch_json
from .forecast import update_forecasts
from .credibility import score_news
from .news import categorize
from .signals import update_signals
from .state import lock, state
from .war import collect_war
from .weather import collect_weather

def collect():
    errors = []
    quakes, news, markets, cyber, alerts, events = [], [], [], [], [], []
    try:
        d = fetch_json("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson")
        for f in d.get("features", [])[:40]:
            p, c = f["properties"], f["geometry"]["coordinates"]
            quakes.append({"mag": p["mag"], "place": p["place"], "lat": c[1], "lon": c[0],
                           "time": datetime.fromtimestamp(p["time"] / 1000, timezone.utc).isoformat(),
                           "url": p["url"], "tsunami": bool(p.get("tsunami"))})
    except Exception as e:
        errors.append(f"USGS: {e}")
    try:
        q = "(war OR conflict OR crisis OR attack OR protest OR coup OR ceasefire OR earthquake OR flood)"
        d = fetch_json("https://api.gdeltproject.org/api/v2/doc/doc?query=" + urllib.request.quote(q)
                       + "&mode=ArtList&maxrecords=60&format=json&timespan=24h&sort=DateDesc", timeout=40)
        seen = set()
        for a in d.get("articles", []):
            t = (a.get("title") or "").strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                news.append({"title": t, "url": a.get("url"), "domain": a.get("domain"),
                             "country": a.get("sourcecountry") or "", "cat": categorize(t)})
    except Exception as e:
        errors.append(f"GDELT: {e}")
    if len(news) < 10:
        for feed, domain in [("https://www.aljazeera.com/xml/rss/all.xml", "aljazeera.com"),
                             ("https://news.un.org/feed/subscribe/en/news/all/rss.xml", "news.un.org"),
                             ("https://feeds.bbci.co.uk/news/world/rss.xml", "bbc.com")]:
            try:
                xml = fetch(feed, timeout=20)
                for item in re.findall(r"<item>(.*?)</item>", xml, re.S)[:20]:
                    t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
                    link = re.search(r"<link>(.*?)</link>", item, re.S)
                    if t and link:
                        title = re.sub(r"<[^>]+>", "", t.group(1)).strip()
                        news.append({"title": title, "url": link.group(1).strip(),
                                     "domain": domain, "country": "", "cat": categorize(title)})
            except Exception as e:
                errors.append(f"RSS {domain}: {e}")
    news = score_news(news[:60])
    try:
        xml = fetch("https://www.gdacs.org/xml/rss.xml", timeout=25)
        for item in re.findall(r"<item>(.*?)</item>", xml, re.S)[:25]:
            t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
            link = re.search(r"<link>(.*?)</link>", item, re.S)
            lat = re.search(r"<geo:lat>(.*?)</geo:lat>", item)
            lon = re.search(r"<geo:long>(.*?)</geo:long>", item)
            level = re.search(r"<gdacs:alertlevel>(.*?)</gdacs:alertlevel>", item)
            if t:
                alerts.append({"title": re.sub(r"<[^>]+>", "", t.group(1)).strip(),
                               "url": link.group(1).strip() if link else "",
                               "level": level.group(1) if level else "",
                               "lat": float(lat.group(1)) if lat else None,
                               "lon": float(lon.group(1)) if lon else None})
    except Exception as e:
        errors.append(f"GDACS: {e}")
    try:
        d = fetch_json("https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=30", timeout=30)
        for ev in d.get("events", []):
            geo = (ev.get("geometry") or [{}])[-1]
            coords = geo.get("coordinates") or [None, None]
            if isinstance(coords[0], list):
                coords = coords[0]
            events.append({"title": ev["title"], "cat": ev["categories"][0]["title"],
                           "lon": coords[0], "lat": coords[1], "url": ev.get("link", "")})
    except Exception as e:
        errors.append(f"EONET: {e}")
    for symbol, name in [("^GSPC", "S&P 500"), ("^DJI", "Dow Jones"), ("^IXIC", "Nasdaq"),
                         ("CL=F", "Petróleo WTI"), ("GC=F", "Ouro"), ("EURUSD=X", "EUR/USD"),
                         ("BTC-USD", "Bitcoin"), ("^VIX", "VIX"), ("NG=F", "Gás natural"), ("ZW=F", "Trigo")]:
        try:
            d = fetch_json("https://query1.finance.yahoo.com/v8/finance/chart/"
                           + urllib.request.quote(symbol) + "?range=1d&interval=1d", timeout=15)
            meta = d["chart"]["result"][0]["meta"]
            markets.append({"name": name, "close": meta["regularMarketPrice"],
                            "open": meta.get("chartPreviousClose") or meta.get("previousClose")})
        except Exception as e:
            errors.append(f"Mercados {name}: {e}")
    try:
        d = fetch_json("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", timeout=30)
        for v in sorted(d.get("vulnerabilities", []), key=lambda v: v.get("dateAdded", ""), reverse=True)[:10]:
            cyber.append({"cve": v["cveID"], "name": v["vulnerabilityName"], "vendor": v["vendorProject"],
                          "added": v["dateAdded"], "ransomware": v.get("knownRansomwareCampaignUse") == "Known"})
    except Exception as e:
        errors.append(f"CISA: {e}")
    extra = collect_extra(errors)
    extra.update(collect_weather(errors))
    extra.update(collect_war(errors))
    # Índice de tensão transparente, 0 a 100
    conflict = sum(1 for n in news if n["cat"] == "Conflito")
    strong = sum(1 for q in quakes if q["mag"] >= 6)
    orange_red = sum(1 for a in alerts if a["level"].lower() in ("orange", "red"))
    drops = []
    for m in markets[:3]:
        if m["open"]:
            drops.append(max(0.0, -(m["close"] - m["open"]) / m["open"] * 100))
    mil = extra.get("mil") or state.get("mil") or []
    mil_hot = sum(1 for a in mil if (12 <= a["lat"] <= 42 and 32 <= a["lon"] <= 63)
                  or (35 <= a["lat"] <= 70 and 20 <= a["lon"] <= 45)
                  or (15 <= a["lat"] <= 40 and 105 <= a["lon"] <= 130))
    # Novos domínios: espaço, bens essenciais, ar e mar
    sw = extra.get("space_weather") or {}
    kp = sw.get("kp") or 0
    ast = extra.get("asteroids") or []
    ast_close = min([a.get("lunar", 99) for a in ast], default=99)
    space_pts = min(5, max(0, (kp - 3)) * 1.2 + (2 if ast_close < 1 else 1 if ast_close < 3 else 0))
    el = extra.get("electricity") or {}
    fd = extra.get("food") or {}
    comm = []
    for m in markets:
        if m["name"] in ("Petróleo WTI", "Gás natural", "Trigo") and m.get("open"):
            comm.append(abs((m["close"] - m["open"]) / m["open"] * 100))
    ess_pts = min(10, max(0, ((el.get("pt_avg") or 100) - 100) / 25)
                  + max(0, (fd.get("change_pct") or 0)) * 1.5
                  + (sum(comm) / len(comm) if comm else 0) * 0.8)
    aq = extra.get("air_quality") or {}
    mar = extra.get("marine") or {}
    airsea_pts = min(10, max(0, ((aq.get("european_aqi") or 0) - 40) / 12)
                     + max(0, (mar.get("wave_height") or 0) - 2) * 1.5)
    parts = {
        # War Map: só as últimas 24 h contam (o arquivo guarda 7 dias);
        # com o filtro de atores armados são ~200-500/dia, daí /120 até 5 pontos
        "Conflitos (manchetes + War Map)": min(25, conflict * 1.2 + min(5, sum(
            1 for e in (extra.get("war_events") or [])
            if e.get("ts", "") >= (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y%m%d%H%M%S")) / 120)),
        "Desastres e alertas": min(20, strong * 7 + orange_red * 3 + min(5, len(events) * 0.1)),
        "Mercados em queda": min(15, (sum(drops) / len(drops) if drops else 0) * 6),
        "Movimentos militares": min(10, len(mil) / 35 + mil_hot / 9),
        "Cibersegurança": min(5, sum(1 for c in cyber if c["ransomware"]) * 1.5 + sum(1 for c in cyber if c["added"] >= (datetime.now(timezone.utc) - timedelta(days=3)).date().isoformat()) * 0.5),
        "Espaço": space_pts,
        "Bens essenciais": ess_pts,
        "Ar e mar": airsea_pts,
    }
    index = round(sum(parts.values()))
    level = "Baixo" if index < 25 else "Moderado" if index < 45 else "Elevado" if index < 65 else "Severo"
    with lock:
        for key, val in [("quakes", quakes), ("news", news), ("markets", markets),
                         ("cyber", cyber), ("alerts", alerts), ("events", events)]:
            if val:
                state[key] = val
        state["tension"] = {"index": index, "level": level, "parts": {k: round(v, 1) for k, v in parts.items()}}
        state.update({k: v for k, v in extra.items() if v not in (None, [], {})})
        tracks = state.get("mil_tracks") or {}
        now_ts = datetime.now(timezone.utc).timestamp()
        for a in extra.get("mil", []):
            if a.get("hex"):
                pts = tracks.setdefault(a["hex"], [])
                if not pts or abs(pts[-1][0] - a["lat"]) + abs(pts[-1][1] - a["lon"]) > 0.01:
                    pts.append([a["lat"], a["lon"], now_ts])
                tracks[a["hex"]] = [pt for pt in pts if now_ts - pt[2] < 21600][-80:]
        state["mil_tracks"] = {k: v for k, v in tracks.items() if v and now_ts - v[-1][2] < 21600}
        state["errors"] = errors
        hist = state.get("history") or []
        hist.append({"t": datetime.now(timezone.utc).isoformat(), "index": index})
        state["history"] = hist[-500:]
        update_signals(datetime.now(timezone.utc), index, news, markets)
        update_forecasts(datetime.now(timezone.utc), index, news, quakes)
        state["updated"] = datetime.now(timezone.utc).isoformat()
        try:
            os.makedirs("/data", exist_ok=True)
            with open(CACHE_FILE, "w") as f:
                json.dump(state, f)
        except OSError:
            pass


def loop():
    try:
        with open(CACHE_FILE) as f:
            state.update(json.load(f))
    except Exception:
        pass
    try:
        backfill()
    except Exception:
        pass
    while True:
        try:
            collect()
        except Exception:
            pass
        time.sleep(COLLECT_SECONDS)
