"""Coletores extra: Polymarket, aeronaves militares, IPMA, EMSC e IODA."""
import datetime
import json
import time
import urllib.request

from .fetch import fetch, fetch_json
from .market_assets import MARKET_ASSETS
from .military import summarize_military
from .operations import observe
from .seismic import parse_catalog
from .source_cache import cache_fresh, record_cache
from .state import state


def parse_omie(txt):
    """Ficheiro marginalpdbc do OMIE -> (preços PT, preços ES) EUR/MWh."""
    pt, es = [], []
    for line in txt.splitlines():
        p = line.strip().rstrip(";").split(";")
        if len(p) >= 6 and p[0].isdigit():
            try:
                es.append(float(p[4]))
                pt.append(float(p[5]))
            except ValueError:
                continue
    return pt, es


def parse_ipma(warns):
    """Avisos IPMA ativos, um por área/tipo/nível/período.

    A área faz parte da chave de deduplicação: sem ela, o mesmo aviso em
    distritos diferentes colapsava num só e o filtro por zona na UI
    (índice de risco local) falhava. Teto alto pelo mesmo motivo.
    """
    seen, pt = set(), []
    for w in warns:
        key = (w.get("idAreaAviso"), w.get("awarenessTypeName"),
               w.get("awarenessLevelID"), w.get("text"),
               w.get("startTime"), w.get("endTime"))
        if w.get("awarenessLevelID") in ("yellow", "orange", "red") and key not in seen:
            seen.add(key)
            pt.append({"type": w.get("awarenessTypeName"), "level": w.get("awarenessLevelID"),
                       "text": w.get("text") or "", "area": w.get("idAreaAviso"),
                       "end": w.get("endTime")})
    return sorted(pt, key=lambda x: {"red": 0, "orange": 1, "yellow": 2}[x["level"]])[:150]


