# Installation Guide

## 1) Prepare Raspberry Pi OS

Recommended:

- Raspberry Pi OS Lite (Bookworm or newer)
- SSH enabled
- Updated firmware and packages

```bash
sudo apt update && sudo apt full-upgrade -y
sudo reboot
```

## 2) Hardware

- Raspberry Pi Zero 2 W
- Waveshare 1.3" OLED HAT (128x64)
- Optional piezo buzzer on configured GPIO
- Optional second WiFi adapter for monitor-mode experiments

## 3) Install AirStack

From project `AirStack/` directory:

```bash
sudo ./install.sh
# Optional: pass initial wireless interface seed explicitly
sudo ./install.sh wlan1
```

For automatic Pwnagotchi mode setup, keep source at either:

- `../pwnagotchi-noai`, or
- `./alt-software/pwnagotchi-noai`

before running installer.
`install.sh` prepares pwnagotchi configs and keeps `bettercap.service` disabled by default until Pwnagotchi mode needs it.

## 4) Verify Peripheral Access

Check I2C:

```bash
sudo i2cdetect -y 1
```

You should typically see `0x3c` for OLED.

Check service:

```bash
systemctl status airstack.service --no-pager
```

`install.sh` automatically sets monitor mode/startup automation and seeds `wireless.interface`.
After install, you can change adapters from the OLED `Settings` mode.
The installer also enables `airstack-splash.service` to show a boot splash image on OLED before AirStack starts.
Installer creates `/etc/airstack/plugins` for drop-in plugin folders.

## 5) First Boot Behavior

- last selected mode auto-loads
- `HOME` key jumps back to menu
- `BACK/LEFT` returns to menu from active modes

## 6) Customize Config

Edit:

```bash
sudo nano /etc/airstack/config.yaml
sudo systemctl restart airstack.service
```

Useful adjustments:

- button pin mapping for your HAT revision
- `wireless.interface` (universal adapter used by DroneWatch/Spoofer)
- BLE watchlists and scan intervals
- DroneWatch parser interface settings
- DroneWatch monitor capture interface
- Remote-ID Spoofer profile and interface
- Pwnagotchi launch command and workdir

## Troubleshooting

- **No display output**: verify OLED type (`sh1106` vs `ssd1306`) and I2C address.
- **Splash not visible on boot**: check `systemctl status airstack-splash.service --no-pager` and ensure `/etc/airstack/boot-splash.png` exists.
- **Buttons not responding**: confirm BCM numbering and active-low setting.
- **BLE scan empty**: ensure Bluetooth is up (`bluetoothctl show`), and run as root/service.
- **DroneWatch not detecting drones**: confirm monitor mode with `iw dev <iface> info`, verify `wireless.interface` in `/etc/airstack/config.yaml`, or check `Settings -> State` on OLED.
- **Remote-ID Spoofer start failed**: ensure monitor interface is valid and Python `scapy` installed in `.venv`.
- **Pwnagotchi mode launch failed**: verify `pwnagotchi-noai` exists in workspace during install, then rerun `sudo ./install.sh` and check `modes.pwnagotchi.launch_command`.

## Source Release Helper

To build a publishable source bundle (excluding `alt-software/`):

```bash
./scripts/create_source_release.sh
```

Artifacts are written to `release/` with a companion `.sha256` checksum file.

