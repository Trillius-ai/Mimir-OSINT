"""Weather for Portugal: a single scheduled batch + independent rain radar."""
import time
from datetime import datetime
from urllib.parse import urlencode

from .fetch import fetch_json
from .source_health import HOUR, number, run_source

CITIES = [("Lisboa", 38.72, -9.14), ("Porto", 41.16, -8.63), ("Coimbra", 40.20, -8.41),
          ("Faro", 37.02, -7.93), ("Évora", 38.57, -7.91), ("Braga", 41.55, -8.43),
          ("Funchal", 32.67, -16.92), ("Ponta Delgada", 37.74, -25.67)]
WEATHER_REFRESH = HOUR
WEATHER_MAX_AGE = 3 * HOUR

WMO = {0: "Céu limpo", 1: "Pouco nublado", 2: "Parcialmente nublado", 3: "Nublado",
       45: "Nevoeiro", 48: "Nevoeiro com gelo", 51: "Chuvisco", 53: "Chuvisco", 55: "Chuvisco forte",
       61: "Chuva fraca", 63: "Chuva", 65: "Chuva forte", 71: "Neve fraca", 73: "Neve", 75: "Neve forte",
       80: "Aguaceiros", 81: "Aguaceiros", 82: "Aguaceiros fortes", 95: "Trovoada",
       96: "Trovoada com granizo", 99: "Trovoada com granizo"}

CURRENT = {"temp": "temperature_2m", "feels": "apparent_temperature",
           "hum": "relative_humidity_2m", "wind": "wind_speed_10m",
           "wind_dir": "wind_direction_10m", "rain": "precipitation", "code": "weather_code"}
DAILY = {"max": "temperature_2m_max", "min": "temperature_2m_min",
         "rain_p": "precipitation_probability_max", "rain_mm": "precipitation_sum",
         "wind_max": "wind_speed_10m_max", "uv": "uv_index_max", "code": "weather_code",
         "sunrise": "sunrise", "sunset": "sunset"}


def forecast_url():
    return "https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": ",".join(str(city[1]) for city in CITIES),
        "longitude": ",".join(str(city[2]) for city in CITIES),
        "current": ",".join(CURRENT.values()), "daily": ",".join(DAILY.values()),
        "timezone": "auto", "forecast_days": 7,
    })


def _parse_city(row, city):
    name, lat, lon = city
    # Model grid coordinates can differ slightly from the requested point.
    if (not isinstance(row, dict) or not number(row.get("latitude"))
            or not number(row.get("longitude")) or abs(row["latitude"] - lat) > 0.5
            or abs(row["longitude"] - lon) > 0.5):
        raise ValueError("unexpected forecast location")
    nearest = min(CITIES, key=lambda candidate: (row["latitude"] - candidate[1]) ** 2
                  + (row["longitude"] - candidate[2]) ** 2)
    if nearest != city:
        raise ValueError("forecast assigned to wrong city")
    current, daily = row["current"], row["daily"]
    result = {key: current[field] for key, field in CURRENT.items()}
    if not all(number(value) for value in result.values()):
        raise ValueError("invalid current forecast")
    dates = daily["time"]
    if not isinstance(dates, list) or len(dates) != 7:
        raise ValueError("invalid forecast dates")
    if any(not isinstance(daily.get(key), list) or len(daily[key]) != len(dates) for key in DAILY.values()):
        raise ValueError("forecast arrays mismatch")
    days = []
    for i, date in enumerate(dates):
        datetime.strptime(date, "%Y-%m-%d")
        day = {key: daily[field][i] for key, field in DAILY.items()}
        for key in ("sunrise", "sunset"):
            day[key] = datetime.fromisoformat(day[key]).strftime("%H:%M")
        if not all(number(value) for key, value in day.items() if key not in ("sunrise", "sunset")):
            raise ValueError("invalid daily forecast")
        days.append({"date": date, **day, "cond": WMO.get(day["code"], "—")})
    return {"name": name, **result, "cond": WMO.get(result["code"], "—"), "days": days}


def parse_forecasts(payload):
    """Return only identifiable valid cities; never assign another city's weather."""
    if not isinstance(payload, list) or len(payload) != len(CITIES):
        raise ValueError("invalid multi-location forecast")
    result = []
    for row, city in zip(payload, CITIES):
        try:
            result.append(_parse_city(row, city))
        except (ValueError, KeyError, TypeError, IndexError):
            continue
    return result


def collect_weather(errors, previous_meta=None, previous_weather=None, clock=time.time):
    meta = dict(previous_meta or {})
    old = {row["name"]: dict(row) for row in previous_weather or [] if isinstance(row, dict) and "name" in row}
    rows = run_source(meta, "open_meteo_cities", lambda: parse_forecasts(fetch_json(forecast_url(), timeout=30)),
                      WEATHER_REFRESH, WEATHER_REFRESH, clock)
    now = clock()
    if rows is not None:
        for row in rows:
            old[row["name"]] = {**row, "fetched": meta["last_ok"]}
        meta["regions"] = [row["name"] for row in rows]
        meta["missing_regions"] = [name for name, *_ in CITIES if name not in meta["regions"]]
    if meta.get("last_error"):
        errors.append("Clima Portugal: " + meta["last_error"])
    elif meta.get("missing_regions"):
        errors.append("Clima Portugal: cobertura parcial (" + str(len(meta["missing_regions"])) + " cidades em falta)")
    cities = []
    for name, *_ in CITIES:
        row = old.get(name)
        if row:
            stamp = row.get("fetched")
            cities.append({**row, "stale": not number(stamp) or not 0 <= now - stamp <= WEATHER_MAX_AGE
                           or name in (meta.get("missing_regions") or []) or bool(meta.get("last_error"))})
    out = {"weather_status": meta, "weather": cities}
    try:
        d = fetch_json("https://api.rainviewer.com/public/weather-maps.json", timeout=15)
        frames = (d.get("radar", {}).get("past") or [])[-8:]
        out["radar"] = {"host": d.get("host"), "frames": frames}
    except Exception as e:
        errors.append(f"Radar: {e}")
    return out
