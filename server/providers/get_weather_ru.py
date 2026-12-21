"""Погода через бесплатный Open-Meteo (без ключа). По умолчанию — Москва."""

import requests

from config.logger import setup_logging
from plugins_func.register import register_function, ToolType, ActionResponse, Action

TAG = __name__
logger = setup_logging()

DEFAULT_CITY = "Москва"

WMO = {
    0: "ясно", 1: "в основном ясно", 2: "переменная облачность", 3: "пасмурно",
    45: "туман", 48: "изморозь и туман", 51: "слабая морось", 53: "морось", 55: "сильная морось",
    56: "ледяная морось", 57: "сильная ледяная морось", 61: "небольшой дождь", 63: "дождь",
    65: "сильный дождь", 66: "ледяной дождь", 67: "сильный ледяной дождь", 71: "небольшой снег",
    73: "снег", 75: "сильный снег", 77: "снежная крупа", 80: "кратковременный дождь",
    81: "ливень", 82: "сильный ливень", 85: "снегопад", 86: "сильный снегопад",
    95: "гроза", 96: "гроза с градом", 99: "сильная гроза с градом",
}

get_weather_ru_desc = {
    "type": "function",
    "function": {
        "name": "get_weather_ru",
        "description": (
            "Текущая погода и прогноз на несколько дней. Если город не назван, "
            f"используется {DEFAULT_CITY}. Вызывай, когда спрашивают про погоду, "
            "температуру, дождь, снег, что надеть и т.п."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": f"Город, по умолчанию {DEFAULT_CITY}"},
                "days": {"type": "integer", "description": "Сколько дней прогноза, 1-7, по умолчанию 3"},
            },
            "required": [],
        },
    },
}


@register_function("get_weather_ru", get_weather_ru_desc, ToolType.WAIT)
def get_weather_ru(city=None, days=None):
    city = (city or DEFAULT_CITY).strip()
    days = max(1, min(int(days or 3), 7))
    try:
        geo = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "ru", "format": "json"},
            timeout=8,
        ).json()
        if not geo.get("results"):
            return ActionResponse(Action.REQLLM, f"Город «{city}» не найден.", None)
        place = geo["results"][0]
        fc = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"], "longitude": place["longitude"],
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "auto", "forecast_days": days, "wind_speed_unit": "ms",
            },
            timeout=8,
        ).json()
    except Exception as e:
        logger.bind(tag=TAG).error(f"Open-Meteo error: {e}")
        return ActionResponse(Action.REQLLM, "Не удалось получить погоду, сервис недоступен.", None)

    cur = fc["current"]
    lines = [
        f"Погода: {place['name']}, {place.get('country', '')}.",
        f"Сейчас {round(cur['temperature_2m'])}°C, ощущается как {round(cur['apparent_temperature'])}°C, "
        f"{WMO.get(cur['weather_code'], 'без осадков')}, ветер {round(cur['wind_speed_10m'])} м/с, "
        f"влажность {cur['relative_humidity_2m']}%.",
    ]
    d = fc["daily"]
    for i in range(len(d["time"])):
        lines.append(
            f"{d['time'][i]}: {WMO.get(d['weather_code'][i], '')}, "
            f"от {round(d['temperature_2m_min'][i])} до {round(d['temperature_2m_max'][i])}°C, "
            f"вероятность осадков {d['precipitation_probability_max'][i]}%."
        )
    return ActionResponse(Action.REQLLM, "\n".join(lines), None)
