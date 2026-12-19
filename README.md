# Raspberry Pi LED Departure Board

A 96×48 RGB LED matrix dashboard for Raspberry Pi displaying:

- Live **Tyne & Wear Metro** departures (2 station/platform pairs)
- **Clock & Date**
- **Messages** synced from `dash.rubenp.com` via MQTT
- **Hourly Weather Forecast** & **24-hour Weather Graph** (Open-Meteo)
- **Jam Jar Cinema** daily showtimes
- **Board Link QR code** for remote configuration

---

## 1. Flash the SD Card (Raspberry Pi Zero 2 W)

1. Download and open **Raspberry Pi Imager**.
2. Choose **Device**: `Raspberry Pi Zero 2 W`.
3. Choose **OS**: `Raspberry Pi OS (other)` → **`Raspberry Pi OS Lite (64-bit)`** (headless Debian Bookworm — recommended for the Zero 2 W's 512 MB RAM and clean LED refresh timing).
4. Choose **Storage**: your microSD card.
5. Click **Next** → **Edit Settings** (OS Customisation) and configure:
   - **Hostname**: e.g. `departureboard` (so you can connect via `departureboard.local`)
   - **Username & Password**: e.g. `pi` (note `departure-board.service` assumes `/home/pi/departureBoard`; adjust if using a different username)
   - **Wi-Fi**: your network SSID, password, and country code
   - **Services** tab: **Enable SSH** (using password or your public SSH key)
6. Flash the SD card, insert it into the Pi, and power it on.

---

## 2. Connect to the Pi

Wait ~1–2 minutes after powering on for the first boot to finish, then from your computer's terminal run:

```bash
ssh pi@departureboard.local
```

*(Replace `pi` and `departureboard` with the username and hostname you set in Raspberry Pi Imager. Type `yes` if prompted to accept the host fingerprint, then enter your password.)*

If `.local` (mDNS) doesn't resolve on your network:

- Check your router's connected devices page for the Pi's IP address, or scan your subnet from your computer (e.g. `nmap -sn 192.168.1.0/24`), then connect with:
  ```bash
  ssh pi@<PI_IP_ADDRESS>
  ```

---

## 3. Setup on the Raspberry Pi

1. **Install system packages:**

   ```bash
   sudo apt update && sudo apt install -y git python3-dev python3-venv cython3 build-essential dnsmasq
   ```

   *(Note: `dnsmasq` is needed on Bookworm if you want the offline Wi-Fi setup hotspot fallback to hand out IPs.)*
2. **Clone with submodules:**

   ```bash
   git clone --recurse-submodules https://github.com/rubenparnell/departureBoard
   cd departureBoard
   ```
3. **Create a virtual environment, install Python deps, and build `rpi-rgb-led-matrix`:**

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt

   cd rpi-rgb-led-matrix
   make build-python PYTHON=$(which python)
   sudo make install-python PYTHON=$(which python)
   cd ..
   ```
4. **Configure environment variables:**

   ```bash
   cp .env.example .env
   nano .env
   ```
5. **Run manually (requires root for `rpi-rgb-led-matrix` GPIO access):**

   ```bash
   sudo ./venv/bin/python main.py
   ```
6. **Install as a `systemd` service (auto-start on boot & auto-restart on crash):**
   Edit paths in `departure-board.service` if your repo is not in `/home/pi/departureBoard`, then:

   ```bash
   sudo cp departure-board.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now departure-board
   sudo journalctl -u departure-board -f
   ```

---

## Local Testing (Without Raspberry Pi Hardware)

Set `MOCK_DISPLAY=1` (and optionally `MOCK_DISPLAY_OUT=preview.png`) to test views on a laptop/desktop without `rgbmatrix` or `gpiozero`:

```bash
MOCK_DISPLAY=1 MOCK_DISPLAY_OUT=preview.png ./venv/bin/python main.py
```
