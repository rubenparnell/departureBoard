import json
import os
import tempfile
import threading
from dataclasses import dataclass
from dotenv import load_dotenv
from PIL import ImageFont

from default_pages import DEFAULT_PAGE_BLUEPRINTS, get_default_manifest

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(BASE_DIR, "settings.json")
CUSTOM_PAGES_FILE = os.path.join(BASE_DIR, "custom_pages.json")

MODES = [p["slug"] for p in DEFAULT_PAGE_BLUEPRINTS]

DEFAULT_SETTINGS = {
    "station1": "TYN",
    "platform1": "1",
    "station2": "TYN",
    "platform2": "2",
    "lat": 0.0,
    "lon": 0.0,
    "forecast_hours": [9, 12, 15, 18],
    "pages": list(MODES),
    "brightness": 100,
    "flip_180": False,
}

# Colours
PRIMARY_COLOUR = (246, 115, 25)
SECONDARY_COLOUR = (6, 234, 49)
RAIN_COLOUR = (33, 227, 253)
TEMP_COLOUR = (252, 238, 70)
UV_COLOUR = (253, 72, 34)


@dataclass(frozen=True)
class AppConfig:
    mqtt_broker: str
    mqtt_port: int
    board_id: str
    mqtt_username: str
    mqtt_password: str
    dashboard_url: str
    board_api_key: str
    ap_ip: str
    mock_display: bool


def load_config() -> AppConfig:
    load_dotenv(os.path.join(BASE_DIR, ".env"))

    required = ["MQTT_BROKER", "MQTT_PORT", "BOARD_ID", "MQTT_USERNAME", "MQTT_PASSWORD"]
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError(
            f"Missing required environment variable(s) in .env: {', '.join(missing)}. "
            "See .env.example for the expected format."
        )

    raw_port = os.getenv("MQTT_PORT", "").strip()
    try:
        mqtt_port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError(f"Invalid MQTT_PORT value {raw_port!r}: must be an integer.") from exc

    return AppConfig(
        mqtt_broker=os.getenv("MQTT_BROKER", "").strip(),
        mqtt_port=mqtt_port,
        board_id=os.getenv("BOARD_ID", "").strip(),
        mqtt_username=os.getenv("MQTT_USERNAME", "").strip(),
        mqtt_password=os.getenv("MQTT_PASSWORD", "").strip(),
        dashboard_url=os.getenv("DASHBOARD_URL", "https://dash.rubenp.com").rstrip("/"),
        board_api_key=os.getenv("BOARD_API_KEY", "").strip(),
        ap_ip=os.getenv("AP_IP", "192.168.4.1").strip(),
        mock_display=os.getenv("MOCK_DISPLAY", "").strip().lower() in ("1", "true", "yes"),
    )


@dataclass(frozen=True)
class Fonts:
    regular: ImageFont.FreeTypeFont
    regular_size: int
    small: ImageFont.FreeTypeFont
    small_height: int
    large: ImageFont.FreeTypeFont
    large_height: int


def load_fonts() -> Fonts:
    return Fonts(
        regular=ImageFont.truetype(os.path.join(BASE_DIR, "5x8.bdf"), 8),
        regular_size=8,
        small=ImageFont.truetype(os.path.join(BASE_DIR, "4x6.bdf"), 6),
        small_height=6,
        large=ImageFont.truetype(os.path.join(BASE_DIR, "10x20.bdf"), 20),
        large_height=20,
    )


def _parse_forecast_hours(value) -> list[int]:
    if isinstance(value, list):
        parsed = []
        for item in value:
            try:
                hour = int(str(item).strip())
                if 0 <= hour <= 23:
                    parsed.append(hour)
            except ValueError:
                continue
        return parsed or list(DEFAULT_SETTINGS["forecast_hours"])

    if isinstance(value, str):
        parsed = []
        for item in value.split(","):
            s = item.strip()
            if s.isdigit():
                hour = int(s)
                if 0 <= hour <= 23:
                    parsed.append(hour)
        return parsed or list(DEFAULT_SETTINGS["forecast_hours"])

    return list(DEFAULT_SETTINGS["forecast_hours"])


def _parse_pages(value, extra_valid: set[str] | None = None) -> list[str]:
    if not isinstance(value, list):
        return list(MODES)
    allowed = set(MODES)
    if extra_valid:
        allowed.update(extra_valid)
    parsed: list[str] = []
    for item in value:
        mode = str(item).strip()
        if mode in allowed and mode not in parsed:
            parsed.append(mode)
    return parsed or list(MODES)


