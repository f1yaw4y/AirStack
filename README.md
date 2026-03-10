# AirStack (Raspberry Pi Edition)


- mode-driven wireless detection workflows
- physical menu UX with joystick/buttons
- buzzer status and alert feedback
- modular mode system for future expansion

## What This Build Targets

- **Host:** Raspberry Pi Zero 2 W
- **UI:** Waveshare 1.3" OLED HAT (128x64)
- **Controls:** Joystick + Keys (`up/down/left/right/select/home/back`)
- **Runtime:** Python service managed by `systemd`

## Implemented Modes

- `home` - mode launcher and status landing page
- `tracker` - BLE watchlist monitor (MAC/OUI/name heuristics)
- `proxtrack` - BLE target lock + RSSI proximity feedback
- `flocksquawk` - BLE surveillance-heuristic detector (name/OUI/manufacturer matching)
- `dronewatch` - monitor-mode Remote ID capture via `tshark` parser backend
- `remote-id-spoofer` - monitor-mode lab simulator for Remote-ID style beacon traffic
- `pwnagotchi` - managed launcher for local Pwnagotchi runtime
- `rj-wireless` - Raspyjack-inspired wireless recon utilities
- `rj-lan` - Raspyjack-inspired LAN recon utilities (ethernet-focused)
- `settings` - OLED configuration menu (adapter, monitor toggle, buzzer, show-ip, save/restart/reboot)

## Drop-In Plugins

- AirStack can auto-load plugin modes from `/etc/airstack/plugins`
- Plugins register their own modes and can add menu items in Home
- Built-in modes remain available even if a plugin fails to load
- Full guide: `docs/PLUGINS.md`

## Boot Splash Screen

- Source image lives at `assets/boot-logo.png`
- Installer copies it to `/etc/airstack/boot-splash.png`
- `airstack-splash.service` renders it to OLED before `airstack.service` starts
- Splash preprocessing converts dark logo elements (including blue wing) into monochrome OLED pixels

## Controls (Default Mapping)

Default BCM GPIO mapping is in `config/default.yaml` and can be overridden in `/etc/airstack/config.yaml`.

- `UP` -> joystick up
- `DOWN` -> joystick down
- `LEFT` -> back
- `RIGHT` or joystick press -> select/confirm
- `KEY1` -> select
- `KEY2` -> info/reports
- `KEY3` -> back

Mode-specific shortcuts:

- `tracker` -> `SELECT/RIGHT` exports current matches to CSV + JSON
- `flocksquawk` -> `SELECT/RIGHT` exports current matches to CSV + JSON
- `pwnagotchi` -> `BACK`/`HOME` exits mode (kill/leave behavior depends on current mode implementation)

## Installation (Recommended)

From inside the `AirStack` directory:

```bash
sudo ./install.sh
# or specify initial wireless interface seed:
sudo ./install.sh wlan1
```

The script will:

1. Install required OS packages (`python3`, `venv`, `i2c-tools`, `bluez`, `tshark`, `iw`, `nmap`)
2. Enable I2C (best effort)
3. Create virtualenv at `.venv`
4. Install Python deps from `requirements.txt`
5. Install local `pwnagotchi-noai` into the same venv when present
6. Seed `wireless.interface` and mode interface keys in `/etc/airstack/config.yaml`
7. Write dynamic monitor helper scripts that read interface from config at runtime
8. Configure monitor mode immediately
9. Install `airstack-splash.service` and `airstack.service` units
10. Enable/start splash service
11. Enable and start `airstack.service`
12. Validate monitor mode and AirStack service health

If `../pwnagotchi-noai` exists, installer copies it to `/opt/pwnagotchi-noai` and installs it into `.venv`.
Installer configures Pwnagotchi drop-in config automatically.
`bettercap.service` is intentionally disabled by default and managed by Pwnagotchi mode as needed.

## One-Command Bootstrap

For "flash base image then install AirStack" workflow:

```bash
curl -fsSL https://raw.githubusercontent.com/your-org/AirStack/main/scripts/bootstrap_install.sh -o /tmp/airstack-bootstrap.sh
sudo REPO_URL=https://github.com/your-org/AirStack.git bash /tmp/airstack-bootstrap.sh wlan0mon
```

`REPO_URL`, `REPO_REF`, and destination path can be customized via env vars in `scripts/bootstrap_install.sh`.

Check status:

```bash
systemctl status airstack.service --no-pager
journalctl -u airstack.service -f
```

