import os
import threading
import time
from io import BytesIO
import requests
from PIL import Image

from config import CustomPagesStore, SettingsStore, load_config, load_fonts
from display import create_display
from mqtt_client import BoardMQTTClient
from scene_renderer import SceneStore, render_primitive_scene_page
from views.common import render_loading
from wifi_setup import check_wifi, start_wifi_setup_portal

os.chdir(os.path.dirname(os.path.abspath(__file__)))


class DepartureBoardApp:
    """
    Lightweight, generic LED matrix client.
    All data fetching, scraping, and page logic runs centrally on the VPS and
    pushes compiled scenes to this board via MQTT (`boards/<board_id>/scene`).
    """

    def __init__(self):
        self.config = load_config()
        self.fonts = load_fonts()
        self.custom_pages_store = CustomPagesStore()
        self.settings_store = SettingsStore(extra_modes_fn=self.custom_pages_store.slugs)
        self.scene_store = SceneStore()
        self.display = create_display(mock=self.config.mock_display)

        self._mode_lock = threading.Lock()
        self._current_mode = 0
        self.update_event = threading.Event()

        self.mqtt_client = BoardMQTTClient(
            config=self.config,
            settings_store=self.settings_store,
            scene_store=self.scene_store,
            custom_pages_store=self.custom_pages_store,
            update_event=self.update_event,
            on_command=self.handle_remote_command,
        )

        self._last_frame_upload = 0.0
        self._frame_lock = threading.Lock()

        self.display.bind_button(self.cycle_mode)

    def get_active_pages(self) -> list[str]:
        available = self.custom_pages_store.slugs()
        configured = self.settings_store.get().get("pages") or []
        valid = [p for p in configured if p in available]
        return valid or self.custom_pages_store.ordered_default_slugs()

    def get_current_mode(self) -> str:
        pages = self.get_active_pages()
        with self._mode_lock:
            if self._current_mode >= len(pages):
                self._current_mode = 0
            return pages[self._current_mode]

    def cycle_mode(self) -> None:
        pages = self.get_active_pages()
        with self._mode_lock:
            self._current_mode = (self._current_mode + 1) % len(pages)
            mode_name = pages[self._current_mode]
        print(f"Switched to mode: {mode_name}")
        self.update_event.set()

    def prev_mode(self) -> None:
        pages = self.get_active_pages()
        with self._mode_lock:
            self._current_mode = (self._current_mode - 1) % len(pages)
            mode_name = pages[self._current_mode]
        print(f"Switched to mode: {mode_name}")
        self.update_event.set()

    def set_mode(self, mode: str) -> None:
        pages = self.get_active_pages()
        if mode not in pages:
            print(f"Ignoring set_mode for disabled/unknown mode: {mode!r}")
            return
        with self._mode_lock:
            self._current_mode = pages.index(mode)
        print(f"Switched to mode: {mode}")
        self.update_event.set()

    def handle_remote_command(self, payload: dict) -> None:
        action = payload.get("action")
        if action == "next":
            self.cycle_mode()
        elif action == "prev":
            self.prev_mode()
        elif action == "set_mode" and payload.get("mode"):
            self.set_mode(str(payload["mode"]))

    def _upload_live_primitive_frame(self, image: Image.Image, force: bool = False) -> None:
        """Keep the web Live Preview synced during local animations (clock / scrolling text)."""
        now = time.time()
        with self._frame_lock:
            if not force and (now - self._last_frame_upload) < 1.0:
                return
            self._last_frame_upload = now
        try:
            buf = BytesIO()
            image.convert("RGB").save(buf, format="PNG")
            self.mqtt_client.publish_frame(buf.getvalue())
        except Exception:
            pass

    def _set_panel_image(self, image: Image.Image, settings: dict) -> None:
        if settings.get("flip_180"):
            rot_op = getattr(getattr(Image, "Transpose", Image), "ROTATE_180")
            image = image.transpose(rot_op)
        self.display.set_image(image)

    @staticmethod
    def _effective_brightness(page_brightness: int, settings: dict) -> int:
        board_b = max(0, min(100, int(settings.get("brightness", 100))))
        page_b = max(0, min(100, int(page_brightness)))
        if board_b == 0 or page_b == 0:
            return 0
        return max(1, round(page_b * board_b / 100))

    def _fetch_scene_http_fallback(self, mode: str) -> None:
        url = f"{self.config.dashboard_url}/api/board/{self.config.board_id}/scene"
        try:
            res = requests.get(url, params={"mode": mode}, timeout=5)
            if res.ok:
                self.scene_store.set_scene(res.json())
                self.update_event.set()
        except Exception as exc:
            print(f"HTTP scene fallback failed for {mode}: {exc}")

    def show_board(self) -> None:
        scroll_offset = 0
        tick_counter = 0
        page_idx = 0
        previous_mode = None
        spinner_frame = 0
        waiting_since = 0.0
        http_fallback_requested = False

        while True:
            mode = self.get_current_mode()
            mode_changed = mode != previous_mode

            if mode_changed:
                self.mqtt_client.publish_status(mode)
                previous_mode = mode
                scroll_offset = 0
                tick_counter = 0
                page_idx = 0
                spinner_frame = 0
                waiting_since = time.time()
                http_fallback_requested = False

            w, h = self.display.width, self.display.height
            settings = self.settings_store.get()
            page_meta = self.custom_pages_store.get_by_slug(mode) or {}
            if page_meta.get("screen_off") or int(settings.get("brightness", 100)) == 0:
                self.display.clear()
                self.display.led_off()
                self.update_event.wait()
                self.update_event.clear()
                continue

            scene, frames = self.scene_store.get_scene(mode)

            # While waiting for the VPS to push this page's scene, show spinner
            if scene is None:
                self.display.brightness = self._effective_brightness(100, settings)
                self.display.led_on()
                elapsed = time.time() - waiting_since
                if elapsed >= 0.15:
                    short_label = str(page_meta.get("label", mode))[:10]
                    spinner = render_loading(w, h, self.fonts, label=f"Loading {short_label}...", frame=spinner_frame)
                    self._set_panel_image(spinner, settings)
                    spinner_frame += 1
                if elapsed >= 1.5 and not http_fallback_requested:
                    http_fallback_requested = True
                    threading.Thread(target=self._fetch_scene_http_fallback, args=(mode,), daemon=True).start()
                if self.update_event.wait(0.09):
                    self.update_event.clear()
                continue

            kind = scene.get("kind")
            if kind == "off":
                self.display.clear()
                self.display.led_off()
                self.update_event.wait()
                self.update_event.clear()
                continue

            raw_page_b = int(scene.get("brightness", page_meta.get("brightness", 100)))
            self.display.brightness = self._effective_brightness(raw_page_b, settings)
            self.display.led_on()

            if kind == "frames" and frames:
                current_frame = frames[page_idx % len(frames)]
                self._set_panel_image(current_frame, settings)
                page_idx = (page_idx + 1) % len(frames)
                wait_time = float(scene.get("interval", 15.0))

            elif kind == "primitives":
                pages = scene.get("pages") or [[]]
                active_elements = pages[page_idx % len(pages)]
                img = render_primitive_scene_page(w, h, self.fonts, active_elements, scroll_offset=scroll_offset)
                self._set_panel_image(img, settings)
                self._upload_live_primitive_frame(img, force=mode_changed)

                scroll_offset += 1
                tick_counter += 1
                page_ticks = int(scene.get("page_ticks", 0))
                if page_ticks > 0 and tick_counter >= page_ticks:
                    tick_counter = 0
                    page_idx = (page_idx + 1) % len(pages)
                wait_time = float(scene.get("tick", 1.0))

            else:
                wait_time = 5.0

            if self.update_event.wait(wait_time):
                self.update_event.clear()

    def _fetch_initial_manifest(self) -> None:
        url = f"{self.config.dashboard_url}/api/pages/manifest"
        try:
            res = requests.get(url, timeout=5)
            res.raise_for_status()
            self.custom_pages_store.replace_manifest(res.json())
        except Exception as exc:
            print(f"Could not fetch initial pages manifest (using local cache/defaults): {exc}")

    def run(self) -> None:
        if not self.config.mock_display and not check_wifi():
            print("No Wi-Fi detected. Starting Wi-Fi setup portal...")
            start_wifi_setup_portal(self.display, ap_ip=self.config.ap_ip)
            return

        print("Wi-Fi connected.")
        self._fetch_initial_manifest()

        self.mqtt_client.start()
        if self.mqtt_client.wait_for_connection(timeout=10):
            print("MQTT connected.")
        else:
            print("MQTT connection timed out; starting display anyway and reconnecting in background.")

        self.show_board()


if __name__ == "__main__":
    app = DepartureBoardApp()
    app.run()
