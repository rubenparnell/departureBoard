import re
import time
from datetime import datetime
import qrcode
import requests
from PIL import Image, ImageDraw

from config import Fonts
from views.common import render_centered_message

_VAR_RE = re.compile(r"\{\{\s*([\w.-]+)\s*\}\}")


def _extract_path(obj, path: str):
    """Resolve a dot-separated path like 'data.items.0.name' against JSON dicts/lists."""
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            if 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return ""
        else:
            return ""
    return cur


def _substitute(template: str, variables: dict) -> str:
    return _VAR_RE.sub(lambda m: str(variables.get(m.group(1), "")), str(template or ""))


def _pick_font(fonts: Fonts, font_name: str):
    name = (font_name or "4x6").strip().lower()
    if name == "10x20":
        return fonts.large
    if name == "5x8":
        return fonts.regular
    return fonts.small


class DynamicView:
    """Renders any admin-published JSON page blueprint onto the LED matrix."""

    def __init__(self, timeout: int = 5):
        self._timeout = timeout
        self._data_cache: dict[str, dict] = {}  # slug -> {"ts": float, "values": dict}

    def _fetch_data_source(self, slug: str, data_source: dict | None, base_vars: dict) -> dict:
        if not isinstance(data_source, dict):
            return {}
        url_template = (data_source.get("url") or "").strip()
        if not url_template:
            return {}

        ttl = max(10, int(data_source.get("ttl", 300)))
        now = time.time()
        cached = self._data_cache.get(slug)
        if cached and (now - cached["ts"]) < ttl:
            return cached["values"]

        url = _substitute(url_template, base_vars)
        try:
            res = requests.get(url, timeout=self._timeout)
            res.raise_for_status()
            payload = res.json()
            fields = data_source.get("fields") or {}
            values = {}
            if isinstance(fields, dict):
                for key, path in fields.items():
                    values[str(key)] = _extract_path(payload, str(path))
            self._data_cache[slug] = {"ts": now, "values": values}
            return values
        except Exception as exc:
            print(f"Dynamic page '{slug}' data fetch failed ({url}): {exc}")
            return cached["values"] if cached else {}

    def render(
        self,
        width: int,
        height: int,
        fonts: Fonts,
        page_def: dict | None,
        settings: dict,
        board_id: str,
    ) -> Image.Image:
        if not page_def:
            return render_centered_message(width, height, fonts, ["Custom page", "not found"])

        now = datetime.now()
        base_vars = {
            "time": now.strftime("%H:%M"),
            "date": now.strftime("%a %d %b"),
            "board_id": board_id,
            "lat": settings.get("lat", 0.0),
            "lon": settings.get("lon", 0.0),
            "station1": settings.get("station1", ""),
            "station2": settings.get("station2", ""),
        }

        fetched = self._fetch_data_source(page_def["slug"], page_def.get("data_source"), base_vars)
        variables = {**base_vars, **fetched}

        image = Image.new("RGB", (width, height), (0, 0, 0))
        draw = ImageDraw.Draw(image)

        for el in page_def.get("layout") or []:
            if not isinstance(el, dict):
                continue
            el_type = el.get("type")

            if el_type == "rect":
                x = int(el.get("x", 0))
                y = int(el.get("y", 0))
                w = int(el.get("w", 1))
                h = int(el.get("h", 1))
                draw.rectangle(
                    (x, y, x + max(0, w - 1), y + max(0, h - 1)),
                    fill=el.get("fill") or None,
                    outline=el.get("outline") or None,
                )

            elif el_type == "line":
                draw.line(
                    (int(el.get("x1", 0)), int(el.get("y1", 0)), int(el.get("x2", 0)), int(el.get("y2", 0))),
                    fill=el.get("colour", "#ffffff"),
                    width=max(1, int(el.get("width", 1))),
                )

            elif el_type == "text":
                font = _pick_font(fonts, el.get("font", "4x6"))
                text = _substitute(el.get("value", ""), variables)
                x = int(el.get("x", 0))
                y = int(el.get("y", 0))
                align = (el.get("align") or "left").lower()
                if align == "center":
                    x = int(x - font.getlength(text) / 2)
                elif align == "right":
                    x = int(x - font.getlength(text))
                draw.text((x, y), text, font=font, fill=el.get("colour", "#ffffff"))

            elif el_type == "qr":
                size = max(16, min(min(width, height), int(el.get("size", 32))))
                qr_val = _substitute(el.get("value", ""), variables)
                if qr_val:
                    qr_img = qrcode.make(qr_val).resize((size, size)).convert("RGB")
                    image.paste(qr_img, (int(el.get("x", 0)), int(el.get("y", 0))))

        return image
