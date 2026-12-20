"""
Generic, widget-free scene renderer for the Raspberry Pi LED matrix.

All upstream data fetching, scraping, charts, weather icons, and page layouts
live on the VPS. The Pi simply renders 3 generic scene payloads pushed from the
VPS over `boards/<board_id>/scene`:
  1. `off`        - turns off LED matrix and status LED
  2. `frames`     - displays 1 or more pre-rendered 96x48 PNG frames
  3. `primitives` - draws `rect`, `line`, and `text` (with local clock variables
                    and smooth pixel scrolling when `scroll: true`)
"""

import base64
import os
import re
import threading
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw

from config import Fonts

_VAR_RE = re.compile(r"\{\{\s*([\w.-]+)\s*\}\}")

DEFAULT_LOCAL_SCENES = {
    "clock": {
        "mode": "clock",
        "kind": "primitives",
        "brightness": 80,
        "tick": 1.0,
        "page_ticks": 0,
        "pages": [[
            {
                "type": "text",
                "x": 48,
                "y": 14,
                "font": "10x20",
                "colour": "#f67319",
                "align": "center",
                "value": "{{ time_hms }}",
            },
            {
                "type": "text",
                "x": 48,
                "y": 32,
                "font": "4x6",
                "colour": "#0309b6",
                "align": "center",
                "value": "{{ date }}",
            },
        ]],
    },
    "off": {
        "mode": "off",
        "kind": "off",
        "brightness": 0,
    },
}


class SceneStore:
    """Thread-safe cache of the latest VPS-pushed scene per mode slug."""

    def __init__(self):
        self._lock = threading.Lock()
        self._scenes: dict[str, dict] = dict(DEFAULT_LOCAL_SCENES)
        self._decoded_frames: dict[str, list[Image.Image]] = {}

    def set_scene(self, scene: dict) -> str | None:
        if not isinstance(scene, dict) or not scene.get("mode"):
            return None
        mode = str(scene["mode"])
        decoded: list[Image.Image] = []
        if scene.get("kind") == "frames":
            for b64 in scene.get("frames") or []:
                try:
                    raw = base64.b64decode(b64)
                    decoded.append(Image.open(BytesIO(raw)).convert("RGB"))
                except Exception as exc:
                    print(f"Failed to decode frame for {mode}: {exc}")

        with self._lock:
            self._scenes[mode] = scene
            if decoded:
                self._decoded_frames[mode] = decoded
            elif mode in self._decoded_frames:
                del self._decoded_frames[mode]
        return mode

    def get_scene(self, mode: str) -> tuple[dict | None, list[Image.Image]]:
        with self._lock:
            return self._scenes.get(mode), list(self._decoded_frames.get(mode, []))


def _pick_font(fonts: Fonts, font_name: str):
    name = (font_name or "4x6").strip().lower()
    if name == "10x20":
        return fonts.large
    if name == "5x8":
        return fonts.regular
    return fonts.small


def _substitute_local_clock(text: str) -> str:
    tz_name = os.getenv("TIMEZONE", "Europe/London").strip()
    try:
        now = datetime.now(ZoneInfo(tz_name)) if tz_name else datetime.now()
    except Exception:
        now = datetime.now()
    local_vars = {
        "time": now.strftime("%H:%M"),
        "time_hms": now.strftime("%H:%M:%S"),
        "hour": now.strftime("%H"),
        "minute": now.strftime("%M"),
        "second": now.strftime("%S"),
        "date": now.strftime("%a %d %b"),
        "day_name": now.strftime("%a"),
        "day": now.strftime("%d"),
        "month": now.strftime("%b"),
        "year": now.strftime("%Y"),
    }
    return _VAR_RE.sub(lambda m: local_vars.get(m.group(1), ""), str(text or ""))


def _draw_scrolling_text(
    draw: ImageDraw.ImageDraw,
    width: int,
    x: int,
    y: int,
    text: str,
    font,
    colour,
    scroll_offset: int,
    pause_frames: int = 40,
) -> None:
    text_width = int(font.getlength(text))
    avail = width - x
    if text_width <= avail:
        draw.text((x, y), text, font=font, fill=colour)
        return

    max_scroll = text_width - avail
    total_cycle = pause_frames + max_scroll + pause_frames
    pos = scroll_offset % total_cycle
    if pos < pause_frames:
        draw_x = x
    elif pos < pause_frames + max_scroll:
        draw_x = x - (pos - pause_frames)
    else:
        draw_x = x - max_scroll
    draw.text((draw_x, y), text, font=font, fill=colour)


def render_primitive_scene_page(
    width: int,
    height: int,
    fonts: Fonts,
    elements: list[dict],
    scroll_offset: int = 0,
) -> Image.Image:
    image = Image.new("RGB", (width, height), (0, 0, 0))
    draw = ImageDraw.Draw(image)

    for el in elements:
        if not isinstance(el, dict):
            continue
        el_type = el.get("type")

        if el_type == "rect":
            x, y = int(el.get("x", 0)), int(el.get("y", 0))
            w, h = int(el.get("w", 1)), int(el.get("h", 1))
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
            text = _substitute_local_clock(el.get("value", ""))
            if not text:
                continue
            x, y = int(el.get("x", 0)), int(el.get("y", 0))
            colour = el.get("colour", "#ffffff")
            if el.get("scroll"):
                _draw_scrolling_text(draw, width, x, y, text, font, colour, scroll_offset)
            else:
                align = (el.get("align") or "left").lower()
                if align == "center":
                    x = int(x - font.getlength(text) / 2)
                elif align == "right":
                    x = int(x - font.getlength(text))
                draw.text((x, y), text, font=font, fill=colour)

    return image
