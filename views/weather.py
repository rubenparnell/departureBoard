from datetime import datetime
from typing import Optional
from PIL import Image, ImageDraw

from config import (
    Fonts,
    PRIMARY_COLOUR,
    RAIN_COLOUR,
    SECONDARY_COLOUR,
    TEMP_COLOUR,
    UV_COLOUR,
)
from providers.weather import WeatherProvider
from views.common import render_centered_message


class WeatherViews:
    def __init__(self, provider: WeatherProvider):
        self._provider = provider
        self._last_forecast_key = None
        self._last_rendered_image: Optional[Image.Image] = None

    def render_forecast(self, width: int, height: int, fonts: Fonts, settings: dict) -> Image.Image:
        data = self._provider.get_forecast(settings["lat"], settings["lon"])
        if not data:
            return render_centered_message(width, height, fonts, ["Weather", "unavailable"])

        forecast_hours = settings.get("forecast_hours") or [9, 12, 15, 18]
        time_data = self._provider.extract_forecast_hours(data, forecast_hours)

        cache_key = (tuple(forecast_hours), json_safe_key(time_data))
        if cache_key == self._last_forecast_key and self._last_rendered_image is not None:
            return self._last_rendered_image

        image = Image.new("RGB", (width, height), (0, 0, 0))
        draw = ImageDraw.Draw(image)

        num_cols = max(1, len(forecast_hours))
        col_width = width // num_cols
        icon_dim = min(24, col_width)
        y_start = 1

        for i, hour in enumerate(forecast_hours):
            x = i * col_width
            if hour not in time_data:
                continue

            forecast = time_data[hour]
            hour_text = f"{hour}:00"
            temp_text = f"{round(forecast['temp'])}°"
            precip_text = f"{forecast['precipitation_probability']}%"
            uv_index_text = f"{forecast['uv_index']}"

            hour_x = x + (col_width - fonts.small.getlength(hour_text)) // 2
            temp_x = x + (col_width - fonts.small.getlength(temp_text)) // 2
            precip_x = x + (col_width - fonts.small.getlength(precip_text)) // 2
            uv_x = x + (col_width - fonts.small.getlength(uv_index_text)) // 2

            draw.text((hour_x, y_start), hour_text, font=fonts.small, fill=PRIMARY_COLOUR)
            draw.text((temp_x, y_start + 8), temp_text, font=fonts.small, fill=TEMP_COLOUR)
            draw.text((precip_x, y_start + 15), precip_text, font=fonts.small, fill=RAIN_COLOUR)
            draw.text((uv_x, y_start + 22), uv_index_text, font=fonts.small, fill=UV_COLOUR)

            icon = self._provider.get_icon(forecast["code"], forecast["is_day"], icon_size=(icon_dim, icon_dim))
            if icon:
                icon_x = x + (col_width - icon.width) // 2
                image.paste(icon, (icon_x, y_start + 24), icon)

            if i < num_cols - 1:
                draw.line([(x + col_width - 1, 0), (x + col_width - 1, height)], fill=(50, 50, 50))

        self._last_forecast_key = cache_key
        self._last_rendered_image = image
        return image

    def render_graph(self, width: int, height: int, fonts: Fonts, settings: dict) -> Image.Image:
        data = self._provider.get_forecast(settings["lat"], settings["lon"])
        if not data:
            return render_centered_message(width, height, fonts, ["Weather graph", "unavailable"])

        hourly = data.get("hourly", {})
        hours = hourly.get("time", [])
        temps = hourly.get("temperature_2m", [])
        precipitation_probs = hourly.get("precipitation_probability", [])
        uv_index = hourly.get("uv_index", [])

        now = datetime.now()
        today = now.date()

        times = []
        today_temps = []
        today_precip = []
        today_uv = []
        for i, t in enumerate(hours):
            dt = datetime.fromisoformat(t)
            if dt.date() == today:
                times.append(dt)
                today_temps.append(temps[i])
                today_precip.append(precipitation_probs[i])
                today_uv.append(uv_index[i])

        if not times:
            return render_centered_message(width, height, fonts, ["No weather data", "for today"])

        side_panel_width = 18
        graph_width = width - side_panel_width

        image = Image.new("RGB", (width, height), (0, 0, 0))
        draw = ImageDraw.Draw(image)

        min_temp = min(today_temps)
        max_temp = max(today_temps)
        temp_range = (max_temp - min_temp) or 1

        total_hours = 24

        def scale_x(hour_val: float) -> int:
            return int(hour_val / total_hours * graph_width)

        def scale_y_temp(temp: float) -> int:
            return int(height - ((temp - min_temp) / temp_range * height))

        def scale_y_precip(prob: float) -> int:
            return int(height - (prob / 100 * height))

        def scale_y_uv(uv: float) -> int:
            return int(height - (uv / 11 * height))

        for i in range(1, len(times)):
            x1, x2 = scale_x(times[i - 1].hour), scale_x(times[i].hour)
            draw.line((x1, scale_y_temp(today_temps[i - 1]), x2, scale_y_temp(today_temps[i])), fill=TEMP_COLOUR, width=1)
            draw.line((x1, scale_y_precip(today_precip[i - 1]), x2, scale_y_precip(today_precip[i])), fill=RAIN_COLOUR, width=1)
            draw.line((x1, scale_y_uv(today_uv[i - 1]), x2, scale_y_uv(today_uv[i])), fill=UV_COLOUR, width=1)

        current_x = scale_x(now.hour + now.minute / 60)
        draw.line((current_x, 0, current_x, height), fill=PRIMARY_COLOUR, width=1)

        # Side panel
        panel_x = width - side_panel_width
        current_temp = None
        current_precip = None
        current_uv = None
        for i, dt in enumerate(times):
            if dt.hour == now.hour:
                current_temp = round(today_temps[i])
                current_precip = round(today_precip[i])
                current_uv = round(today_uv[i], 1)
                break

        if current_temp is None:
            current_temp = round(today_temps[-1])
        if current_precip is None:
            current_precip = round(today_precip[-1])
        if current_uv is None:
            current_uv = round(today_uv[-1], 1)

        draw.line((panel_x - 1, 0, panel_x - 1, height), fill=SECONDARY_COLOUR, width=1)
        draw.text((panel_x + 1, 0), now.strftime("%H:%M"), font=fonts.small, fill=PRIMARY_COLOUR)
        draw.text((panel_x + 1, 7), f"{round(current_temp)}°", font=fonts.small, fill=TEMP_COLOUR)
        draw.text((panel_x + 1, 14), f"↑{round(max_temp)}°", font=fonts.small, fill=(255, 0, 0))
        draw.text((panel_x + 1, 21), f"↓{round(min_temp)}°", font=fonts.small, fill=(0, 0, 255))
        draw.text((panel_x + 1, 28), f"{round(current_precip)}%", font=fonts.small, fill=RAIN_COLOUR)
        draw.text((panel_x + 1, 35), f"ƀ{current_uv}", font=fonts.small, fill=UV_COLOUR)

        return image


def json_safe_key(time_data: dict) -> tuple:
    return tuple(sorted((hour, tuple(sorted(vals.items()))) for hour, vals in time_data.items()))