## Manual Run (Development)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m airstack --defaults config/default.yaml --config config/local.yaml
```

If no HAT is attached, display/input fall back gracefully; BLE can run with stub scanner data.

## Configuration

- Defaults: `config/default.yaml`
- System override: `/etc/airstack/config.yaml`
- Runtime state: `/var/lib/airstack/`

Key sections:

- `hardware.oled` - panel driver and I2C parameters
- `hardware.controls` - button GPIO map/debounce
- `hardware.buzzer_gpio` - buzzer output pin
- `modes.tracker` - watchlists and scan interval
- `modes.proxtrack` - RSSI thresholds and scan interval
- `modes.flocksquawk` - BLE heuristics
- `modes.dronewatch` - Remote ID capture backend settings
- `modes.remote_id_spoofer` - Remote-ID Spoofer telemetry profile and TX interface
- `wireless.interface` - universal adapter used by capture/spoofer unless overridden
- `modes.pwnagotchi` - launch command and working directory
- `plugins.*` - plugin loader behavior, search paths, and per-plugin config
- `app.report_retention` - max number of saved LAN scan reports to keep (default `100`, `0` disables pruning)

You can also change `wireless.interface` from OLED via `Home -> Settings`.
`Settings` shows live adapter state (`monitor` is expected for capture/spoof workflows).

## Mode Setup Guide

This section summarizes practical setup for each included mode.

- `tracker`
  - Configure watch targets in `modes.tracker.watch_oui`, `watch_names`, `watch_macs`.
  - Use for passive BLE discovery and watchlist alerts.

- `proxtrack` (requested details)
  - Purpose: choose one BLE target and track relative proximity by RSSI.
  - Config keys:
    - `modes.proxtrack.scan_interval_s` (lower = faster refresh, more CPU)
    - `modes.proxtrack.rssi_close`
    - `modes.proxtrack.rssi_far`
  - Typical tuning:
    - start with `rssi_close: -55`, `rssi_far: -85`
    - for noisy spaces, move both lower (for example `-60/-90`)
  - Usage:
    - enter mode, select a discovered device, monitor RSSI trend while moving.

- `flocksquawk`
  - Configure heuristic sets in `modes.flocksquawk.name_patterns`, `oui_prefixes`, `manufacturer_ids`.
  - Use for passive BLE signature triage.

- `dronewatch`
  - Requires monitor-capable interface selected in Settings.
  - Key config: `modes.dronewatch.capture_interface`, `parser`, `poll_duration_s`.

- `remote-id-spoofer`
  - Lab-only simulation mode.
  - Key config: `modes.remote_id_spoofer.interface`, `ssid`, `uas_id`, telemetry fields.

- `pwnagotchi`
  - Requires local pwnagotchi install and working monitor interface.
  - Key config: `modes.pwnagotchi.launch_command`, `workdir`, `stop_timeout_s`.
  - AirStack can start/stop related runtime services while this mode runs.

- `rj-wireless`
  - Wireless recon tools (no web UI required):
    - deauth detector, wardrive scanner, wifi analyzer, dns leaker, device scout, cam finder, nmap scans.
  - For monitor-mode tools, use `Settings -> Toggle Monitor` first.

- `rj-lan`
  - Ethernet/LAN recon tools for boards with ethernet expansion.
  - Uses `eth0` tooling path for host discovery and service probing.

Exports are written to:

- `/var/lib/airstack/exports/`

## Wiring Notes (Waveshare 1.3" OLED HAT)

The HAT is designed to sit on a 40-pin header. If you are using jumper wiring, verify:

- I2C lines (`SDA`, `SCL`)
- 3.3V and GND
- button/joystick pins match the configured BCM mapping

Pin mappings can vary by board revision; if controls seem wrong, update `/etc/airstack/config.yaml`.

## DroneWatch Monitor-Mode Setup

Monitor mode is configured automatically by `install.sh` and reapplied on every service start.

## Splash Customization

Replace `assets/boot-logo.png`, then rerun:

```bash
sudo ./install.sh
```

or manually copy and restart splash service:

```bash
sudo cp assets/boot-logo.png /etc/airstack/boot-splash.png
sudo systemctl restart airstack-splash.service
```

## Project Structure

```text
AirStack/
  airstack/
    app.py                 # main loop and mode dispatch
    app_context.py         # shared runtime context
    framework/             # mode abstraction + manager
    hardware/              # OLED, GPIO input, buzzer adapters
    services/              # BLE scanner and Remote ID service layer
    modes/                 # mode plugins
  config/default.yaml      # baseline configuration
  install.sh               # system installer and service setup
```

## Add a New Mode (Modular Extension)

1. Create a new file in `airstack/modes/`, subclassing `Mode`.
2. Implement:
   - `mode_id`
   - `tick()`
   - `render()`
   - optional `on_enter()`, `on_exit()`, `on_event()`
3. Register it in `create_manager()` in `airstack/app.py`.
4. Add its config block in `config/default.yaml`.
5. Add it to the home menu items in `modes/home.py`.

## Notes on Legal/Clean-Room Scope

- This codebase is authored from scratch for Raspberry Pi and OLED HAT control.
- Behavior-level concepts were used (mode-driven wireless tooling), not direct code reuse.

## Publishing Strategy

Recommended release model:

- publish source repository as the primary release artifact
- provide flash-and-install flow (base image + AirStack installer)
- optionally publish a full convenience image with checksums and explicit third-party notices

Release helpers:

- `scripts/create_source_release.sh` - source tarball + SHA256 checksum (excludes `alt-software/`)
- `docs/PUBLISHING_CHECKLIST.md` - pre-release checklist

## Open Source Credits

AirStack builds on ideas and integration from open source security tooling. Credit to:

- Raspyjack payload ecosystem (wireless and LAN tooling inspiration): https://github.com/7h30th3r0n3/Raspyjack/tree/main/payloads
- Pwnagotchi project/releases used for runtime integration and compatibility targeting: https://github.com/jayofelony/pwnagotchi/releases

Additional acknowledgement:

- oui-spy concept lineage: https://github.com/colonelpanichacks/oui-spy

## Publishing and License Safety

If you plan to publish this project, follow these rules:

- Keep `tracker`, `proxtrack`, `dronewatch`, and `remote-id-spoofer` as clean-room implementations (AirStack versions are standalone Python code under `airstack/modes` and do not import oui-spy source files).
- Do not copy code from repositories that have no explicit license grant.
- Before publishing, remove or do not distribute unlicensed third-party source snapshots.
  - Specifically review `alt-software/oui-spy-unified-blue-master` because no license file is present there.
- Keep third-party licensed components (for example Raspyjack and jayofelony/pwnagotchi material) under their original licenses with attribution.
- Add your own top-level project license before release.

## Safety and Compliance

Wireless capture and BLE scanning laws differ by region. Use responsibly, only where legal, and only for defensive/security-research purposes.