def collect_extra(errors):
    """Polymarket, voos militares, IPMA. Devolve dict para o estado."""
    out = {}
    try:
        evs = fetch_json("https://gamma-api.polymarket.com/events?tag_slug=geopolitics"
                         "&active=true&closed=false&limit=12&order=volume24hr&ascending=false", timeout=20)
        pm = []
        for e in evs:
            m = (e.get("markets") or [{}])[0]
            try:
                prices = json.loads(m.get("outcomePrices") or "[]")
                prob = float(prices[0]) if prices else None
            except Exception:
                prob = None
            if prob is not None and 0.01 < prob < 0.99:
                pm.append({"title": e.get("title"), "prob": round(prob, 3),
                           "vol24": round(float(e.get("volume24hr") or 0)),
                           "end": (e.get("endDate") or "")[:10],
                           "url": "https://polymarket.com/event/" + (e.get("slug") or "")})
        out["polymarket"] = pm[:10]
    except Exception as e:
        errors.append(f"Polymarket: {e}")
    try:
        iss = fetch_json("https://api.wheretheiss.at/v1/satellites/25544", timeout=20)
        out["iss"] = {"lat": round(iss["latitude"], 2), "lon": round(iss["longitude"], 2),
                      "alt": round(iss["altitude"]), "vel": round(iss["velocity"]),
                      "visibility": iss.get("visibility")}
    except Exception as e:
        errors.append(f"ISS: {e}")
    try:
        al = fetch_json("https://services.swpc.noaa.gov/products/alerts.json", timeout=20)
        out["space_alerts"] = [{"issued": a.get("issue_datetime"),
                                "code": (a.get("message") or "").split("Space Weather Message Code:")[-1].split()[0] if "Space Weather Message Code:" in (a.get("message") or "") else a.get("product_id")}
                               for a in (al or [])[:5]]
    except Exception as e:
        errors.append(f"Alertas NOAA: {e}")
    try:
        fx = fetch_json("https://api.frankfurter.app/latest?from=EUR&to=USD,GBP", timeout=20)
        out["fx"] = {"date": fx.get("date"), **(fx.get("rates") or {})}
    except Exception as e:
        errors.append(f"Câmbio: {e}")
    # CelesTrak: elementos orbitais mudam devagar e pedir de 30 em 30 min
    # acabou em 403 (limite da fonte). Recolher só de 6 em 6 horas e,
    # se falhar havendo cache, usar a cache sem assinalar erro.
    if time.time() - (state.get("satellites_fetched") or 0) > 6 * 3600:
        try:
            sats = []
            for group in ("stations", "visual"):
                rows = fetch_json(f"https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=json",
                                  timeout=30, ua="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36")
                for r in rows[:40]:
                    sats.append({"name": r.get("OBJECT_NAME"), "epoch": r.get("EPOCH"),
                                 "mm": r.get("MEAN_MOTION"), "ecc": r.get("ECCENTRICITY"),
                                 "inc": r.get("INCLINATION"), "raan": r.get("RA_OF_ASC_NODE"),
                                 "argp": r.get("ARG_OF_PERICENTER"), "ma": r.get("MEAN_ANOMALY")})
            if sats:
                out["satellites"] = sats[:60]
                out["satellites_fetched"] = time.time()
        except Exception as e:
            if not state.get("satellites"):
                errors.append(f"Satélites CelesTrak: {e}")
            else:
                # tenta outra vez só daqui a 1 hora, sem encher o rodapé de erros
                out["satellites_fetched"] = time.time() - 5 * 3600
    try:
        d = fetch_json("https://api.adsb.lol/v2/mil", timeout=20)
        # Fonte única (military.py): contagens sobre a lista completa,
        # exibição truncada a 300 com quentes primeiro — igual ao loop
        # de 5 em 5 min, para não haver dois regimes de truncagem.
        if not isinstance(d, dict) or not isinstance(d.get("ac"), list):
            raise ValueError("invalid aircraft catalogue")
        out.update(summarize_military(d["ac"]))
    except Exception as e:
        errors.append(f"ADS-B militar: {e}")
    try:
        warns = fetch_json("https://api.ipma.pt/open-data/forecast/warnings/warnings_www.json", timeout=20)
        out["ipma"] = parse_ipma(warns)
    except Exception as e:
        errors.append(f"IPMA: {e}")
    try:
        with observe("dataset", "emsc") as observation:
            d = fetch_json("https://www.seismicportal.eu/fdsnws/event/1/query?format=json&limit=20&minmag=4.5&orderby=time", timeout=20)
            out["emsc"] = parse_catalog(d, "EMSC", 20)
            observation.count = len(out["emsc"])
            observation.result = "empty" if not out["emsc"] else "ok"
    except Exception as e:
        errors.append(f"EMSC: {e}")
    if cache_fresh("ioda", state.get("ioda_fetched_at"), time.time()) and state.get("ioda") is not None:
        out["ioda"] = list(state.get("ioda") or [])
        out["ioda_fetched_at"] = state.get("ioda_fetched_at")
        record_cache(state, "ioda", True, out["ioda_fetched_at"], time.time())
    else:
        try:
            now = int(time.time())
            d = fetch_json(f"https://api.ioda.inetintel.cc.gatech.edu/v2/outages/summary?entityType=country&from={now-86400}&until={now}&limit=10", timeout=60)
            rows = d.get("data") or []
            out["ioda"] = sorted(
                [{"country": r.get("entity", {}).get("name") or r.get("entity", {}).get("code"),
                  "score": (r.get("scores") or {}).get("overall") or r.get("score")} for r in rows if (r.get("scores") or {}).get("overall") or r.get("score")],
                key=lambda x: -(x["score"] or 0))[:10]
            out["ioda_fetched_at"] = time.time()
            record_cache(state, "ioda", False, out["ioda_fetched_at"], time.time())
        except Exception as e:
            errors.append(f"IODA: {e}")
            record_cache(state, "ioda", False, state.get("ioda_fetched_at"), time.time())
    try:
        kp = fetch_json("https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json", timeout=20)
        last = kp[-1] if kp else {}
        out["space_weather"] = {"kp": last.get("Kp"), "time": last.get("time_tag")}
    except Exception as e:
        errors.append(f"NOAA Kp: {e}")
    try:
        aq = fetch_json("https://air-quality-api.open-meteo.com/v1/air-quality?latitude=38.72&longitude=-9.14&current=pm2_5,pm10,european_aqi,ozone,nitrogen_dioxide,uv_index", timeout=20)
        out["air_quality"] = aq.get("current") or {}
    except Exception as e:
        errors.append(f"Qualidade do ar: {e}")
    try:
        mar = fetch_json("https://marine-api.open-meteo.com/v1/marine?latitude=38.6&longitude=-9.4&current=wave_height,wave_period,sea_surface_temperature&hourly=wave_height&forecast_days=2", timeout=20)
        out["marine"] = mar.get("current") or {}
        hh = (mar.get("hourly") or {}).get("wave_height") or []
        out["marine"]["wave_max_48h"] = max([v for v in hh if v is not None], default=None)
    except Exception as e:
        errors.append(f"Mar: {e}")
    try:
        # NASA/JPL CNEOS: aproximações próximas, sem chave.
        today = datetime.date.today()
        d = fetch_json("https://ssd-api.jpl.nasa.gov/cad.api?dist-max=0.05"
                       f"&date-min={today}&date-max={today + datetime.timedelta(days=30)}&sort=dist",
                       timeout=20)
        fields = d.get("fields") or []
        rows = [dict(zip(fields, r)) for r in d.get("data") or []]
        out["asteroids"] = [{
            "des": r.get("des"), "date": r.get("cd"),
            "lunar": round(float(r["dist"]) / 0.00257, 1),
            "v": round(float(r["v_rel"]), 1), "h": float(r["h"]),
        } for r in rows[:5]]
    except Exception as e:
        errors.append(f"Asteroides JPL: {e}")
    try:
        # OMIE: preço do mercado diário (EUR/MWh), Espanha e Portugal,
        # em períodos de 15 minutos, sem registo. O servidor é lento:
        # timeout curto dava "read operation timed out" recorrente
        # (19-12-2026). Tenta hoje com timeout longo e outra vez, depois
        # o ficheiro de ontem; havendo cache, falha silenciosa.
        now = datetime.datetime.now()
        elec, last_err = None, None
        for day in (now, now, now - datetime.timedelta(days=1)):
            try:
                txt = fetch("https://www.omie.es/en/file-download?parents%5B0%5D=marginalpdbc"
                            f"&filename=marginalpdbc_{day:%Y%m%d}.1", timeout=45)
                pt, es = parse_omie(txt)
                if pt:
                    idx = min(len(pt) - 1, (now.hour * 60 + now.minute) // 15) \
                        if day.date() == now.date() else len(pt) - 1
                    elec = {
                        "pt_now": pt[idx], "es_now": es[idx],
                        "pt_min": min(pt), "pt_max": max(pt),
                        "pt_avg": round(sum(pt) / len(pt), 1),
                        "date": f"{day:%Y-%m-%d}",
                    }
                    break
            except Exception as e:
                last_err = e
        if elec:
            out["electricity"] = elec
        elif not state.get("electricity"):
            errors.append(f"Eletricidade OMIE: {last_err or 'sem dados'}")
    except Exception as e:
        errors.append(f"Eletricidade OMIE: {e}")
    try:
        # FAO: índice de preços dos alimentos (2014-2016=100), CSV público.
        txt = fetch("https://www.fao.org/media/docs/worldfoodsituationlibraries/"
                    "wfs-library/food_price_indices_data.csv?download=true", timeout=20)
        rows = []
        for line in txt.splitlines():
            p = [c.strip() for c in line.split(",")]
            if len(p) >= 7 and len(p[0]) == 7 and p[0][4] == "-" and p[1]:
                try:
                    rows.append((p[0], float(p[1]), float(p[4])))
                except ValueError:
                    pass
        if rows:
            date, idx, cereals = rows[-1]
            prev = rows[-2][1] if len(rows) > 1 else idx
            out["food"] = {"date": date, "index": idx, "cereals": cereals,
                           "change_pct": round((idx / prev - 1) * 100, 1) if prev else None}
    except Exception as e:
        errors.append(f"Alimentos FAO: {e}")
    try:
        d = fetch_json("https://api.adsb.lol/v2/point/38.77/-9.13/30", timeout=20)
        ac = [a for a in d.get("ac", []) if a.get("flight")]
        out["flights_lisbon"] = {"count": len(ac),
                                 "airborne": sum(1 for a in ac if a.get("alt_baro") not in ("ground", None)),
                                 "sample": [{"flight": (a.get("flight") or "").strip(), "type": a.get("t"),
                                             "alt": a.get("alt_baro")} for a in ac[:8]]}
    except Exception as e:
        errors.append(f"Voos Lisboa: {e}")
    
    # Ofertas de eletricidade doméstica (API Poupa Energia/ADENE, sem chave).
    # Perfil de referência: tarifa simples, 4,6 kVA, 2.500 kWh/ano, sem impostos.
    old_off = state.get("electricity_offers") or {}
    if time.time() - old_off.get("fetched", 0) > 6 * 3600:
        try:
            d = fetch_json("https://api.poupaenergia.pt/api/v1/public/price-list/"
                           "?limit=400&offer_type=2&is_active=true", timeout=60)
            rows, seen = [], set()
            for r in d.get("results", []):
                ent = r.get("entity") or {}
                if "d" not in [x.get("slug") for x in ent.get("market_segments", [])]:
                    continue
                for e in r.get("electricity_set", []):
                    if e.get("ciclo_horario") != "s" or not e.get("cheias"):
                        continue
                    if float(e.get("potencia_contratada") or 0) != 4.6:
                        continue
                    kwh = float(e["cheias"]) * (1 - float(e.get("cheias_desconto") or 0) / 100)
                    pot = float(e["potencia_contratada_preco"]) * \
                        (1 - float(e.get("potencia_contratada_desconto") or 0) / 100)
                    key = (ent.get("designation"), r.get("designation"), round(kwh, 4))
                    if key in seen:
                        continue
                    seen.add(key)
                    rows.append({"entity": ent.get("designation"), "offer": r.get("designation"),
                                 "kwh": round(kwh, 4), "pot_day": round(pot, 4),
                                 "annual": round(2500 * kwh + 365 * pot, 2),
                                 "extra_services": len(r.get("additional_services") or [])})
            rows.sort(key=lambda x: x["annual"])
            if rows:
                out["electricity_offers"] = {"fetched": time.time(), "profile": "simples 4,6 kVA, 2.500 kWh/ano",
                                             "count": len(rows), "top": rows[:8],
                                             "median_annual": rows[len(rows) // 2]["annual"]}
        except Exception as e:
            errors.append(f"Poupa Energia: {e}")

    # Histórico diário 1 ano para o gráfico passado + projeção 120 dias (Mercados).
    # Só de 6 em 6 horas: é dado diário, não precisa de mais.
    old_hist = state.get("market_history") or {}
    old_series = old_hist.get("series") or {}
    # Fase 44: os 10 activos do registo canonico; falta de qualquer um
    # (ex.: Ouro/EUR-USD/Bitcoin, fora do grafico ate aqui) refresca ja,
    # sem esperar 6 h, e falha parcial preserva a serie antiga.
    if (time.time() - old_hist.get("fetched", 0) > 6 * 3600
            or any(asset.name not in old_series for asset in MARKET_ASSETS)):
        series = dict(old_series)
        for asset in MARKET_ASSETS:
            symbol, name = asset.symbol, asset.name
            try:
                d = fetch_json("https://query1.finance.yahoo.com/v8/finance/chart/"
                               + urllib.request.quote(symbol) + "?range=1y&interval=1d", timeout=20)
                res = d["chart"]["result"][0]
                ts = res.get("timestamp") or []
                closes = (res.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
                pts = [[int(t), round(float(c), 4)] for t, c in zip(ts, closes) if c]
                if len(pts) > 30:
                    series[name] = pts[-366:]
            except Exception as e:
                errors.append(f"Histórico {name}: {e}")
        if series:
            out["market_history"] = {
                "fetched": time.time(), "series": series,
                "coverage": {asset.name: len(series.get(asset.name) or [])
                             for asset in MARKET_ASSETS},
                "assets_n": len(MARKET_ASSETS),
                "assets_present_n": sum(asset.name in series
                                        for asset in MARKET_ASSETS)}
    return out
