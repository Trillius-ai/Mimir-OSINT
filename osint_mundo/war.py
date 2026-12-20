"""War Map: eventos de conflito estruturados, sem manchetes.

Fontes:
- GDELT 2.0 Events (ficheiros de 15 em 15 min, códigos CAMEO 15/18/19/20):
  eventos codificados automaticamente a partir de relatos mediáticos.
  Não são manchetes, mas a codificação é ruidosa: vale o agregado, não o evento isolado.
  Para não encher o mapa de crime interno codificado como "combate", só entram
  eventos com pelo menos um ator armado (militar, força não identificada, rebelde,
  insurgente, separatista ou espião), exceto violência em massa (raiz 20), que
  entra sempre. Testado a 2026-12-16 nas 8 h anteriores: 1.148 -> 207 eventos,
  EUA 233 -> cerca de 15.
"""
import io
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

from .config import USER_AGENT
from .operations import observe, origin
from .state import state

ROOTS = {"15", "18", "19", "20"}  # postura militar, agressão, combate, violência em massa
ARMED = {"MIL", "UAF", "REB", "INS", "SEP", "SPY"}  # tipos de ator CAMEO armados


def is_armed_event(actor_types, root):
    """Filtro de ruído: ator armado, exceto violência em massa (raiz 20)."""
    return root == "20" or bool(set(actor_types) & ARMED)


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with observe("http", origin(url)) as operation:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return operation.payload(r.read())


def _gdelt_events(errors):
    # eventos guardados antes do filtro de atores armados não têm "armed":
    # deita-os fora para o mapa não ficar uma semana com o ruído antigo
    existing = {e["id"]: e for e in state.get("war_events") or [] if e.get("armed")}
    try:
        last = _get("https://data.gdeltproject.org/gdeltv2/lastupdate.txt").decode()
        stamp = None
        for line in last.splitlines():
            if ".export.CSV.zip" in line:
                stamp = line.rsplit("/", 1)[-1].split(".")[0]
        if not stamp:
            raise ValueError("sem ficheiro export")
        latest = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except Exception as e:
        errors.append(f"WarMap GDELT: {e}")
        return list(existing.values())
    # primeira vez: semear 8 h; depois só ficheiros mais recentes do que o
    # último já processado (persistido), para não re-descarregar os mesmos
    # 4 zips em cada recolha. Ficheiros estáticos não deviam dar 429, mas
    # se derem, pára-se o ciclo e servem-se os eventos guardados.
    last_done = state.get("war_last_stamp") or ""
    if last_done:
        cursor = datetime.strptime(last_done, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        stamps = [cursor + timedelta(minutes=15 * i) for i in range(1, 33)
                  if cursor + timedelta(minutes=15 * i) <= latest]
    else:
        stamps = [latest - timedelta(minutes=15 * i) for i in reversed(range(32))]
    for ts in stamps:
        url = "https://data.gdeltproject.org/gdeltv2/%s.export.CSV.zip" % ts.strftime("%Y%m%d%H%M%S")
        try:
            z = zipfile.ZipFile(io.BytesIO(_get(url)))
            rows = z.read(z.namelist()[0]).decode("utf-8", "replace").splitlines()
        except urllib.error.HTTPError as e:
            errors.append(f"WarMap GDELT: {e}")
            break
        except Exception as e:
            errors.append(f"WarMap GDELT: {e}")
            break
        time.sleep(0.5)  # cortesia com o host estático entre ficheiros
        for row in rows:
            f = row.split("\t")
            if len(f) < 61 or f[28] not in ROOTS or not f[56] or not f[57]:
                continue
            try:
                mentions = int(f[31] or 0)
                lat, lon = float(f[56]), float(f[57])
            except ValueError:
                continue
            if mentions < 3 or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            # tipos de ator: Actor1Type1-3 = f[12:15], Actor2Type1-3 = f[22:25]
            if not is_armed_event([f[12], f[13], f[14], f[22], f[23], f[24]], f[28]):
                continue
            place = f[52].strip()
            existing[f[0]] = {
                "id": f[0], "ts": f[59], "a1": f[6].title(), "a2": f[16].title(),
                "code": f[26], "root": f[28], "gold": float(f[30] or 0),
                "mentions": mentions, "place": place,
                "country": place.rsplit(",", 1)[-1].strip() if "," in place else place,
                "lat": lat, "lon": lon, "armed": True,
            }
        state["war_last_stamp"] = ts.strftime("%Y%m%d%H%M%S")
    if state.get("war_last_stamp") != stamp:
        errors.append("WarMap GDELT: recolha parcial; cursor pendente")
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y%m%d%H%M%S")
    events = [e for e in existing.values() if e["ts"] >= cutoff]
    events.sort(key=lambda e: e["ts"], reverse=True)
    return events[:3500]


def collect_war(errors):
    return {"war_events": _gdelt_events(errors)}
