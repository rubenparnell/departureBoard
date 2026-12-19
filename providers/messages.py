import threading
import time
import requests


class MessagesProvider:
    """Fetches and caches dashboard messages with thread-safe force-refresh support."""

    def __init__(self, dashboard_url: str, board_id: str, cache_ttl: int = 120, timeout: int = 5):
        self._url = f"{dashboard_url}/get_messages/{board_id}"
        self._cache_ttl = cache_ttl
        self._timeout = timeout
        self._lock = threading.Lock()
        self._cached_messages: list[dict] = []
        self._has_fetched = False
        self._last_fetch_time = 0.0
        self._force_refresh = False

    def request_refresh(self) -> None:
        with self._lock:
            self._force_refresh = True

    def get_messages(self) -> list[dict]:
        now = time.time()
        with self._lock:
            should_fetch = (
                (now - self._last_fetch_time) > self._cache_ttl
                or not self._has_fetched
                or self._force_refresh
            )
            cached = list(self._cached_messages)

        if not should_fetch:
            return cached

        print("Fetching messages from server...")
        try:
            response = requests.get(self._url, timeout=self._timeout)
            response.raise_for_status()
            messages_data = response.json().get("messages", [])
            if not isinstance(messages_data, list):
                messages_data = []
            with self._lock:
                self._cached_messages = messages_data
                self._last_fetch_time = now
                self._force_refresh = False
                self._has_fetched = True
            return list(messages_data)
        except Exception as exc:
            print(f"Error fetching messages: {exc}")
            return cached
