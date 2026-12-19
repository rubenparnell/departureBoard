import os
import threading
import time
from io import BytesIO
import requests
from PIL import Image

from config import CustomPagesStore, MODES, SettingsStore, load_config, load_fonts
from display import create_display
from mqtt_client import BoardMQTTClient
from providers.messages import MessagesProvider
from providers.metro import MetroProvider
from providers.weather import WeatherProvider
from views.clock import render_clock
from views.common import render_loading
from views.dynamic import DynamicView
from views.films import FilmsView
from views.link import render_link
from views.messages import render_messages
from views.metro import render_metro
from views.weather import WeatherViews
from wifi_setup import check_wifi, start_wifi_setup_portal

os.chdir(os.path.dirname(os.path.abspath(__file__)))


class DepartureBoardApp:
    def __init__(self):
        self.config = load_config()
        self.fonts = load_fonts()
        self.custom_pages_store = CustomPagesStore()
        self.settings_store = SettingsStore(extra_modes_fn=self.custom_pages_store.slugs)
        self.display = create_display(mock=self.config.mock_display)

        self._mode_lock = threading.Lock()
        self._current_mode = 0
        self.update_event = threading.Event()

        self.metro_provider = MetroProvider()
        self.weather_provider = WeatherProvider()
        self.messages_provider = MessagesProvider(
            dashboard_url=self.config.dashboard_url,
            board_id=self.config.board_id,
        )

        self.weather_views = WeatherViews(self.weather_provider)
        self.films_view = FilmsView()
        self.dynamic_view = DynamicView()

        self.mqtt_client = BoardMQTTClient(
            config=self.config,
            settings_store=self.settings_store,
            messages_provider=self.messages_provider,
            update_event=self.update_event,
            on_command=self.handle_remote_command,
            custom_pages_store=self.custom_pages_store,
        )

        self._last_frame_upload = 0.0
        self._frame_upload_in_flight = False
        self._frame_lock = threading.Lock()
        self._frame_url = f"{self.config.dashboard_url}/api/board/{self.config.board_id}/frame"

        self.display.bind_button(self.cycle_mode)

    def get_active_pages(self) -> list[str]:
        pages = self.settings_store.get().get("pages") or MODES
        return pages if pages else list(MODES)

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

    def _upload_frame_async(self, image: Image.Image, force: bool = False) -> None:
        now = time.time()
        with self._frame_lock:
            if self._frame_upload_in_flight:
                return
            if not force and (now - self._last_frame_upload) < 0.75:
                return
            self._frame_upload_in_flight = True
            self._last_frame_upload = now

        try:
            buf = BytesIO()
            image.convert("RGB").save(buf, format="PNG")
            png_bytes = buf.getvalue()
        except Exception as exc:
            print(f"Failed to encode preview frame: {exc}")
            with self._frame_lock:
                self._frame_upload_in_flight = False
            return

        # Fast path: publish directly over the existing persistent MQTT TLS connection
        if self.mqtt_client.publish_frame(png_bytes):
            with self._frame_lock:
                self._frame_upload_in_flight = False
            return

        # Fallback: HTTP POST only if MQTT is unavailable and BOARD_API_KEY is configured
        if not self.config.board_api_key:
            with self._frame_lock:
                self._frame_upload_in_flight = False
            return

        def worker():
            try:
                requests.post(
                    self._frame_url,
                    data=png_bytes,
                    headers={
                        "Content-Type": "image/png",
                        "X-API-Key": self.config.board_api_key,
                    },
                    timeout=3,
                )
            except Exception as exc:
                print(f"Preview frame HTTP fallback failed: {exc}")
            finally:
                with self._frame_lock:
                    self._frame_upload_in_flight = False

        threading.Thread(target=worker, daemon=True).start()

    def _present_image(self, image: Image.Image, force_upload: bool = False) -> None:
        self.display.set_image(image)
        self._upload_frame_async(image, force=force_upload)

    def _render_with_spinner(self, mode: str, render_fn, label: str = "Loading...", grace_seconds: float = 0.2):
        """
        Run a potentially blocking render_fn in a worker thread. If it takes longer
        than grace_seconds, animate a loading spinner on the matrix until it finishes
        or the user switches modes.
        """
        done = threading.Event()
        result: dict = {"value": None, "error": None}

        def worker():
            try:
                result["value"] = render_fn()
            except Exception as exc:
                result["error"] = exc
            finally:
                done.set()

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        # Fast/cached renders finish within grace_seconds without flashing a spinner
        if done.wait(timeout=grace_seconds):
            if result["error"]:
                print(f"Render error in {mode}: {result['error']}")
                return None, False
            return result["value"], True

        w, h = self.display.width, self.display.height
        frame = 0
        while not done.is_set():
            if self.get_current_mode() != mode:
                return None, False
            spinner = render_loading(w, h, self.fonts, label=label, frame=frame)
            self._present_image(spinner)
            frame += 1
            done.wait(timeout=0.09)

        if self.get_current_mode() != mode:
            return None, False
        if result["error"]:
            print(f"Render error in {mode}: {result['error']}")
            return None, False
        return result["value"], True

    def show_board(self) -> None:
        scroll_offset = 0
        page_counter = 0
        page = 0
        previous_mode = None

        while True:
            self.display.brightness = 100
            mode = self.get_current_mode()
            mode_changed = mode != previous_mode

            if mode_changed:
                self.mqtt_client.publish_status(mode)
                previous_mode = mode
                scroll_offset = 0
                page_counter = 0
                page = 0

            settings = self.settings_store.get()
            w, h = self.display.width, self.display.height
            wait_time = 30.0

            if mode == "metro":
                self.display.led_on()
                if mode_changed:
                    image, ok = self._render_with_spinner(
                        mode,
                        lambda: render_metro(w, h, self.fonts, settings, self.metro_provider),
                        label="Loading metro...",
                    )
                    if not ok:
                        continue
                else:
                    image = render_metro(w, h, self.fonts, settings, self.metro_provider)
                if image is not None:
                    self._present_image(image, force_upload=mode_changed)
                wait_time = 30.0

            elif mode == "weather":
                self.display.led_on()
                if mode_changed:
                    image, ok = self._render_with_spinner(
                        mode,
                        lambda: self.weather_views.render_forecast(w, h, self.fonts, settings),
                        label="Loading weather...",
                    )
                    if not ok:
                        continue
                else:
                    image = self.weather_views.render_forecast(w, h, self.fonts, settings)
                if image is not None:
                    self._present_image(image, force_upload=mode_changed)
                wait_time = 30.0

            elif mode == "weather_graph":
                self.display.led_on()
                if mode_changed:
                    image, ok = self._render_with_spinner(
                        mode,
                        lambda: self.weather_views.render_graph(w, h, self.fonts, settings),
                        label="Loading graph...",
                    )
                    if not ok:
                        continue
                else:
                    image = self.weather_views.render_graph(w, h, self.fonts, settings)
                if image is not None:
                    self._present_image(image, force_upload=mode_changed)
                wait_time = 30.0

            elif mode == "films":
                self.display.led_on()
                if mode_changed:
                    image, ok = self._render_with_spinner(
                        mode,
                        lambda: self.films_view.render(w, h, self.fonts, scroll_offset=scroll_offset, page=page),
                        label="Loading films...",
                    )
                    if not ok:
                        continue
                else:
                    image = self.films_view.render(w, h, self.fonts, scroll_offset=scroll_offset, page=page)
                if image is not None:
                    self._present_image(image, force_upload=mode_changed)

                scroll_offset += 1
                page_counter += 1
                if page_counter >= 400:
                    page_counter = 0
                    page += 1
                wait_time = 0.08

            elif mode == "link":
                self.display.brightness = 75
                self.display.led_on()
                image = render_link(w, h, self.fonts, self.config.dashboard_url, self.config.board_id)
                if image is not None:
                    self._present_image(image, force_upload=mode_changed)
                self.update_event.wait()
                self.update_event.clear()
                continue

            elif mode == "messages":
                self.display.brightness = 100
                self.display.led_on()
                if mode_changed:
                    rendered, ok = self._render_with_spinner(
                        mode,
                        lambda: render_messages(w, h, self.fonts, self.messages_provider, page=page),
                        label="Loading msgs...",
                    )
                    if not ok or rendered is None:
                        continue
                    image, has_more = rendered
                else:
                    image, has_more = render_messages(w, h, self.fonts, self.messages_provider, page=page)
                if image is not None:
                    self._present_image(image, force_upload=mode_changed)

                page_counter += 1
                if page_counter >= 1:
                    page_counter = 0
                    page = page + 1 if has_more else 0
                wait_time = 15.0

            elif mode == "clock":
                self.display.brightness = 80
                self.display.led_on()
                image = render_clock(w, h, self.fonts)
                if image is not None:
                    self._present_image(image, force_upload=mode_changed)
                wait_time = 1.0

            elif mode == "off":
                self.display.clear()
                self.display.led_off()
                self._upload_frame_async(Image.new("RGB", (w, h), (0, 0, 0)), force=mode_changed)
                self.update_event.wait()
                self.update_event.clear()
                continue

            else:
                # Admin-created custom JSON page blueprint
                custom_page = self.custom_pages_store.get_by_slug(mode)
                self.display.led_on()
                if mode_changed:
                    image, ok = self._render_with_spinner(
                        mode,
                        lambda: self.dynamic_view.render(
                            w, h, self.fonts, custom_page, settings, self.config.board_id
                        ),
                        label="Loading page...",
                    )
                    if not ok:
                        continue
                else:
                    image = self.dynamic_view.render(
                        w, h, self.fonts, custom_page, settings, self.config.board_id
                    )
                if image is not None:
                    self._present_image(image, force_upload=mode_changed)
                wait_time = float((custom_page or {}).get("refresh_seconds", 60))

            if self.update_event.wait(wait_time):
                self.update_event.clear()

    def _fetch_initial_manifest(self) -> None:
        url = f"{self.config.dashboard_url}/api/pages/manifest"
        try:
            res = requests.get(url, timeout=5)
            res.raise_for_status()
            self.custom_pages_store.replace_manifest(res.json())
        except Exception as exc:
            print(f"Could not fetch initial pages manifest (using local cache): {exc}")

    def run(self) -> None:
        if not self.config.mock_display and not check_wifi():
            print("No Wi-Fi detected. Starting Wi-Fi setup portal...")
            start_wifi_setup_portal(self.display, ap_ip=self.config.ap_ip)
            return

        print("Wi-Fi connected.")
        self.metro_provider.fetch_stations()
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
