# Architecture

## Design Goals

- Clean-room rewrite for Raspberry Pi Zero 2 W
- Hardware-first interaction through OLED + physical controls
- Modular mode plugins that can be extended independently
- Graceful fallback behavior when optional hardware/tooling is missing

## Runtime Loop

`airstack/app.py` executes a deterministic loop:

1. Poll GPIO controls
2. Dispatch button events to active mode
3. Tick active mode logic
4. Process requested mode transitions
5. Render lines to OLED

This loop is intentionally simple and mode-agnostic.

## Core Components

- `AppContext` - dependency container shared by all modes
- `ModeManager` - registers/switches modes and routes events
- `Mode` base class - plugin contract for every mode
- `InputController` - joystick/button polling and debouncing
- `OledDisplay` - display abstraction (luma-backed with no-op fallback)
- `Buzzer` - alert output with cooldown controls
- `BleScannerService` - BLE discovery adapter (Bleak + stub fallback)
- `RemoteIdService` - monitor-mode Remote ID provider (`tshark` JSON capture/parser + fallback)
- `RemoteIdSpooferService` - monitor-mode synthetic beacon transmitter for lab simulations
- `SettingsMode` - OLED runtime configuration mode for universal wireless adapter selection
- `ExportService` - on-device CSV/JSON export writer for mode datasets
- `JsonStore` - simple persisted state/config snapshot helper
- `PwnagotchiMode` - managed external process mode (start on enter, terminate on exit)
- `airstack-splash.service` - one-shot OLED splash renderer that runs before `airstack.service`
- `plugin_loader` - dynamic plugin discovery/registration bridge for drop-in mode extensions

## Wireless Interface Source of Truth

- universal adapter key lives at `wireless.interface`
- installer seeds this value once; runtime changes are made from OLED `Settings`
- `scripts/setup_monitor_mode.sh` and monitor helper scripts resolve adapter from config when iface arg is omitted
- settings can apply interface immediately and optionally persist + restart/reboot

## Mode Transition Model

- Persistent selected mode lives in `/var/lib/airstack/mode.json`
- `HOME` button forces transition to `home` mode from any screen
- Mode changes are requested by writing `ctx.runtime["switch_to"]`
- Manager performs transition and calls `on_exit()` / `on_enter()`

## Extensibility Pattern

New functionality should usually be added as:

1. Service adapter in `services/` (external protocol/data source)
2. Mode implementation in `modes/` (UI + behavior)
3. Optional hardware adapter in `hardware/` (if new peripheral)

Keep mode logic independent from transport details by calling services through `AppContext`.

## Plugin Loading Model

- built-in modes are registered first
- plugin modules are discovered from configured search paths (`plugins.search_paths`)
- each plugin must expose `register(api)` and call `api.register_mode(...)`
- plugin-registered modes can appear in Home menu automatically
- plugin failures are isolated and do not stop core AirStack boot