class CustomPagesStore:
    """Thread-safe store for VPS-published JSON page blueprints (all board pages)."""

    def __init__(self, path: str = CUSTOM_PAGES_FILE):
        self._path = path
        self._lock = threading.Lock()
        self._manifest = self._load_or_init()

    def _load_or_init(self) -> dict:
        if not os.path.exists(self._path):
            return get_default_manifest()
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("pages"), list) and data["pages"]:
                return {"version": int(data.get("version", 0)), "pages": data["pages"]}
        except Exception as exc:
            print(f"Failed to read {self._path}: {exc}")
        return get_default_manifest()

    def _write_atomic(self, data: dict) -> None:
        directory = os.path.dirname(self._path) or "."
        fd, tmp_path = tempfile.mkstemp(prefix=".pages_", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                json.dump(data, tmp_file, indent=2)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, self._path)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def replace_manifest(self, manifest: dict) -> None:
        if not isinstance(manifest, dict) or not isinstance(manifest.get("pages"), list):
            return
        normalized = {
            "version": int(manifest.get("version", 0)),
            "pages": [p for p in manifest["pages"] if isinstance(p, dict) and p.get("slug")],
        }
        with self._lock:
            self._write_atomic(normalized)
            self._manifest = normalized
        print(f"Updated custom pages manifest (v{normalized['version']}, {len(normalized['pages'])} page(s))")

    def get_all(self) -> list[dict]:
        with self._lock:
            return list(self._manifest.get("pages", []))

    def get_by_slug(self, slug: str) -> dict | None:
        with self._lock:
            for page in self._manifest.get("pages", []):
                if page.get("slug") == slug:
                    return dict(page)
        return None

    def slugs(self) -> set[str]:
        with self._lock:
            return {p["slug"] for p in self._manifest.get("pages", []) if p.get("slug")}

    def ordered_default_slugs(self) -> list[str]:
        with self._lock:
            pages = self._manifest.get("pages", [])
            defaults = [p["slug"] for p in pages if p.get("slug") and p.get("default", False)]
            return defaults or [p["slug"] for p in pages if p.get("slug")] or list(MODES)


class SettingsStore:
    """Thread-safe wrapper around settings.json with atomic disk writes."""

    def __init__(self, path: str = SETTINGS_FILE, extra_modes_fn=None):
        self._path = path
        self._extra_modes_fn = extra_modes_fn
        self._lock = threading.Lock()
        self._settings = self._load_or_init()

    def _extra_modes(self) -> set[str]:
        return self._extra_modes_fn() if self._extra_modes_fn else set()

    def _load_or_init(self) -> dict:
        if not os.path.exists(self._path):
            self._write_atomic(DEFAULT_SETTINGS)
            return dict(DEFAULT_SETTINGS)
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = dict(DEFAULT_SETTINGS)
            merged.update(data)
            merged["forecast_hours"] = _parse_forecast_hours(merged.get("forecast_hours"))
            merged["pages"] = _parse_pages(merged.get("pages"), self._extra_modes())
            try:
                merged["brightness"] = max(0, min(100, int(merged.get("brightness", 100))))
            except (TypeError, ValueError):
                merged["brightness"] = 100
            merged["flip_180"] = bool(merged.get("flip_180", False))
            return merged
        except Exception as exc:
            print(f"Failed to read {self._path}, resetting to defaults: {exc}")
            self._write_atomic(DEFAULT_SETTINGS)
            return dict(DEFAULT_SETTINGS)

    def _write_atomic(self, data: dict) -> None:
        directory = os.path.dirname(self._path) or "."
        fd, tmp_path = tempfile.mkstemp(prefix=".settings_", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                json.dump(data, tmp_file, indent=2)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, self._path)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def get(self) -> dict:
        with self._lock:
            return dict(self._settings)

    def update(self, **kwargs) -> dict:
        with self._lock:
            updated = dict(self._settings)
            for key in ("station1", "platform1", "station2", "platform2"):
                if key in kwargs and kwargs[key] is not None:
                    updated[key] = str(kwargs[key])

            for key in ("lat", "lon"):
                if key in kwargs and kwargs[key] is not None:
                    try:
                        updated[key] = float(kwargs[key])
                    except (TypeError, ValueError):
                        pass

            if "forecast_hours" in kwargs and kwargs["forecast_hours"] is not None:
                updated["forecast_hours"] = _parse_forecast_hours(kwargs["forecast_hours"])

            if "pages" in kwargs and kwargs["pages"] is not None:
                updated["pages"] = _parse_pages(kwargs["pages"], self._extra_modes())

            if "brightness" in kwargs and kwargs["brightness"] is not None:
                try:
                    updated["brightness"] = max(0, min(100, int(kwargs["brightness"])))
                except (TypeError, ValueError):
                    pass

            if "flip_180" in kwargs and kwargs["flip_180"] is not None:
                val = kwargs["flip_180"]
                if isinstance(val, str):
                    updated["flip_180"] = val.strip().lower() in ("1", "true", "yes", "on")
                else:
                    updated["flip_180"] = bool(val)

            self._write_atomic(updated)
            self._settings = updated
            print(f"Saved settings: {updated}")
            return dict(self._settings)
