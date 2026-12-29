"""Recolha principal de 30 em 30 minutos e índice de tensão."""
import copy
import json
import logging
import math
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from .archive_feeds import collect_archive_feeds
from .backfill import backfill
from .config import CACHE_FILE, COLLECT_SECONDS
from .context import prune_retired_context
from .credibility import score_news
from .cyber import collect_cyber_panel, cyber_points, kev_stats
from .eonet import API as EONET_API
from .eonet import disaster_points, parse_catalogue, shadow_score
from .escalation import update_escalation
from .event_map import update_event_map
from .evidence import archive_cycle
from .extra import collect_extra
from .fetch import fetch, fetch_json, friendly_error
from .forecast import update_forecasts
from .headline_sources import collect_headlines
from .historical_backfill import update_historical_backfill
from .historical_import import HistoricalImporter, import_due
from .history import FORMULA_VERSION, append_history, build_entry
from .impact_queue import refresh_impacts
from .impact_summary import summarize
from .intelligence import invalidate_intelligence
from .local_risk import local_risk, local_risks
from .market_assets import MARKET_ASSETS
from .maturity_summary import schedule as schedule_maturity
from .military import hot_baseline, military_points, stats_from_display
from .notices import update_notices
from .operations import observe
from .opportunities import update_opportunities
from .quality import apply_quality, gdelt_weight_factor
from .reliability import refresh_reliability
from .review_assistant import refresh_assistant
from .review_queue import refresh_queue
from .seismic import compare_catalogues, parse_catalog
from .signals import update_signals
from .simulated_alerts import update_simulated_alerts
from .source_cache import cache_age_hours, cache_fresh, record_cache
from .source_health import NEWS_MAX_AGE, TIMELINE_MAX_AGE, ship_data_fresh
from .source_rating import update_source_rating
from .state import cache_ready, lock, state
from .storage import prepare_archive_search, read_forecast_archive, record_snapshot, save_cache
from .ucdp import collect_ucdp
from .validate import validate_state
from .war import collect_war
from .weather import collect_weather

logger = logging.getLogger(__name__)


