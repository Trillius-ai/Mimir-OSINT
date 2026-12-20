"""Trajetos: aeronaves militares e navios AIS, recolha de 5 em 5 minutos."""
import json
import time
import urllib.request
from datetime import datetime, timezone

from .config import TRACK_SECONDS
from .fetch import fetch_json
from .military import summarize_military
from .operations import observe
from .state import lock, state


def mil_loop():
    """Voos militares de 5 em 5 min para desenhar trajetos (limite da fonte gratuita)."""
    while True:
        time.sleep(TRACK_SECONDS)
        try:
            with observe("collector", "aircraft") as operation:
                d = fetch_json("https://api.adsb.lol/v2/mil", timeout=20)
                # Fonte única (military.py), igual à recolha de 30 em 30 min:
                # contagens completas em mil_stats, exibição truncada a 300.
                summary = summarize_military(d.get("ac", []))
                mil = summary["mil"]
                now_ts = datetime.now(timezone.utc).timestamp()
                with lock:
                    state["mil"] = mil
                    state["mil_count"] = summary["mil_count"]
                    state["mil_stats"] = summary["mil_stats"]
                    tracks = state.get("mil_tracks") or {}
                    for a in mil:
                        if a.get("hex"):
                            pts = tracks.setdefault(a["hex"], [])
                            if not pts or abs(pts[-1][0] - a["lat"]) + abs(pts[-1][1] - a["lon"]) > 0.01:
                                pts.append([a["lat"], a["lon"], now_ts])
                            tracks[a["hex"]] = [pt for pt in pts if now_ts - pt[2] < 21600][-80:]
                    state["mil_tracks"] = {k: v for k, v in tracks.items() if v and now_ts - v[-1][2] < 21600}
                if not mil:
                    operation.result = "empty"
        except Exception:
            pass


SHIP_BOXES = [  # pontos de estrangulamento e rotas principais, caixas de 10x10 graus
    ("Portugal/Gibraltar", 35, -13, 44.5, -5), ("Canal da Mancha", 48, -6, 55, 4),
    ("Báltico", 54, 10, 62, 20), ("Mar Negro", 40, 27, 48, 37),
    ("Suez/Mar Vermelho", 22, 32, 32, 42), ("Bab el-Mandeb", 8, 40, 18, 50),
    ("Hormuz", 22, 52, 30, 62), ("Malaca", -2, 95, 8, 105),
    ("Taiwan", 20, 115, 30, 125), ("Panamá", 5, -85, 15, -75),
    ("Costa leste EUA", 35, -78, 44, -68), ("Golfo do México", 22, -95, 31, -85),
]


def ship_loop():
    """Navios AIS mundiais (Open Waters, sem chave): só petroleiros/combustível (tipo 80-89),
    militares (35) e de recreio/luxo (37, 30 m ou mais), nos pontos de estrangulamento."""
    while True:
        with observe("collector", "ships") as operation:
            ships, seen = [], set()
            failures = 0
            for zone, la0, lo0, la1, lo1 in SHIP_BOXES:
                try:
                    req = urllib.request.Request(
                        f"https://ais.openwaters.io/v1/vessels?bbox={la0},{lo0},{la1},{lo1}",
                        headers={"User-Agent": "osint-mundo/2.0 (uso pessoal)"})
                    with observe("http", "ais.openwaters.io") as request_operation:
                        with urllib.request.urlopen(req, timeout=25) as r:
                            d = request_operation.payload(json.load(r))
                    for f in d.get("features", []):
                        p = f.get("properties", {})
                        t = p.get("type") or 0
                        kind = ("Combustível" if 80 <= t <= 89 else
                                "Militar" if t == 35 else
                                "Luxo" if t == 37 and (p.get("length") or 0) >= 30 else None)
                        if not kind or (p.get("sog") or 0) < 2 or p.get("mmsi") in seen:
                            continue
                        seen.add(p.get("mmsi"))
                        lon, lat = f["geometry"]["coordinates"]
                        ships.append({"mmsi": p.get("mmsi"), "name": p.get("name") or "",
                                      "lat": lat, "lon": lon, "sog": p.get("sog"), "cog": p.get("cog"),
                                      "type": t, "kind": kind, "zone": zone,
                                      "length": p.get("length"),
                                      "dest": p.get("destination") or "", "flag": p.get("flag") or ""})
                except Exception:
                    failures += 1
                time.sleep(4)
            now_ts = datetime.now(timezone.utc).timestamp()
            with lock:
                state["ships"] = ships[:900]
                state["ships_count"] = len(ships)
                tracks = state.get("ship_tracks") or {}
                for a in ships:
                    if a.get("mmsi"):
                        pts = tracks.setdefault(str(a["mmsi"]), [])
                        if not pts or abs(pts[-1][0] - a["lat"]) + abs(pts[-1][1] - a["lon"]) > 0.005:
                            pts.append([a["lat"], a["lon"], now_ts])
                        tracks[str(a["mmsi"])] = [pt for pt in pts if now_ts - pt[2] < 43200][-60:]
                state["ship_tracks"] = {k: v for k, v in tracks.items() if v and now_ts - v[-1][2] < 43200}
            if failures:
                operation.result = "unavailable" if failures == len(SHIP_BOXES) else "partial"
            elif not ships:
                operation.result = "empty"
        time.sleep(240)
