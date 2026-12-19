import json
import ssl
import threading
import paho.mqtt.client as mqtt

from config import AppConfig, CustomPagesStore, SettingsStore
from scene_renderer import SceneStore


class BoardMQTTClient:
    """Background MQTT client receiving settings, commands, manifest, and rendered scenes from VPS."""

    def __init__(
        self,
        config: AppConfig,
        settings_store: SettingsStore,
        scene_store: SceneStore,
        custom_pages_store: CustomPagesStore,
        update_event: threading.Event,
        on_command=None,
    ):
        self._config = config
        self._settings_store = settings_store
        self._scene_store = scene_store
        self._custom_pages_store = custom_pages_store
        self._update_event = update_event
        self._on_command = on_command
        self._connected_event = threading.Event()
        self._client = None

    def _on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            print("Connected to MQTT broker")
            client.subscribe(f"boards/{self._config.board_id}/#")
            client.subscribe("pages/manifest")
            self._connected_event.set()
            self._update_event.set()
        else:
            print(f"MQTT connection failed with result code {rc}")

    def _on_disconnect(self, client, userdata, rc):
        self._connected_event.clear()
        if rc != 0:
            print(f"Unexpected MQTT disconnect (rc={rc}); paho-mqtt will reconnect automatically.")

    def _on_message(self, client, userdata, msg):
        board_id = self._config.board_id

        if msg.topic == f"boards/{board_id}/scene":
            try:
                payload = json.loads(msg.payload.decode("utf-8"))
                updated_mode = self._scene_store.set_scene(payload)
                if updated_mode:
                    self._update_event.set()
            except Exception as exc:
                print(f"Failed to apply MQTT scene: {exc}")

        elif msg.topic == f"boards/{board_id}/settings":
            try:
                payload = json.loads(msg.payload.decode("utf-8"))
                self._settings_store.update(
                    station1=payload.get("station1"),
                    platform1=payload.get("platform1"),
                    station2=payload.get("station2"),
                    platform2=payload.get("platform2"),
                    lat=payload.get("lat"),
                    lon=payload.get("lon"),
                    forecast_hours=payload.get("forecast_hours"),
                    pages=payload.get("pages"),
                    brightness=payload.get("brightness"),
                    flip_180=payload.get("flip_180"),
                )
                self._update_event.set()
                print("Settings updated from MQTT")
            except Exception as exc:
                print(f"Failed to apply MQTT settings: {exc}")

        elif msg.topic == f"boards/{board_id}/command" and self._on_command:
            try:
                payload = json.loads(msg.payload.decode("utf-8"))
                self._on_command(payload)
            except Exception as exc:
                print(f"Failed to handle MQTT command: {exc}")

        elif msg.topic == "pages/manifest":
            try:
                payload = json.loads(msg.payload.decode("utf-8"))
                self._custom_pages_store.replace_manifest(payload)
                self._update_event.set()
            except Exception as exc:
                print(f"Failed to apply pages/manifest: {exc}")

    def start(self) -> None:
        client = mqtt.Client(
            client_id=self._config.board_id,
            callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
        )
        client.username_pw_set(self._config.mqtt_username, self._config.mqtt_password)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message

        tls_version = getattr(ssl, "PROTOCOL_TLS_CLIENT", ssl.PROTOCOL_TLSv1_2)
        client.tls_set(tls_version=tls_version)
        client.reconnect_delay_set(min_delay=2, max_delay=60)

        self._client = client
        try:
            client.connect_async(self._config.mqtt_broker, self._config.mqtt_port, 60)
            client.loop_start()
        except Exception as exc:
            print(f"MQTT startup error: {exc}")

    def wait_for_connection(self, timeout: float = 10.0) -> bool:
        return self._connected_event.wait(timeout=timeout)

    def publish_status(self, mode: str) -> None:
        if not self._client or not self._connected_event.is_set():
            return
        try:
            payload = json.dumps({"mode": mode})
            self._client.publish(f"board/{self._config.board_id}/status", payload)
        except Exception as exc:
            print(f"Failed to publish MQTT status: {exc}")

    def publish_frame(self, png_bytes: bytes) -> bool:
        if not self._client or not self._connected_event.is_set():
            return False
        try:
            info = self._client.publish(f"board/{self._config.board_id}/frame", payload=png_bytes, qos=0)
            return info.rc == mqtt.MQTT_ERR_SUCCESS
        except Exception as exc:
            print(f"Failed to publish MQTT frame: {exc}")
            return False
