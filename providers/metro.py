import time
import requests

TOKEN_URL = "https://ken.nebulalabs.cc/realtime/token/"
TOKEN_TTL = 240  # safer than 300
NEXUS_BASE = "https://metro-rti.nexus.org.uk"


class MetroProvider:
    """Fetches Tyne & Wear Metro station names and live departures."""

    def __init__(self, timeout: int = 5):
        self._timeout = timeout
        self._token_cache = None
        self._token_time = 0.0
        self._stations: dict[str, str] = {}
        self._last_stations_attempt = 0.0

    def _get_token(self):
        now = time.time()
        if self._token_cache and (now - self._token_time) < TOKEN_TTL:
            return self._token_cache

        try:
            res = requests.get(TOKEN_URL, timeout=self._timeout)
            res.raise_for_status()
            try:
                token = res.json().get("token")
            except Exception:
                token = res.text.strip()

            if token:
                self._token_cache = token
                self._token_time = now
            else:
                print("WARNING: empty Metro token received")
            return self._token_cache
        except Exception as exc:
            print(f"Token fetch failed: {exc}")
            return self._token_cache

    def _safe_get(self, url: str, headers: dict):
        try:
            res = requests.get(url, headers=headers, timeout=self._timeout)
            res.raise_for_status()
            try:
                return res.json()
            except Exception:
                print("Metro API returned non-JSON response:", res.text[:200])
                return None
        except Exception as exc:
            print(f"Metro API request failed ({url}): {exc}")
            return None

    def _auth_headers(self, token: str) -> dict:
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Origin": NEXUS_BASE,
            "Referer": f"{NEXUS_BASE}/",
        }

    def fetch_stations(self) -> dict[str, str]:
        self._last_stations_attempt = time.time()
        token = self._get_token()
        if not token:
            print("No token available to fetch stations")
            return self._stations

        data = self._safe_get(f"{NEXUS_BASE}/api/stations", headers=self._auth_headers(token))
        if isinstance(data, dict) and data:
            self._stations = data
        else:
            print("Stations API returned empty or invalid data")
        return self._stations

    def convert_station_code(self, code: str) -> str:
        # Lazy-retry if initial startup fetch failed (throttled to once every 60s)
        if not self._stations and (time.time() - self._last_stations_attempt) > 60:
            self.fetch_stations()
        return self._stations.get(code, code or "Unknown")

    def get_trains(self, station: str, platform: str) -> list[dict]:
        token = self._get_token()
        if not token:
            print("No token available for get_trains")
            return []

        data = self._safe_get(
            f"{NEXUS_BASE}/api/times/{station}/{platform}",
            headers=self._auth_headers(token),
        )
        if not isinstance(data, list):
            return []
        return data[:2]
