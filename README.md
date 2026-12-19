# Raspberry Pi LED Departure Board

A 96×48 RGB LED matrix dashboard for Raspberry Pi displaying:
- Live **Tyne & Wear Metro** departures (2 station/platform pairs)
- **Clock & Date**
- **Messages** synced from `dash.rubenp.com` via MQTT
- **Hourly Weather Forecast** & **24-hour Weather Graph** (Open-Meteo)
- **Jam Jar Cinema** daily showtimes
- **Board Link QR code** for remote configuration

## Setup on Raspberry Pi

1. **Clone with submodules:**
   ```bash
   git clone --recurse-submodules <repo-url>
   cd departureBoard
   ```

2. **Build and install `rpi-rgb-led-matrix` Python bindings:**
   ```bash
   sudo apt update && sudo apt install -y python3-dev python3-venv cython3
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt

   cd rpi-rgb-led-matrix
   make build-python PYTHON=$(which python)
   sudo make install-python PYTHON=$(which python)
   cd ..
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   nano .env
   ```

4. **Run manually (requires root for `rpi-rgb-led-matrix` GPIO access):**
   ```bash
   sudo ./venv/bin/python main.py
   ```

5. **Install as a `systemd` service (auto-start on boot & auto-restart on crash):**
   Edit paths in `departure-board.service` if your repo is not in `/home/pi/departureBoard`, then:
   ```bash
   sudo cp departure-board.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable --now departure-board
   sudo journalctl -u departure-board -f
   ```

## Local Testing (Without Raspberry Pi Hardware)

Set `MOCK_DISPLAY=1` (and optionally `MOCK_DISPLAY_OUT=preview.png`) to test views on a laptop/desktop without `rgbmatrix` or `gpiozero`.
