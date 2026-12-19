import json
import time
from datetime import datetime
from io import BytesIO
from typing import Optional
import requests
from PIL import Image

from config import WEATHER_ICONS_FILE


class WeatherProvider:
    """Fetches Open-Meteo forecasts with date-aware caching and cached HTTPS weather icons."""

    def __init__(self, cache_ttl: int = 600, timeout: int = 5):
        self._cache_ttl = cache_ttl
        self._timeout = timeout
        self._cache = {
            "timestamp": 0.0,
            "date": None,
            "lat": None,
            "lon": None,
            "data": None,
        }
        self._icon_cache: dict[tuple[str, str, tuple[int, int]], Image.Image] = {}
        with open(WEATHER_ICONS_FILE, "r", encoding="utf-8") as f:
            self._weather_icons = json.load(f)

    def get_icon(self, code, is_daytime: bool, icon_size: tuple[int, int]) -> Optional[Image.Image]:
        time_of_day = "day" if is_daytime else "night"
        cache_key = (str(code), time_of_day, icon_size)
        if cache_key in self._icon_cache:
            return self._icon_cache[cache_key]

        icon_url = self._weather_icons.get(str(code), {}).get(time_of_day, {}).get("image")
        if not icon_url:
            print(f"No icon found for weather code {code} ({time_of_day}).")
            return None

        try:
            response = requests.get(icon_url, timeout=self._timeout)
            response.raise_for_status()
            icon = Image.open(BytesIO(response.content)).convert("RGBA").resize(icon_size)
            self._icon_cache[cache_key] = icon
            return icon
        except Exception as exc:
            print(f"Error loading weather icon {icon_url}: {exc}")
            return None

    def get_forecast(self, lat: float, lon: float) -> Optional[dict]:
        now_ts = time.time()
        today = datetime.now().date()

        if (
            self._cache["data"] is not None
            and (now_ts - self._cache["timestamp"]) < self._cache_ttl
            and self._cache["date"] == today
            and self._cache["lat"] == lat
            and self._cache["lon"] == lon
        ):
            return self._cache["data"]

        print("Fetching new weather data")
        start = today.strftime("%Y-%m-%dT00:00")
        end = today.strftime("%Y-%m-%dT23:00")

        url = (
            "https://api.open-meteo.com/v1/forecast?"
            f"latitude={lat}&longitude={lon}"
            "&hourly=temperature_2m,precipitation_probability,weathercode,uv_index,is_day"
            f"&start={start}&end={end}"
            "&timezone=auto"
        )

        try:
            response = requests.get(url, timeout=self._timeout)
            response.raise_for_status()
            data = response.json()
            self._cache = {
                "timestamp": now_ts,
                "date": today,
                "lat": lat,
                "lon": lon,
                "data": data,
            }
            return data
        except Exception as exc:
            print(f"Weather fetch error: {exc}")
            return None

    @staticmethod
    def extract_forecast_hours(data: dict, forecast_hours: list[int]) -> dict:
        hourly = data.get("hourly", {})
        hours = hourly.get("time", [])
        temps = hourly.get("temperature_2m", [])
        precipitation_probs = hourly.get("precipitation_probability", [])
        codes_data = hourly.get("weathercode", [])
        uv_index = hourly.get("uv_index", [])
        is_day_array = hourly.get("is_day", [])

        today = datetime.now().date()
        result = {}

        for i, t in enumerate(hours):
            dt = datetime.fromisoformat(t)
            if dt.hour in forecast_hours and dt.date() == today:
                result[dt.hour] = {
                    "temp": temps[i],
                    "precipitation_probability": precipitation_probs[i],
                    "code": codes_data[i],
                    "uv_index": uv_index[i],
                    "is_day": bool(is_day_array[i]),
                }
        return result
