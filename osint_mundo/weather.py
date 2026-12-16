"""Clima de Portugal (Open-Meteo) e radar de precipitação (RainViewer)."""
from .fetch import fetch_json

CITIES = [("Lisboa", 38.72, -9.14), ("Porto", 41.16, -8.63), ("Coimbra", 40.20, -8.41),
          ("Faro", 37.02, -7.93), ("Évora", 38.57, -7.91), ("Braga", 41.55, -8.43),
          ("Funchal", 32.67, -16.92), ("Ponta Delgada", 37.74, -25.67)]

WMO = {0: "Céu limpo", 1: "Pouco nublado", 2: "Parcialmente nublado", 3: "Nublado",
       45: "Nevoeiro", 48: "Nevoeiro com gelo", 51: "Chuvisco", 53: "Chuvisco", 55: "Chuvisco forte",
       61: "Chuva fraca", 63: "Chuva", 65: "Chuva forte", 71: "Neve fraca", 73: "Neve", 75: "Neve forte",
       80: "Aguaceiros", 81: "Aguaceiros", 82: "Aguaceiros fortes", 95: "Trovoada",
       96: "Trovoada com granizo", 99: "Trovoada com granizo"}


def collect_weather(errors):
    out = {}
    cities = []
    for name, lat, lon in CITIES:
        try:
            d = fetch_json("https://api.open-meteo.com/v1/forecast"
                           f"?latitude={lat}&longitude={lon}"
                           "&current=temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m,wind_direction_10m,weather_code,precipitation"
                           "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,weather_code,wind_speed_10m_max,uv_index_max,sunrise,sunset"
                           "&timezone=Europe%2FLisbon&forecast_days=7", timeout=15)
            c, daily = d["current"], d["daily"]
            cities.append({"name": name, "temp": c["temperature_2m"], "feels": c["apparent_temperature"],
                           "hum": c["relative_humidity_2m"], "wind": c["wind_speed_10m"],
                           "wind_dir": c["wind_direction_10m"], "rain": c["precipitation"],
                           "cond": WMO.get(c["weather_code"], "—"), "code": c["weather_code"],
                           "days": [{"date": daily["time"][i], "max": daily["temperature_2m_max"][i],
                                     "min": daily["temperature_2m_min"][i],
                                     "rain_p": daily["precipitation_probability_max"][i],
                                     "rain_mm": daily["precipitation_sum"][i],
                                     "wind_max": daily["wind_speed_10m_max"][i],
                                     "uv": daily["uv_index_max"][i],
                                     "sunrise": daily["sunrise"][i][-5:], "sunset": daily["sunset"][i][-5:],
                                     "code": daily["weather_code"][i],
                                     "cond": WMO.get(daily["weather_code"][i], "—")}
                                    for i in range(len(daily["time"]))]})
        except Exception as e:
            errors.append(f"Clima {name}: {e}")
    if cities:
        out["weather"] = cities
    try:
        d = fetch_json("https://api.rainviewer.com/public/weather-maps.json", timeout=15)
        frames = (d.get("radar", {}).get("past") or [])[-8:]
        out["radar"] = {"host": d.get("host"), "frames": frames}
    except Exception as e:
        errors.append(f"Radar: {e}")
    return out
