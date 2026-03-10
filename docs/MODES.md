# Modes and Interaction

## Common Controls

- `UP/DOWN` - navigate lists/options
- `SELECT` (`joystick press` or `KEY1`) - confirm/select
- `BACK` (`LEFT` or `KEY3`) - return to Home mode
- `HOME` (`KEY2`) - immediate return to Home mode

## Home

Purpose:

- select active mode
- open settings menu

Behavior:

- mode selection persists to `mode.json`
- selection immediately switches mode

## Settings

Purpose:

- configure universal runtime options from OLED controls

Behavior:

- choose wireless adapter using `LEFT/RIGHT` on the interface row
- toggle buzzer on/off
- show live adapter state (`monitor` expected for Remote-ID capture/spoof)
- show `!` warning marker when selected adapter is not in monitor mode
- `Apply Runtime` updates active DroneWatch/Spoofer interface immediately
- `Save+Restart` persists `/etc/airstack/config.yaml` and restarts `airstack.service`
- `Save+Reboot` persists config and reboots the Pi

## Tracker

Purpose:

- scan BLE advertisements and alert on watchlist matches

Matching methods:

- full MAC match
- MAC prefix (OUI) match
- BLE name substring match

Display fields:

- total hits
- last matching device and RSSI
- export status on last CSV/JSON write

Export:

- press `SELECT` (or `RIGHT`) to write current detections to `/var/lib/airstack/exports/`

## ProxTrack

Purpose:

- choose one BLE target and track proximity by RSSI

Behavior:

- browse recent scan results
- lock target with SELECT
- beep cadence accelerates as signal gets stronger

## FlockSquawk

Purpose:

- detect surveillance-related BLE signatures using configurable heuristics

Matching methods:

- OUI prefix set
- device name patterns
- BLE manufacturer IDs

Display fields:

- unique match count
- last matching MAC
- reason for latest match
- export status on last CSV/JSON write

Export:

- press `SELECT` (or `RIGHT`) to write current detections to `/var/lib/airstack/exports/`

## DroneWatch

Purpose:

- provide passive drone/Remote ID detection mode entry point

Current state:

- uses live `tshark` monitor-mode capture when available
- ingests and maps OpenDroneID/dissector fields into tracked drone state
- optional stub fallback remains configurable for non-capture environments

## Remote-ID Spoofer

Purpose:

- broadcast synthetic Remote-ID style vendor beacon traffic for lab simulation/testing

Behavior:

- `SELECT` starts/stops packet transmission
- sends repeating monitor-mode beacon frames with dynamic telemetry payload
- exits cleanly to menu on `BACK`/`HOME`

## Pwnagotchi

Purpose:

- run Pwnagotchi as a selectable app from the AirStack menu

Behavior:

- entering mode launches configured `pwnagotchi` command
- while running, Pwnagotchi owns the OLED display
- leaving mode (`BACK` or `HOME`) terminates Pwnagotchi process group and returns to menu
- if launch fails, AirStack status is shown on OLED

## Raspyjack Wireless

Purpose:

- run bundled wireless recon utilities from AirStack OLED UI

Behavior:

- includes deauth detector, wardrive scanner, wifi analyzer, dns leaker, and nmap-based discovery tools
- monitor-mode tools require monitor-capable interface selected in Settings

## Raspyjack LAN

Purpose:

- run ethernet/LAN recon utilities for boards with wired networking

Behavior:

- uses `eth0`-targeted host/service discovery and dns sniff helper workflows

