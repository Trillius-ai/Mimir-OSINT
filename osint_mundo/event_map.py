"""Fase 45: mapa de eventos verificáveis + perfis país/chokepoints.

Shadow/read-only: sem alertas, sem efeito em índice/previsões/escalada.
Ausência é None/desconhecido, nunca zero. Coordenadas nunca inventadas:
evento sem lat/lon fica em `unlocated`, fora dos pontos do mapa.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from datetime import datetime, timedelta, timezone

CHOKEPOINTS = [
    # name, lat, lon, radius_km, portugal_exposure channels (qualitative, declared)
    ("Estreito de Gibraltar", 35.97, -5.49, 300, ["energia", "comércio", "segurança"]),
    ("Canal do Suez", 30.42, 32.34, 300, ["energia", "comércio"]),
    ("Bab el-Mandeb / Mar Vermelho", 12.58, 43.33, 400, ["energia", "comércio"]),
    ("Estreito de Ormuz", 26.57, 56.25, 300, ["energia"]),
    ("Estreito de Malaca", 2.5, 101.5, 400, ["comércio", "energia"]),
    ("Canal do Panamá", 9.08, -79.68, 300, ["comércio"]),
    ("Estreitos Dinamarqueses / Báltico", 55.6, 12.9, 300, ["energia", "segurança"]),
    ("Bósforo / Dardanelos", 41.2, 29.05, 250, ["energia", "comércio"]),
    ("Estreito de Taiwan", 24.5, 119.5, 400, ["comércio", "tecnologia"]),
    ("Canal de Moçambique", -18.0, 41.0, 600, ["energia", "comércio"]),
    ("Cabo da Boa Esperança", -34.8, 19.0, 500, ["energia", "comércio"]),
    ("Atlântico / Açores-Madeira", 37.5, -25.0, 700, ["segurança", "comércio", "energia"]),
]

EVENT_TYPES = {
    "strike", "threat", "naval", "air", "tanker", "recon", "exercise",
    "blockade", "diplomatic", "logistics", "medical", "sar",
    "earthquake", "disaster", "fire", "flood", "storm", "cyber",
    "protest", "explosion", "other",
}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", text.lower()).strip()


def _tokens(text: str) -> set[str]:
    return {t for t in _norm(text).split() if len(t) > 2}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _parse_ts(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _domain(url: str | None, fallback: str | None) -> str | None:
    if fallback:
        return fallback
    if url and "://" in url:
        return url.split("://", 1)[1].split("/", 1)[0].removeprefix("www.")
    return None


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _confidence(event: dict, now: datetime) -> dict:
    """Componentes transparentes; confiança não é probabilidade de verdade."""
    domains = {s["domain"] for s in event["sources"] if s.get("domain")}
    clusters = {s.get("cluster") or s.get("domain") for s in event["sources"]}
    clusters.discard(None)
    primary = any(s.get("primary") for s in event["sources"])
    precision = event.get("location_precision")
    reported = _parse_ts(event.get("reported_at"))
    age_h = None if reported is None else max(0.0, (now - reported).total_seconds() / 3600)
    parts = {
        "independent_clusters": len(clusters),
        "domains": len(domains),
        "primary_source": primary,
        "location_precision": precision,  # exact|locality|country|unknown
        "age_hours": None if age_h is None else round(age_h, 1),
    }
    score = 0
    score += min(40, 15 * len(clusters))
    score += 25 if primary else 0
    score += {"exact": 20, "locality": 12, "country": 5}.get(precision, 0)
    score += 15 if age_h is not None and age_h <= 24 else 7 if age_h is not None and age_h <= 72 else 0
    if event.get("disputed"):
        status = "disputed"
    elif primary and len(clusters) >= 2:
        status = "primary_corroborated"
    elif len(clusters) >= 2:
        status = "corroborated"
    elif primary:
        status = "primary_only"
    else:
        status = "unverified"
    return {"score": min(100, score), "status": status, "components": parts,
            "is_probability": False}


def build_event_map(raw_events, *, now=None) -> dict:
    """Canonicaliza/dedupe eventos de fontes já recolhidas (sem pedidos novos).

    raw item keys: title, type, actor, target, country, location_name, lat, lon,
    location_precision, occurred_at, reported_at, url, domain, cluster,
    primary, disputed, source_name.
    """
    now = _parse_ts(now) or datetime.now(timezone.utc)
    raw_events = list(raw_events or [])
    events: list[dict] = []
    deduped = 0
    for raw in raw_events:
        title = str(raw.get("title") or "").strip()
        if not title:
            continue
        etype = raw.get("type") if raw.get("type") in EVENT_TYPES else "other"
        lat, lon = raw.get("lat"), raw.get("lon")
        located = (isinstance(lat, (int, float)) and not isinstance(lat, bool)
                   and isinstance(lon, (int, float)) and not isinstance(lon, bool)
                   and -90 <= lat <= 90 and -180 <= lon <= 180)
        source = {
            "name": raw.get("source_name"), "url": raw.get("url"),
            "domain": _domain(raw.get("url"), raw.get("domain")),
            "cluster": raw.get("cluster"), "primary": bool(raw.get("primary")),
            "reported_at": raw.get("reported_at"),
        }
        candidate = {
            "title": title, "type": etype,
            "actor": raw.get("actor"), "target": raw.get("target"),
            "country": raw.get("country"), "location_name": raw.get("location_name"),
            "lat": float(lat) if located else None,
            "lon": float(lon) if located else None,
            "location_precision": raw.get("location_precision") if located else "unknown",
            "occurred_at": raw.get("occurred_at"), "reported_at": raw.get("reported_at"),
            "disputed": bool(raw.get("disputed")),
            "sources": [source], "reports": 1,
            "_tokens": _tokens(title),
        }
        merged = False
        for ev in events:
            if ev["type"] != etype:
                continue
            same_pair = (ev["actor"], ev["target"]) == (candidate["actor"], candidate["target"]) \
                and candidate["actor"] is not None
            near = located and ev["lat"] is not None and \
                _haversine_km(lat, lon, ev["lat"], ev["lon"]) <= 50
            t1, t2 = _parse_ts(ev["reported_at"]), _parse_ts(candidate["reported_at"])
            within = t1 is None or t2 is None or abs((t1 - t2).total_seconds()) <= 72 * 3600
            if within and _jaccard(ev["_tokens"], candidate["_tokens"]) >= 0.85 \
                    and (same_pair or near or ev["country"] == candidate["country"]):
                ev["sources"].append(source)
                ev["reports"] += 1
                ev["disputed"] = ev["disputed"] or candidate["disputed"]
                if ev["lat"] is None and located:
                    ev["lat"], ev["lon"] = candidate["lat"], candidate["lon"]
                    ev["location_precision"] = candidate["location_precision"]
                    ev["location_name"] = ev["location_name"] or candidate["location_name"]
                deduped += 1
                merged = True
                break
        if not merged:
            events.append(candidate)

    points, unlocated = [], []
    for ev in events:
        ev.pop("_tokens", None)
        ev["id"] = "ev-" + hashlib.sha256(
            f"{ev['type']}|{_norm(ev['title'])}|{ev['reported_at']}".encode()
        ).hexdigest()[:12]
        ev["confidence"] = _confidence(ev, now)
        ev["provenance"] = {
            "source_urls": [s["url"] for s in ev["sources"] if s.get("url")],
            "domains": sorted({s["domain"] for s in ev["sources"] if s.get("domain")}),
            "independent_clusters": ev["confidence"]["components"]["independent_clusters"],
        }
        (points if ev["lat"] is not None else unlocated).append(ev)

    return {
        "shadow": True, "alerts": False, "validated": False,
        "denominators": {
            "scanned": len(raw_events), "events": len(events),
            "mapped": len(points), "unlocated": len(unlocated),
            "deduped_reports": deduped,
            "corroborated": sum(1 for e in events
                                 if e["confidence"]["status"] in
                                 ("corroborated", "primary_corroborated")),
        },
        "points": points, "unlocated": unlocated,
        "note": "Marcador é relato geolocalizado, não prova de ocorrência; "
                "sem coordenadas o evento não entra no mapa.",
    }


def build_country_profiles(event_map: dict, country_signals=None) -> dict:
    """Perfis por país a partir de eventos + sinais existentes.

    country_signals: {country: {channel: value|None}} canais ex.
    tensao/comercio_pt/energia_pt/migracao/seguranca. Canal ausente = None,
    fora do denominador; score só com cobertura >= 2 canais observados.
    """
    country_signals = country_signals or {}
    countries: dict[str, dict] = {}
    for ev in event_map["points"] + event_map["unlocated"]:
        for role in ("country", "actor", "target"):
            name = ev.get(role)
            if not name:
                continue
            prof = countries.setdefault(name, {
                "country": name, "events_as_location": 0, "events_as_actor": 0,
                "events_as_target": 0, "types": {}, "corroborated": 0, "events": 0,
                "_event_ids": set()})
            prof[f"events_as_{'location' if role == 'country' else role}"] += 1
            if ev["id"] in prof["_event_ids"]:
                continue
            prof["_event_ids"].add(ev["id"])
            prof["events"] += 1
            prof["types"][ev["type"]] = prof["types"].get(ev["type"], 0) + 1
            if ev["confidence"]["status"] in ("corroborated", "primary_corroborated"):
                prof["corroborated"] += 1
    for name in country_signals:
        countries.setdefault(name, {"country": name, "events_as_location": 0,
                                    "events_as_actor": 0, "events_as_target": 0,
                                    "types": {}, "corroborated": 0, "events": 0,
                                    "_event_ids": set()})
    profiles = []
    for name, prof in sorted(countries.items(),
                             key=lambda item: (-item[1]["events"], item[0])):
        prof.pop("_event_ids", None)
        signals = country_signals.get(name) or {}
        observed = {k: v for k, v in signals.items() if v is not None}
        prof["portugal_exposure"] = {
            "channels_observed": sorted(observed),
            "channels_total_declared": len(signals),
            "values": {k: signals.get(k) for k in signals},
            "coverage": (len(observed) / len(signals)) if signals else None,
            "status": "insufficient" if len(observed) < 2 else "observed",
        }
        profiles.append(prof)
    return {"profiles": profiles,
            "denominators": {"countries": len(profiles),
                             "with_exposure": sum(1 for p in profiles
                                                  if p["portugal_exposure"]["status"] == "observed")}}


def build_chokepoints(event_map: dict, traffic=None) -> dict:
    """Chokepoints: eventos próximos + tráfego AIS/ADS-B se fornecido.

    traffic: {name: {"ais_ships": int|None, "adsb_aircraft": int|None,
    "baseline_ships": float|None}}. Sem tráfego = None, nunca zero.
    """
    traffic = traffic or {}
    points = event_map["points"]
    out = []
    for name, lat, lon, radius, channels in CHOKEPOINTS:
        nearby = [e for e in points
                  if _haversine_km(lat, lon, e["lat"], e["lon"]) <= radius]
        t = traffic.get(name) or {}
        ships, base = t.get("ais_ships"), t.get("baseline_ships")
        deviation = None
        if ships is not None and base:
            deviation = round((ships - base) / base * 100, 1)
        out.append({
            "name": name, "lat": lat, "lon": lon, "radius_km": radius,
            "portugal_exposure_channels": channels,
            "nearby_events": len(nearby),
            "nearby_corroborated": sum(1 for e in nearby if e["confidence"]["status"]
                                       in ("corroborated", "primary_corroborated")),
            "nearby_types": sorted({e["type"] for e in nearby}),
            "ais_ships": ships, "adsb_aircraft": t.get("adsb_aircraft"),
            "traffic_deviation_pct": deviation,
            "status": "observed" if (nearby or ships is not None) else "unknown",
        })
    return {"chokepoints": out,
            "denominators": {"chokepoints": len(out),
                             "with_traffic": sum(1 for c in out if c["ais_ships"] is not None),
                             "with_nearby_events": sum(1 for c in out if c["nearby_events"])}}


def build_fase45(raw_events, *, country_signals=None, traffic=None, now=None) -> dict:
    em = build_event_map(raw_events, now=now)
    return {
        "event_map": em,
        "country_profiles": build_country_profiles(em, country_signals),
        "chokepoints": build_chokepoints(em, traffic),
        "shadow": True, "alerts": False, "affects_index": False,
        "affects_forecasts": False, "validated": False,
    }


def _iso(value):
    dt = _parse_ts(value)
    if dt is not None:
        return dt.isoformat()
    text = str(value or "")
    if len(text) == 14 and text.isdigit():  # GDELT YYYYMMDDHHMMSS (UTC)
        try:
            return datetime.strptime(text, "%Y%m%d%H%M%S").replace(
                tzinfo=timezone.utc).isoformat()
        except ValueError:
            return None
    return None


def _recent(value, now, days):
    dt = _parse_ts(_iso(value))
    return dt is not None and now - timedelta(days=days) <= dt <= now + timedelta(minutes=10)


def _registry_meta(domain):
    try:
        from .source_rating import REGISTRY
    except Exception:
        return {}
    return REGISTRY.get(domain or "", {})


def _raw_from_state(state, now):
    """Adapta só dados já recolhidos; nenhum pedido/fonte nova.

    Manchetes de escalada não trazem coordenadas: ficam unlocated em vez
    de receberem centróide do país-alvo. War Map/sensores usam apenas as
    coordenadas declaradas pela fonte.
    """
    raw, inputs = [], {}

    escalation = [e for e in state.get("escalation_events") or []
                  if isinstance(e, dict) and _recent(e.get("ts"), now, 30)]
    inputs["escalation_events"] = len(escalation)
    for event in escalation[-250:]:
        sources = [s for s in event.get("sources") or [] if isinstance(s, dict)]
        if not sources:
            sources = [{"url": None, "domain": None}]
        for source in sources[:9]:
            domain = _domain(source.get("url"), source.get("domain"))
            meta = _registry_meta(domain)
            raw.append({
                "title": event.get("title"), "type": event.get("kind"),
                "actor": event.get("actor"), "target": event.get("target"),
                "country": event.get("target"), "location_name": None,
                "lat": None, "lon": None, "location_precision": "unknown",
                "occurred_at": None, "reported_at": _iso(event.get("ts")),
                "url": source.get("url"), "domain": domain,
                "cluster": meta.get("cluster") or domain,
                "primary": meta.get("primacy") == "primary_official",
                "source_name": meta.get("name") or domain,
            })

    war = [e for e in state.get("war_events") or []
           if isinstance(e, dict) and _recent(e.get("ts"), now, 7)]
    inputs["war_events"] = len(war)
    war.sort(key=lambda e: (e.get("mentions") or 0, e.get("ts") or ""),
             reverse=True)
    root_types = {"15": "exercise", "18": "strike", "19": "strike",
                  "20": "explosion"}
    for event in war[:400]:
        actor, target = event.get("a1") or None, event.get("a2") or None
        place = event.get("place") or event.get("country") or "local não nomeado"
        raw.append({
            "title": f"{actor or 'Actor armado'} → {target or 'alvo não codificado'} · {place}",
            "type": root_types.get(str(event.get("root")), "other"),
            "actor": actor, "target": target,
            "country": event.get("country"), "location_name": place,
            "lat": event.get("lat"), "lon": event.get("lon"),
            "location_precision": "locality",
            "occurred_at": None, "reported_at": _iso(event.get("ts")),
            "url": None, "domain": "gdeltproject.org",
            "cluster": "gdelt-events", "primary": False,
            "source_name": "GDELT Events (codificação automática)",
        })

    quakes = [q for q in state.get("quakes") or [] if isinstance(q, dict)]
    emsc = [q for q in state.get("emsc") or [] if isinstance(q, dict)]
    inputs["quakes_usgs"] = len(quakes)
    inputs["quakes_emsc"] = len(emsc)
    for quake, source_name, cluster, domain in (
            [(q, "USGS", "usgs", "earthquake.usgs.gov") for q in quakes]
            + [(q, "EMSC", "emsc", "seismicportal.eu") for q in emsc]):
        place = quake.get("place") or "local não nomeado"
        raw.append({
            "title": f"Sismo M{quake.get('mag')} · {place}",
            "type": "earthquake", "actor": None, "target": None,
            "country": place.rsplit(",", 1)[-1].strip() if "," in place else None,
            "location_name": place, "lat": quake.get("lat"),
            "lon": quake.get("lon"), "location_precision": "exact",
            "occurred_at": _iso(quake.get("time")),
            "reported_at": _iso(quake.get("time")),
            "url": quake.get("url"), "domain": domain, "cluster": cluster,
            "primary": True, "source_name": source_name,
        })

    alerts = [a for a in state.get("alerts") or [] if isinstance(a, dict)]
    inputs["gdacs_alerts"] = len(alerts)
    for alert in alerts[:100]:
        title = str(alert.get("title") or "")
        folded = _norm(title)
        etype = ("flood" if "flood" in folded else
                 "storm" if any(k in folded for k in ("cyclone", "storm", "hurricane")) else
                 "fire" if "fire" in folded else
                 "earthquake" if "earthquake" in folded else "disaster")
        raw.append({
            "title": title, "type": etype, "actor": None, "target": None,
            "country": None, "location_name": None,
            "lat": alert.get("lat"), "lon": alert.get("lon"),
            "location_precision": "locality", "occurred_at": None,
            "reported_at": now.isoformat(), "url": alert.get("url"),
            "domain": "gdacs.org", "cluster": "gdacs", "primary": True,
            "source_name": "GDACS",
        })

    events = [e for e in state.get("events") or [] if isinstance(e, dict)]
    inputs["eonet_events"] = len(events)
    for event in events[:100]:
        text = _norm(f"{event.get('cat') or ''} {event.get('title') or ''}")
        etype = ("fire" if "fire" in text else
                 "flood" if "flood" in text else
                 "storm" if "storm" in text else "disaster")
        raw.append({
            "title": event.get("title"), "type": etype,
            "actor": None, "target": None, "country": None,
            "location_name": None, "lat": event.get("lat"),
            "lon": event.get("lon"), "location_precision": "locality",
            "occurred_at": None, "reported_at": now.isoformat(),
            "url": event.get("url"), "domain": "eonet.gsfc.nasa.gov",
            "cluster": "nasa-eonet", "primary": True,
            "source_name": "NASA EONET",
        })

    cyber = [c for c in state.get("cyber") or [] if isinstance(c, dict)]
    inputs["cisa_kev_recent"] = len(cyber)
    for row in cyber[:50]:
        raw.append({
            "title": f"KEV {row.get('cve') or ''} · {row.get('vendor') or ''} {row.get('name') or ''}".strip(),
            "type": "cyber", "actor": None, "target": row.get("vendor"),
            "country": None, "location_name": None, "lat": None, "lon": None,
            "location_precision": "unknown", "occurred_at": None,
            "reported_at": _iso(row.get("added")) or now.isoformat(),
            "url": None, "domain": "cisa.gov", "cluster": "cisa-kev",
            "primary": True, "source_name": "CISA KEV",
        })
    return raw, inputs


def _traffic_from_state(state):
    """Contagens observadas na exibição AIS/ADS-B já recolhida.

    Sem lista/estado saudável devolve None por chokepoint. Sem baseline
    histórica declarada, desvio continua None. As listas são amostras
    seleccionadas/truncadas e isso fica declarado no resultado.
    """
    ships = state.get("ships") if isinstance(state.get("ships"), list) else None
    ship_status = (state.get("ship_source_status") or {}).get("status")
    mil = state.get("mil") if isinstance(state.get("mil"), list) else None
    traffic = {}
    for name, lat, lon, radius, _channels in CHOKEPOINTS:
        def count(rows):
            if rows is None:
                return None
            return sum(1 for row in rows if isinstance(row, dict)
                       and isinstance(row.get("lat"), (int, float))
                       and isinstance(row.get("lon"), (int, float))
                       and _haversine_km(lat, lon, row["lat"], row["lon"]) <= radius)
        traffic[name] = {
            "ais_ships": count(ships) if ship_status == "ok" else None,
            "adsb_aircraft": count(mil),
            "baseline_ships": None,
        }
    return traffic


def update_event_map(state, now):
    """Publica state['fase45'] em sombra; não toca em mais nada."""
    raw, inputs = _raw_from_state(state, now)
    result = build_fase45(raw, traffic=_traffic_from_state(state), now=now)
    em = result["event_map"]
    # API leve: ordena por confiança/recência e declara truncagem.
    def sort_key(event):
        return (-event["confidence"]["score"], str(event.get("reported_at") or ""))
    em["points"].sort(key=sort_key)
    em["unlocated"].sort(key=sort_key)
    em["denominators"]["points_returned"] = min(len(em["points"]), 500)
    em["denominators"]["unlocated_returned"] = min(len(em["unlocated"]), 200)
    em["points"] = em["points"][:500]
    em["unlocated"] = em["unlocated"][:200]
    profiles = result["country_profiles"]
    profiles["denominators"]["profiles_returned"] = min(
        len(profiles["profiles"]), 40)
    profiles["profiles"] = profiles["profiles"][:40]
    result.update({
        "version": 1, "as_of": now.isoformat(), "inputs": inputs,
        "affects_escalation": False, "affects_alerts": False,
        "traffic_note": "AIS seleccionado (combustível/militar/luxo) e ADS-B "
                        "militar de exibição truncada; sem baseline, desvio=None.",
        "exposure_note": "Perfis sem canais bilaterais Portugal recolhidos: "
                         "exposição insuficiente, nunca zero.",
    })
    state["fase45"] = result
    return result
