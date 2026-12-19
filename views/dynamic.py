import re
import time
from datetime import datetime
import qrcode
import requests
from PIL import Image, ImageDraw

from config import Fonts
from views.common import render_centered_message
from views.messages import render_messages
from views.metro import draw_platform_section

_VAR_RE = re.compile(r"\{\{\s*([\w.-]+)\s*\}\}")
_NETWORK_WIDGETS = {"metro_platform", "weather_columns", "weather_graph", "films_scroller", "messages_board"}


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


def needs_network_spinner(page_def: dict | None) -> bool:
    if not page_def:
        return False
    ds = page_def.get("data_source")
    if isinstance(ds, dict) and ds.get("url"):
        return True
    for el in page_def.get("layout") or []:
        if isinstance(el, dict) and el.get("type") == "widget" and el.get("widget") in _NETWORK_WIDGETS:
            return True
    return False


class DynamicView:
    """
    Unified renderer for all VPS-managed page blueprints — both pure primitive
    layouts (`text`, `line`, `rect`, `qr`) and pages containing live widgets
    (`metro_platform`, `weather_columns`, `weather_graph`, `films_scroller`, `messages_board`).
    """

    def __init__(
        self,
        metro_provider=None,
        weather_views=None,
        films_view=None,
        messages_provider=None,
        dashboard_url: str = "https://dash.rubenp.com",
        timeout: int = 5,
    ):
        self._metro = metro_provider
        self._weather = weather_views
        self._films = films_view
        self._messages = messages_provider
        self._dashboard_url = dashboard_url.rstrip("/")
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
            print(f"Page '{slug}' data fetch failed ({url}): {exc}")
            return cached["values"] if cached else {}

    def render_with_meta(
        self,
        width: int,
        height: int,
        fonts: Fonts,
        page_def: dict | None,
        settings: dict,
        board_id: str,
        scroll_offset: int = 0,
        page: int = 0,
    ) -> tuple[Image.Image, dict]:
        meta = {"animating": False, "paginated": False, "has_more": False}
        if not page_def:
            return render_centered_message(width, height, fonts, ["Page", "not found"]), meta

        now = datetime.now()
        link_url = f"{self._dashboard_url}/addBoard/{board_id}"
        short_url = link_url.replace("https://", "").replace("http://", "")
        link_chunks = [short_url[i : i + 15] for i in range(0, len(short_url), 15)]

        base_vars = {
            "time": now.strftime("%H:%M"),
            "time_hms": now.strftime("%H:%M:%S"),
            "date": now.strftime("%a %d %b"),
            "board_id": board_id,
            "lat": settings.get("lat", 0.0),
            "lon": settings.get("lon", 0.0),
            "station1": settings.get("station1", ""),
            "station2": settings.get("station2", ""),
            "link_url": link_url,
            "link_line_1": link_chunks[0] if len(link_chunks) > 0 else "",
            "link_line_2": link_chunks[1] if len(link_chunks) > 1 else "",
            "link_line_3": link_chunks[2] if len(link_chunks) > 2 else "",
            "link_line_4": link_chunks[3] if len(link_chunks) > 3 else "",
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
                if not text:
                    continue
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
                    qr = qrcode.QRCode(
                        version=None,
                        error_correction=qrcode.constants.ERROR_CORRECT_L,
                        box_size=1,
                        border=0,
                    )
                    qr.add_data(qr_val)
                    qr.make(fit=True)
                    raw_qr = qr.make_image(fill_color="white", back_color="black").convert("RGB")
                    if raw_qr.width != size and size != 33:
                        raw_qr = raw_qr.resize((size, size), Image.NEAREST)
                    image.paste(raw_qr, (int(el.get("x", 0)), int(el.get("y", 0))))

            elif el_type == "widget":
                self._render_widget(el, image, draw, width, height, fonts, settings, scroll_offset, page, meta)

        return image, meta

    def _render_widget(
        self,
        el: dict,
        image: Image.Image,
        draw: ImageDraw.ImageDraw,
        width: int,
        height: int,
        fonts: Fonts,
        settings: dict,
        scroll_offset: int,
        page: int,
        meta: dict,
    ) -> None:
        kind = el.get("widget")
        ox = int(el.get("x", 0))
        oy = int(el.get("y", 0))

        if kind == "metro_platform" and self._metro is not None:
            slot = 2 if int(el.get("slot", 1)) == 2 else 1
            st_code = settings.get(f"station{slot}", "TYN")
            plat = settings.get(f"platform{slot}", str(slot))
            trains = self._metro.get_trains(st_code, plat)
            draw_platform_section(
                draw,
                width=int(el.get("w", width)),
                start_y=oy,
                station_name=self._metro.convert_station_code(st_code),
                platform=plat,
                trains=trains,
                fonts=fonts,
                offset_x=ox,
            )

        elif kind == "weather_columns" and self._weather is not None:
            sub = self._weather.render_forecast(width, height, fonts, settings)
            if sub is not None:
                image.paste(sub, (ox, oy))

        elif kind == "weather_graph" and self._weather is not None:
            sub = self._weather.render_graph(width, height, fonts, settings)
            if sub is not None:
                image.paste(sub, (ox, oy))

        elif kind == "films_scroller" and self._films is not None:
            sub = self._films.render(width, height, fonts, scroll_offset=scroll_offset, page=page)
            if sub is not None:
                image.paste(sub, (ox, oy))
            meta["animating"] = True

        elif kind == "messages_board" and self._messages is not None:
            sub, has_more = render_messages(width, height, fonts, self._messages, page=page)
            if sub is not None:
                image.paste(sub, (ox, oy))
            meta["paginated"] = True
            meta["has_more"] = has_more

    def render(
        self,
        width: int,
        height: int,
        fonts: Fonts,
        page_def: dict | None,
        settings: dict,
        board_id: str,
    ) -> Image.Image:
        img, _ = self.render_with_meta(width, height, fonts, page_def, settings, board_id)
        return img
