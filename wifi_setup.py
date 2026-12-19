import os
import shutil
import subprocess
import threading
import qrcode
from flask import Flask, render_template, request

from config import BASE_DIR


def check_wifi(host: str = "8.8.8.8", timeout: int = 3) -> bool:
    """Return True if the Pi can reach the internet."""
    try:
        subprocess.check_call(
            ["ping", "-c", "1", "-W", str(timeout), host],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def _uses_network_manager() -> bool:
    return shutil.which("nmcli") is not None and (
        subprocess.call(
            ["systemctl", "is-active", "--quiet", "NetworkManager"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        == 0
    )


def create_access_point() -> None:
    """Start a local Wi-Fi setup access point without permanently disabling DHCP."""
    if _uses_network_manager():
        subprocess.call(
            ["sudo", "nmcli", "device", "wifi", "hotspot", "ifname", "wlan0", "ssid", "DepartureBoard-Setup"]
        )
        return

    subprocess.call(["sudo", "systemctl", "stop", "dhcpcd.service"])
    subprocess.call(["sudo", "systemctl", "start", "hostapd.service"])
    subprocess.call(["sudo", "systemctl", "start", "dnsmasq.service"])


def stop_access_point() -> None:
    """Stop the setup access point and restore normal Wi-Fi client services."""
    if _uses_network_manager():
        subprocess.call(["sudo", "nmcli", "connection", "down", "Hotspot"])
        return

    subprocess.call(["sudo", "systemctl", "stop", "hostapd.service"])
    subprocess.call(["sudo", "systemctl", "stop", "dnsmasq.service"])
    subprocess.call(["sudo", "systemctl", "start", "dhcpcd.service"])


def _validate_wifi_input(ssid: str, password: str) -> str | None:
    if not ssid or any(ord(c) < 32 or ord(c) == 127 for c in ssid):
        return "Invalid SSID: control characters or newlines are not allowed."
    if any(ord(c) < 32 or ord(c) == 127 for c in password):
        return "Invalid password: control characters or newlines are not allowed."
    if len(password) < 8 or len(password) > 63:
        return "WPA2 Wi-Fi passwords must be between 8 and 63 characters."
    return None


def set_wifi_credentials(ssid: str, password: str) -> None:
    """Safely save Wi-Fi credentials via nmcli or wpa_passphrase (no raw config injection)."""
    if _uses_network_manager():
        subprocess.check_call(["sudo", "nmcli", "dev", "wifi", "connect", ssid, "password", password])
        return

    wpa_block = subprocess.check_output(["wpa_passphrase", ssid, password], text=True)
    subprocess.run(
        ["sudo", "tee", "-a", "/etc/wpa_supplicant/wpa_supplicant.conf"],
        input=f"\n{wpa_block}\n",
        text=True,
        stdout=subprocess.DEVNULL,
        check=True,
    )


def _schedule_reboot(delay_seconds: float = 2.0) -> None:
    def _reboot():
        stop_access_point()
        subprocess.call(["sudo", "reboot"])

    timer = threading.Timer(delay_seconds, _reboot)
    timer.daemon = True
    timer.start()


def create_wifi_app() -> Flask:
    app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "templates"))

    @app.route("/", methods=["GET", "POST"])
    def setup_wifi():
        if request.method == "POST":
            ssid = request.form.get("ssid", "").strip()
            password = request.form.get("password", "")
            error = _validate_wifi_input(ssid, password)
            if error:
                return render_template("setup.html", error=error), 400

            try:
                set_wifi_credentials(ssid, password)
                _schedule_reboot(delay_seconds=2.0)
                return render_template(
                    "setup.html",
                    success="Wi-Fi credentials saved. The board is rebooting to connect...",
                )
            except Exception as exc:
                return render_template("setup.html", error=f"Failed to save credentials: {exc}"), 500

        return render_template("setup.html")

    return app


def display_qr_code(display, ap_ip: str, port: int = 5000) -> None:
    wifi_setup_url = f"http://{ap_ip}:{port}"
    qr = qrcode.make(wifi_setup_url)
    size = min(display.width, display.height)
    img = qr.resize((size, size)).convert("RGB")
    display.set_image(img)
    print(f"Displaying Wi-Fi setup QR code for {wifi_setup_url}")


def start_wifi_setup_portal(display, ap_ip: str, port: int = 5000) -> None:
    """Bring up the AP, display the setup QR code on the LED matrix, and serve the Flask portal."""
    create_access_point()
    display_qr_code(display, ap_ip=ap_ip, port=port)
    app = create_wifi_app()
    app.run(host="0.0.0.0", port=port)