def collect():
    errors = []
    quakes, news, markets, cyber, alerts, events = [], [], [], [], [], []
    # Sucesso por fonte nesta recolha, para a frescura por componente do
    # histórico: componente calculado sem a fonte é stale/em falta, mesmo
    # que o estado continue a mostrar os dados antigos.
    fetched_ok = set()
    quake_complete = None
    quake_observed_at = None
    forecast_quakes = []
    try:
        with observe("dataset", "usgs") as observation:
            d = fetch_json("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson")
            forecast_quakes = parse_catalog(d, "USGS", 1000)
            quakes = parse_catalog(d, "USGS", 40) if len(d["features"]) > 40 else list(forecast_quakes)
            fetched_at = datetime.now(timezone.utc)
            try:
                generated = datetime.fromtimestamp(d["metadata"]["generated"] / 1000, timezone.utc)
                fresh_feed = timedelta(0) <= fetched_at - generated <= timedelta(hours=2)
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                generated, fresh_feed = fetched_at, False
            quake_observed_at = (generated if fresh_feed else fetched_at).isoformat()
            quake_complete = fresh_feed and len(d["features"]) == len(forecast_quakes)
            fetched_ok.add("quakes")
            observation.count = len(forecast_quakes)
            observation.result = "partial" if not quake_complete else "empty" if not forecast_quakes else "ok"
    except Exception as e:
        errors.append(f"USGS: {e}")
    # Keep mutable collection metadata private until the normal locked commit.
    with lock:
        previous = {key: state.get(key) for key in
                    ("news", "news_source", "news_fetched", "news_conflict_30d", "rss_quota", "ucdp_candidate")}
        gdelt_meta = json.loads(json.dumps(state.get("gdelt_doc") or {}))
        rss_meta = json.loads(json.dumps(state.get("rss_status") or {}))
    news, news_source, news_fetched, nc30, gdelt_status, rss_quota = collect_headlines(
        previous, gdelt_meta, rss_meta, fetch, time.time, errors)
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
        fetched_ok.add("alerts")
    except Exception as e:
        errors.append(f"GDACS: {e}")
    eonet = None
    cached_eonet = state.get("eonet_coverage") if isinstance(state.get("eonet_coverage"), dict) else {}
    if cache_fresh("eonet", cached_eonet.get("fetched"), time.time()) and state.get("events") is not None:
        # Cache de cortesia declarada (TTL 1 h): idade/contadores no
        # estado; fora do TTL pede-se outra vez, stale nunca escondido.
        events, eonet = list(state.get("events") or []), dict(cached_eonet)
        fetched_ok.add("events")
        record_cache(state, "eonet", True, eonet.get("fetched"), time.time())
    else:
        try:
            with observe("dataset", "eonet") as observation:
                # The API's uncapped open-event response is counted independently from
                # its first 30 display rows. The deployed v4 still uses that sample.
                events, eonet = parse_catalogue(fetch_json(EONET_API, timeout=30))
                eonet["fetched"] = time.time()
                fetched_ok.add("events")
                observation.count = eonet["unique_events"]
                observation.result = "empty" if not observation.count else "ok"
            record_cache(state, "eonet", False, eonet.get("fetched"), time.time())
        except Exception as e:
            errors.append(f"EONET: {e}")
            eonet = dict(cached_eonet) or None  # idade visível; stale assinalado
            record_cache(state, "eonet", False, cached_eonet.get("fetched"), time.time())
    quotes = {}
    for asset in MARKET_ASSETS:
        symbol, name = asset.symbol, asset.name
        quotes[symbol] = None
        try:
            d = fetch_json("https://query1.finance.yahoo.com/v8/finance/chart/"
                           + urllib.request.quote(symbol) + "?range=1d&interval=1d", timeout=15)
            meta = d["chart"]["result"][0]["meta"]
            markets.append({"name": name, "close": meta["regularMarketPrice"],
                            "open": meta.get("chartPreviousClose") or meta.get("previousClose")})
            quotes[symbol] = (time.time(), meta)
        except Exception as e:
            errors.append(f"Mercados {name}: {e}")
    kev = {}
    cached_kev = state.get("cyber_kev") if isinstance(state.get("cyber_kev"), dict) else {}
    if cache_fresh("kev", cached_kev.get("fetched_at"), time.time()) and cached_kev.get("total") is not None:
        kev, cyber = dict(cached_kev), cached_kev.get("recent") or []
        fetched_ok.add("cyber")
        record_cache(state, "kev", True, kev.get("fetched_at"), time.time())
    else:
        try:
            d = fetch_json("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", timeout=30)
            kev = kev_stats(d.get("vulnerabilities", []))
            kev["fetched_at"] = time.time()
            fetched_ok.add("cyber")
            cyber = kev["recent"]
            record_cache(state, "kev", False, kev["fetched_at"], time.time())
        except Exception as e:
            errors.append(f"CISA: {e}")
            kev = dict(cached_kev)
            cyber = kev.get("recent") or []
            record_cache(state, "kev", False, kev.get("fetched_at"), time.time())
    cyber_panel = collect_cyber_panel(state, errors)
    extra = collect_extra(errors)
    seismic = compare_catalogues(quakes if "quakes" in fetched_ok else None,
                                 extra.get("emsc"), datetime.now(timezone.utc))
    if nc30:
        # Persistir (ou manter) a quota de 30 dias no estado; sem isto,
        # cada recolha voltava a pedir ao GDELT e arriscava um 429.
        extra["news_conflict_30d"] = nc30
    extra.update(collect_weather(errors, state.get("weather_status"), state.get("weather")))
    extra.update(collect_war(errors))
    ucdp_candidate = collect_ucdp(previous.get("ucdp_candidate"), fetch, time.time(), errors)
    # Índice de tensão transparente, 0 a 100
    conflict = sum(1 for n in news if n["cat"] == "Conflito")
    strong = sum(1 for q in quakes if q["mag"] >= 6)
    orange_red = sum(1 for a in alerts if a["level"].lower() in ("orange", "red"))
    drops = []
    for m in markets[:3]:
        if m["open"]:
            drops.append(max(0.0, -(m["close"] - m["open"]) / m["open"] * 100))
    # Militares: contagens da lista completa (mil_stats, military.py),
    # venham da recolha de 30 min ou do loop de 5 min — nunca recontar a
    # lista de exibição truncada a 300.
    mil_stats = extra.get("mil_stats") or state.get("mil_stats") \
        or stats_from_display(state.get("mil") or [])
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
    ess_pts = min(8, max(0, ((el.get("pt_avg") or 100) - 100) / 25)
                  + max(0, (fd.get("change_pct") or 0)) * 1.5
                  + (sum(comm) / len(comm) if comm else 0) * 0.8)
    aq = extra.get("air_quality") or {}
    mar = extra.get("marine") or {}
    airsea_pts = min(10, max(0, ((aq.get("european_aqi") or 0) - 40) / 12)
                     + max(0, (mar.get("wave_height") or 0) - 2) * 1.5)
    # Conflitos ATIVOS (War Map/GDELT com ator armado), não manchetes:
    # intensidade ponderada por tipo e menções nas últimas 24 h, amplitude
    # geográfica e escalada (últimas 6 h contra as 18 h anteriores).
    war = extra.get("war_events") or state.get("war_events") or []
    now = datetime.now(timezone.utc)
    cut24 = (now - timedelta(days=1)).strftime("%Y%m%d%H%M%S")
    cut6 = (now - timedelta(hours=6)).strftime("%Y%m%d%H%M%S")
    weights = {"19": 3, "20": 6, "18": 2, "15": 1}
    def war_score(rows):
        return sum(weights.get(e.get("root"), 1)
                   * (1 + math.log10(max(1, e.get("mentions") or 1))) for e in rows)
    war24 = [e for e in war if e.get("ts", "") >= cut24]
    war6 = [e for e in war24 if e.get("ts", "") >= cut6]
    score24, score6 = war_score(war24), war_score(war6)
    prior_rate = (score24 - score6) / 18 if score24 > score6 else 0
    escalation = (score6 / 6) / prior_rate if prior_rate else 1.0
    war_countries = len({e.get("country") for e in war24 if e.get("country")})
    war_pts = min(28, 22 * (1 - math.exp(-score24 / 1800))
                  + min(3, war_countries / 15)
                  + min(3, max(0, escalation - 1) * 3))
    with lock:
        ships = list(state.get("ships") or [])
        ship_meta = dict(state.get("ship_source_status") or {})
    ships_mil = sum(1 for a in ships if a.get("kind") == "Militar")
    # Componente militar v3: hot/regiões/escalada/navios, sem o total
    # bruto (mil_total/60 seguia o ciclo diurno). Escalada compara
    # mil_hot com a mesma hora em dias anteriores (só regime novo).
    mil_pts, mil_detail = military_points(
        mil_stats, ships_mil,
        baseline_hot=hot_baseline(state.get("signal_series"), now))
    vix = next((m["close"] for m in markets if m["name"] == "VIX"), 0) or 0
    ioda = extra.get("ioda") or state.get("ioda") or []
    ioda_bad = sum(1 for c in ioda if (c.get("score") or 0) > 50000)
    fires = sum(1 for e in events if "fire" in (e.get("cat", "") + e.get("title", "")).lower())
    # Mercados: não é só o dia. Drawdown desde o pico de 6 meses e tendência
    # de 3 meses dos índices contam mais do que uma sessão verde no meio
    # de uma correção.
    hist = (extra.get("market_history") or state.get("market_history") or {}).get("series") or {}
    drawdowns, ret3 = [], []
    for name in ("S&P 500", "Dow Jones", "Nasdaq"):
        closes = [pt[1] for pt in hist.get(name, []) if pt[1]]
        if len(closes) > 63:
            drawdowns.append(max(0.0, (1 - closes[-1] / max(closes)) * 100))
            ret3.append((closes[-1] / closes[-64] - 1) * 100)
    avg_dd = sum(drawdowns) / len(drawdowns) if drawdowns else 0
    avg_ret3 = sum(ret3) / len(ret3) if ret3 else 0
    markets_pts = min(15, min(4, (sum(drops) / len(drops) if drops else 0) * 2)
                      + min(6, avg_dd * 0.4)
                      + min(3, max(0, -avg_ret3) * 0.25)
                      + min(2, max(0, (vix - 20) / 4)))
    # Sinais cruzados: anomalia composta (sinais físicos) e mercados de
    # previsão geopolíticos entram no índice, com peso pequeno.
    hot = (state.get("composite") or {}).get("hot", 0)
    pm = extra.get("polymarket") or state.get("polymarket") or []
    pm_risk = max([min(p.get("prob") or 0, 1 - (p.get("prob") or 0)) for p in pm], default=0)
    cross_pts = min(2, hot * 0.5 + pm_risk * 1.5)
    cyber_pts, cyber_detail = cyber_points(kev, cyber_panel, ioda)
    parts = {
        "Conflitos ativos (War Map)": war_pts,
        "Sinais cruzados (anomalia + Polymarket)": cross_pts,
        "Manchetes de conflito (30 dias)": min(5, (nc30.get("share") or 0) * 0.3
                                               + min(1, max(0, (nc30.get("share7") or 0)
                                                            - (nc30.get("share") or 0)) * 0.5))
            if nc30.get("share") is not None else min(5, conflict * 0.8),
        "Desastres e alertas": disaster_points(strong, orange_red, len(events), fires),
        "Mercados em queda": markets_pts,
        "Movimentos militares": mil_pts,
        "Cibersegurança": cyber_pts,
        "Espaço": space_pts,
        "Bens essenciais": ess_pts,
        "Ar e mar": min(5, airsea_pts / 2),
    }
    # Frescura por componente para o histórico instrumentado: idade da
    # fonte realmente usada e quais componentes assentam em dados velhos
    # ou em falta (fallback do estado, fonte em baixo, cache antiga).
    def _age(ts):
        return max(0.0, time.time() - ts) if ts else None
    war_stamp = state.get("war_last_stamp") or ""
    try:
        war_age = _age(datetime.strptime(war_stamp, "%Y%m%d%H%M%S")
                       .replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        war_age = None
    mh_age = _age((extra.get("market_history") or state.get("market_history") or {}).get("fetched"))
    nc_age = _age(nc30.get("fetched")) if nc30.get("share") is not None else _age(news_fetched) if news else None
    mil_age = _age(mil_stats.get("fetched"))
    fresh_s = {
        "war": war_age,
        "cross": 1800 if state.get("composite") else None,  # anomalia do ciclo anterior
        "news": nc_age,
        "disasters": 0 if {"quakes", "alerts"} <= fetched_ok else None,
        "markets": mh_age if drawdowns else (0 if markets else None),
        "military": mil_age,
        "cyber": 0 if "cyber" in fetched_ok and "ioda" in extra else None,
        "space": 0 if "space_weather" in extra else None,
        "essentials": 0 if "electricity" in extra else None,
        "airsea": 0 if "air_quality" in extra else None,
    }
    stale = []
    if war_age is None or war_age > 7200 or any(e.startswith("WarMap") for e in errors):
        stale.append("war")
    if not state.get("composite") or "polymarket" not in extra:
        stale.append("cross")
    if nc_age is None or nc_age > (TIMELINE_MAX_AGE if nc30.get("share") is not None else NEWS_MAX_AGE):
        stale.append("news")
    if not {"quakes", "alerts", "events"} <= fetched_ok:
        stale.append("disasters")
    if len(markets) < 10 or mh_age is None or mh_age > 13 * 3600:
        stale.append("markets")
    if mil_age is None or mil_age > 1800 or mil_stats.get("truncated") or not ship_data_fresh(ship_meta, time.time()):
        stale.append("military")
    if "cyber" not in fetched_ok or "ioda" not in extra or any(
            (cyber_panel.get(key) is None or _age(cyber_panel.get(key)) is None
             or _age(cyber_panel.get(key)) > max_age)
            for key, max_age in (("sec_fetched", 13*3600), ("ransom_fetched", 13*3600), ("ai_fetched", 48*3600))):
        stale.append("cyber")
    if "space_weather" not in extra or "asteroids" not in extra:
        stale.append("space")
    if "electricity" not in extra or "food" not in extra or not comm or el.get("date") != now.date().isoformat():
        stale.append("essentials")
    if "air_quality" not in extra or "marine" not in extra:
        stale.append("airsea")
    # GDELT timeline quota older than 72 h keeps contributing, but at a
    # published reduced weight (quality.py) instead of full carry-over.
    gdelt_factor = gdelt_weight_factor(nc_age) if nc30.get("share") is not None else 1.0
    news_points_raw = parts["Manchetes de conflito (30 dias)"]
    degraded = {"news": gdelt_factor} if gdelt_factor < 1 else None
    parts, quality = apply_quality(parts, stale, state.get("tension") or {},
                                   state.get("quality"), degraded=degraded)
    # Headline diversity is measured, not assumed: domain count and the
    # largest domain share of visible headlines.
    from collections import Counter as _Counter
    _domains = _Counter(n.get("domain") or "" for n in news)
    quality["headline_domains"] = len([d for d in _domains if d])
    quality["headline_top_domain_share"] = round(
        max(_domains.values()) / len(news), 3) if news else None
    quality["rss_quota"] = rss_quota
    quality["ucdp_candidate"] = ucdp_candidate
    quality["source_cache"] = {
        src: {"age_hours": cache_age_hours(
                  (kev.get("fetched_at") if src == "kev" else
                   extra.get("ioda_fetched_at", state.get("ioda_fetched_at")) if src == "ioda" else
                   (eonet or {}).get("fetched")), time.time()),
              "ttl_hours": (state.get("source_cache") or {}).get(src, {}).get("ttl_hours"),
              "status": (state.get("source_cache") or {}).get(src, {}).get("status"),
              "hits": (state.get("source_cache") or {}).get(src, {}).get("hits"),
              "misses": (state.get("source_cache") or {}).get(src, {}).get("misses")}
        for src in ("kev", "ioda", "eonet")}
    index = round(sum(parts.values()))
    shadow = shadow_score(parts, index, quality, eonet, strong, orange_red)
    level = "Baixo" if index < 30 else "Moderado" if index < 50 else "Elevado" if index < 70 else "Severo"
    inputs = {
        "war24": len(war24), "war_countries": war_countries,
        "war_esc": round(escalation, 2), "news_share30": nc30.get("share"),
        "news_share7": nc30.get("share7"),
        "gdelt_age_h": round(nc_age / 3600, 1) if nc_age is not None else None,
        "gdelt_weight": gdelt_factor, "news_points_raw": round(news_points_raw, 2),
        "quakes_m6": strong,
        "orange_red": orange_red, "markets_dd": round(avg_dd, 1),
        "markets_ret3m": round(avg_ret3, 1), "vix": vix,
        "mil_total": mil_detail["mil_total"], "mil_hot": mil_detail["mil_hot"],
        "mil_regions": mil_detail["mil_regions"], "mil_esc_z": mil_detail["mil_esc_z"],
        "ships_mil": ships_mil, "composite_hot": hot, "pm_risk": round(pm_risk, 3),
        "ioda_bad": ioda_bad, "cyber": cyber_detail, "kp": kp,
        "ast_lunar": ast_close if ast_close < 99 else None,
        "elec_pt_avg": el.get("pt_avg"), "food_chg": fd.get("change_pct"),
        "aqi": aq.get("european_aqi"), "wave": mar.get("wave_height"),
    }
    with lock:
        for key, val in [("quakes", quakes), ("news", news), ("markets", markets),
                         ("cyber", cyber), ("alerts", alerts), ("events", events)]:
            if val or key in fetched_ok or key == "news":
                state[key] = val
        invalidate_intelligence(state, news)
        state["seismic_comparison"] = seismic
        state["quality"] = quality
        state["eonet_coverage"] = eonet
        state["index_shadow"] = shadow
        state["tension"] = {"index": index, "level": level, "v": FORMULA_VERSION,
                            "parts": {k: round(v, 1) for k, v in parts.items()},
                            "detail": {"war24_events": len(war24), "war_countries": war_countries,
                                       "war_escalation": round(escalation, 2),
                                       **mil_detail,
                                       "ships_mil": ships_mil, "vix": vix,
                                       "markets_drawdown": round(avg_dd, 1),
                                       "markets_ret3m": round(avg_ret3, 1),
                                       "news_share30": nc30.get("share"),
                                       "news_articles30": nc30.get("articles"),
                                       "rss_quota": rss_quota, "ucdp_candidate": ucdp_candidate,
                                       "gdelt_age_hours": round(nc_age / 3600, 1) if nc_age is not None else None,
                                       "gdelt_weight_factor": gdelt_factor,
                                       "news_points_raw": round(news_points_raw, 2),
                                       "cyber": cyber_detail}}
        state["cyber_kev"] = kev
        state["cyber_panel"] = cyber_panel
        # These parsers distinguish a valid empty observation from failure
        # (failure omits the key); never leave old rows beside a fresh zero.
        valid_empty = {"mil", "ipma", "emsc"}
        state.update({k: v for k, v in extra.items()
                      if v not in (None, [], {}) or (k in valid_empty and v == [])})
        tracks = state.get("mil_tracks") or {}
        now_ts = datetime.now(timezone.utc).timestamp()
        for a in extra.get("mil", []):
            if a.get("hex"):
                pts = tracks.setdefault(a["hex"], [])
                if not pts or abs(pts[-1][0] - a["lat"]) + abs(pts[-1][1] - a["lon"]) > 0.01:
                    pts.append([a["lat"], a["lon"], now_ts])
                tracks[a["hex"]] = [pt for pt in pts if now_ts - pt[2] < 21600][-80:]
        state["mil_tracks"] = {k: v for k, v in tracks.items() if v and now_ts - v[-1][2] < 21600}
        state.pop("ukraine_front", None)
        state["gdelt_status"] = gdelt_status
        state["gdelt_doc"] = gdelt_meta
        state["rss_status"] = rss_meta
        state["news_source"] = news_source
        state["news_fetched"] = news_fetched
        state["rss_quota"] = rss_quota
        state["ucdp_candidate"] = ucdp_candidate
        state["errors"] = [friendly_error(e) for e in errors]
        # Histórico instrumentado: parts, inputs, frescura/stale por
        # componente e versão da fórmula (history.py). A API emagrece-o.
        entry = build_entry(datetime.now(timezone.utc), index, parts, inputs, fresh_s, stale)
        entry["coverage"] = quality["coverage"]
        # Risco local canónico (Lisboa) na mesma entrada: série
        # histórica comparável ao índice global; lacuna = index None.
        entry["local"] = local_risk(state, parts, fetched_ok=fetched_ok)
        # Fonte única (fase 23): o mesmo objeto canónico fica top-level
        # no /api; a UI consome-o para Lisboa em vez de recalcular a
        # fórmula no browser (drift backend/frontend eliminado).
        state["local_risk"] = entry["local"]
        # Todas as zonas suportadas canónicas no servidor (fase 23c):
        # a UI consome sem recalcular a fórmula para nenhuma cidade.
        state["local_risks"] = local_risks(state, parts, fetched_ok=fetched_ok)
        state["local_risks"][entry["local"]["ref"]] = entry["local"]
        entry["shadow"] = shadow
        append_history(state, entry)
        update_signals(datetime.now(timezone.utc), index, news, markets)
        update_forecasts(datetime.now(timezone.utc), index, news, forecast_quakes, war24, quality=quality,
                         quake_complete=quake_complete, quake_observed_at=quake_observed_at)
        # Fase 32: hipóteses sombra (sem execução/alertas) a partir de
        # sinais já medidos neste ciclo; ausência bloqueia, nunca zero.
        update_opportunities(state, datetime.now(timezone.utc))
        # Fase 36: cadeia actor->alvo em sombra, sem alertas nem indice.
        update_escalation(state, datetime.now(timezone.utc))
        # Fase 39: cotacao de fontes em sombra; nao altera indice,
        # previsoes, escalada nem alertas, e nao exclui fonte nenhuma.
        update_source_rating(state, datetime.now(timezone.utc))
        # Fase 40: backfill walk-forward sombra, coortes separadas.
        update_historical_backfill(state, datetime.now(timezone.utc))
        # Fase 45: mapa/perfis/chokepoints sombra, so dados ja recolhidos;
        # sem alertas nem efeito em indice/previsoes/escalada.
        update_event_map(state, datetime.now(timezone.utc))
        state["analytical_notices"] = update_notices(state["history"], state.get("analytical_notices"))
        state["simulated_alerts"] = update_simulated_alerts(state, state.get("simulated_alerts"), datetime.now(timezone.utc).isoformat())
        state["updated"] = datetime.now(timezone.utc).isoformat()
        entry["cycle"] = state["updated"]  # Exact private join to the evidence archive.
        # Validação de precisão/atualidade, não-fatal: fica em
        # state["validation"] e os erros graves juntam-se a errors.
        try:
            validation = validate_state(state)
            state["validation"] = validation
            for issue in validation["issues"]:
                if issue["level"] == "erro":
                    errors.append(f"Validação [{issue['domain']}]: {issue['message']}")
            state["errors"] = [friendly_error(e) for e in errors]
        except Exception as e:
            errors.append(f"Validação: {e}")
            state["errors"] = [friendly_error(e) for e in errors]
        # Snapshot while holding the state lock; disk work must not block readers.
        snapshot = copy.deepcopy(state)
    persistence_failed = False
    try:
        snapshot["forecast_calibration"] = record_snapshot(CACHE_FILE, snapshot)
        with lock:
            state["forecast_calibration"] = snapshot["forecast_calibration"]
    except Exception:
        persistence_failed = True
        logger.exception("Falha ao persistir histórico SQLite")
    try:
        save_cache(CACHE_FILE, snapshot)
    except Exception:
        persistence_failed = True
        logger.exception("Falha ao persistir cache")
    try:
        if not archive_cycle(CACHE_FILE, snapshot["updated"], news, news_source, news_fetched,
                             quotes, NEWS_MAX_AGE):
            persistence_failed = True
    except Exception:
        persistence_failed = True
        logger.warning("Arquivo de evidências indisponível")
    return "partial" if errors or persistence_failed else "ok"


def loop():
    try:
        with open(CACHE_FILE) as f:
            cached_state = json.load(f)
        prune_retired_context(cached_state)
        with lock:
            state.update(cached_state)
    except FileNotFoundError:
        pass
    except Exception:
        logger.exception("Falha ao carregar cache")
    finally:
        cache_ready.set()
    try:
        # Recover recent issuances and terminal results even after a crash
        # between the database commit and the compatibility-cache write.
        cached = {f["id"]: f for f in state.get("forecasts") or []}
        for saved in read_forecast_archive(CACHE_FILE, 400):
            current = cached.get(saved["id"])
            if (not current or saved.get("outcome") is not None or saved.get("indeterminate")
                    or not (current.get("outcome") is not None or current.get("indeterminate"))):
                cached[saved["id"]] = saved
        state["forecasts"] = sorted(cached.values(), key=lambda f: f.get("created") or "")[-400:]
    except Exception:
        logger.exception("Falha ao recuperar previsões")
    try:
        with observe("collector", "archive_startup"):
            prepare_archive_search(CACHE_FILE)
    except Exception:
        logger.exception("Falha ao preparar índice pesquisável")
    try:
        backfill()
    except Exception:
        logger.exception("Falha no backfill")
    archive_schedule = {}
    while True:
        started = time.monotonic()
        try:
            backfill()  # gate interno: só refresca com janela >30 dias
        except Exception:
            logger.exception("Falha no backfill")
        try:
            # Fase 40: ultimo ano, max 8 pedidos/ciclo, espacados,
            # checkpoint/resume e paragem em 429. Fetch fora do lock.
            with lock:
                checkpoint = copy.deepcopy(state.get("historical_import") or {})
            if import_due(checkpoint, datetime.now(timezone.utc)):
                checkpoint = HistoricalImporter(checkpoint).step()
                with lock:
                    state["historical_import"] = checkpoint
        except Exception:
            logger.exception("Falha no import historico")
        try:
            with observe("collector", "main") as operation:
                operation.result = collect()
        except Exception:
            logger.exception("Falha na recolha principal")
        try:
            batch = collect_archive_feeds(CACHE_FILE, archive_schedule, fetch, time.time)
            if batch is not None:
                with lock:
                    state["synthesis_rss"] = batch
                    invalidate_intelligence(state, state.get("news") or [])
        except Exception:
            logger.exception("Falha na recolha RSS suplementar")
        try:
            queue = refresh_queue(CACHE_FILE)
        except Exception as exc:
            logger.warning("review_queue failed error=%s", type(exc).__name__)
        else:
            try:
                impacts = refresh_impacts(CACHE_FILE, queue)
                summary = summarize(queue, impacts)
                with lock:
                    state["impact_summary"] = summary
                    risk_history = list(state.get("history") or [])
            except Exception as exc:
                logger.warning("impact_queue failed error=%s", type(exc).__name__)
            else:
                _refresh_reviews(queue, impacts, risk_history)
        schedule_maturity(CACHE_FILE)
        time.sleep(max(5, COLLECT_SECONDS - (time.monotonic() - started)))


def _refresh_reviews(queue, impacts, risk_history):
    try:
        reliability = refresh_reliability(CACHE_FILE, impacts, risk_history)
    except Exception as exc:
        logger.warning("reliability failed error=%s", type(exc).__name__)
        return
    try:
        refresh_assistant(CACHE_FILE, queue, reliability)
    except Exception as exc:
        logger.warning("review_assistant failed error=%s", type(exc).__name__)
