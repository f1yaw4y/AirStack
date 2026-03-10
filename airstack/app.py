from __future__ import annotations

import argparse
import time
from pathlib import Path

from airstack.app_context import AppContext
from airstack.config import load_config
from airstack.framework.manager import ModeManager
from airstack.hardware.buzzer import Buzzer
from airstack.hardware.input import InputController
from airstack.hardware.oled import OledDisplay
from airstack.modes.detector import TrackerMode
from airstack.modes.flockyou import FlockSquawkMode
from airstack.modes.foxhunter import ProxTrackMode
from airstack.modes.home import HomeMode
from airstack.modes.raspyjack_lan import RaspyjackLanMode
from airstack.modes.pwnagotchi import PwnagotchiMode
from airstack.modes.reports import ReportsMode
from airstack.modes.raspyjack_wireless import RaspyjackWirelessMode
from airstack.modes.raspyjack_tool import RaspyjackToolMode
from airstack.modes.remoteid_spoofer import RemoteIdSpooferMode
from airstack.modes.settings import SettingsMode
from airstack.modes.skyspy import DroneWatchMode
from airstack.plugin_loader import load_plugins
from airstack.runtime_config import get_wireless_interface
from airstack.services.ble import BleScannerService
from airstack.services.exporter import ExportService
from airstack.services.rid_spoofer import RemoteIdSpooferService
from airstack.services.remoteid import RemoteIdService
from airstack.state import JsonStore


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AirStack firmware stack")
    parser.add_argument("--config", type=Path, default=Path("config/local.yaml"))
    parser.add_argument("--defaults", type=Path, default=Path("config/default.yaml"))
    return parser


def create_context(config: dict) -> AppContext:
    app_cfg = config["app"]
    data_dir = Path(app_cfg["data_dir"])
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        # Dev fallback when not running as root.
        data_dir = Path(".airstack-data")
        data_dir.mkdir(parents=True, exist_ok=True)
    mode_store = JsonStore(data_dir / app_cfg["mode_file"], default={"mode": config["modes"]["default"]})
    state_store = JsonStore(data_dir / app_cfg["state_file"], default={})
    exporter = ExportService(data_dir / "exports")
    display = OledDisplay.from_config(config["hardware"]["oled"])
    buzzer = Buzzer.from_gpio(int(config["hardware"]["buzzer_gpio"]))
    ble = BleScannerService()
    rid_cfg = config["modes"].get("dronewatch", {})
    wireless_iface = get_wireless_interface(config, default="wlan1")
    remoteid = RemoteIdService(
        interface=str(rid_cfg.get("capture_interface", wireless_iface)),
        parser=rid_cfg.get("parser", "tshark"),
        poll_duration_s=float(rid_cfg.get("poll_duration_s", 2.0)),
        stale_after_s=float(rid_cfg.get("stale_after_s", 20.0)),
        allow_stub=bool(rid_cfg.get("enable_stub_when_unavailable", True)),
    )
    rid_spoof_cfg = config["modes"].get("remote_id_spoofer", {})
    rid_spoofer = RemoteIdSpooferService(
        interface=str(rid_spoof_cfg.get("interface", wireless_iface)),
        interval_s=float(rid_spoof_cfg.get("interval_s", 0.15)),
    )
    return AppContext(
        config=config,
        display=display,
        buzzer=buzzer,
        ble=ble,
        remoteid=remoteid,
        rid_spoofer=rid_spoofer,
        exporter=exporter,
        mode_store=mode_store,
        state_store=state_store,
    )


def create_manager(ctx: AppContext, root_dir: Path) -> ModeManager:
    manager = ModeManager()
    manager.register("home", lambda: HomeMode(ctx))
    manager.register("tracker", lambda: TrackerMode(ctx))
    manager.register("proxtrack", lambda: ProxTrackMode(ctx))
    manager.register("flocksquawk", lambda: FlockSquawkMode(ctx))
    manager.register("dronewatch", lambda: DroneWatchMode(ctx))
    manager.register("remote-id-spoofer", lambda: RemoteIdSpooferMode(ctx))
    manager.register("pwnagotchi", lambda: PwnagotchiMode(ctx))
    manager.register("reports", lambda: ReportsMode(ctx))
    manager.register("rj-wireless", lambda: RaspyjackWirelessMode(ctx))
    manager.register("rj-lan", lambda: RaspyjackLanMode(ctx))
    manager.register("rjw-quick", lambda: RaspyjackToolMode(ctx, "quick_wifi_connect", "Quick WiFi Connect", "wireless"))
    manager.register("rjw-deauth", lambda: RaspyjackToolMode(ctx, "deauth_detect", "Deauth Detect", "wireless"))
    manager.register("rjw-wardrive", lambda: RaspyjackToolMode(ctx, "wardrive_scan", "Wardrive Scan", "wireless"))
    manager.register("rjw-analyzer", lambda: RaspyjackToolMode(ctx, "wifi_analyzer", "WiFi Analyzer", "wireless"))
    manager.register("rjw-dns", lambda: RaspyjackToolMode(ctx, "dns_leaker", "DNS Leaker", "wireless"))
    manager.register("rjw-scout", lambda: RaspyjackToolMode(ctx, "device_scout", "Device Scout", "wireless"))
    manager.register("rjw-cam", lambda: RaspyjackToolMode(ctx, "cam_finder", "Cam Finder", "wireless"))
    manager.register("rjw-nmap", lambda: RaspyjackToolMode(ctx, "nmap_scan", "Nmap Sweep", "wireless"))
    manager.register("rjw-auto", lambda: RaspyjackToolMode(ctx, "auto_nmap_scan", "Auto Nmap Scan", "wireless"))
    manager.register("rjw-smb", lambda: RaspyjackToolMode(ctx, "smb_probe", "SMB Probe", "wireless"))
    manager.register("rjl-scout", lambda: RaspyjackToolMode(ctx, "device_scout", "LAN Device Scout", "lan"))
    manager.register("rjl-nmap", lambda: RaspyjackToolMode(ctx, "nmap_scan", "LAN Nmap Sweep", "lan"))
    manager.register("rjl-auto", lambda: RaspyjackToolMode(ctx, "auto_nmap_scan", "LAN Service Scan", "lan"))
    manager.register("rjl-smb", lambda: RaspyjackToolMode(ctx, "smb_probe", "LAN SMB Probe", "lan"))
    manager.register("rjl-cam", lambda: RaspyjackToolMode(ctx, "cam_finder", "LAN Cam Finder", "lan"))
    manager.register("rjl-dns", lambda: RaspyjackToolMode(ctx, "dns_leaker", "LAN DNS Leaker", "lan"))
    manager.register("settings", lambda: SettingsMode(ctx))
    plugin_home_items, plugin_statuses = load_plugins(ctx=ctx, manager=manager, root_dir=root_dir)
    if plugin_home_items:
        ctx.runtime["plugin_home_items"] = plugin_home_items
    ctx.runtime["plugin_statuses"] = [s.__dict__ for s in plugin_statuses]
    for status in plugin_statuses:
        state = "loaded" if status.loaded else "skipped"
        detail = f" ({status.message})" if status.message else ""
        print(f"[plugins] {status.plugin_id}: {state}{detail}")
    return manager


def run() -> None:
    args = build_arg_parser().parse_args()
    config = load_config(default_path=args.defaults, user_path=args.config)
    ctx = create_context(config)
    root_dir = Path(__file__).resolve().parents[1]
    ctx.runtime["config_path"] = str(args.config)
    ctx.runtime["monitor_setup_script"] = str(root_dir / "scripts" / "setup_monitor_mode.sh")
    ctx.runtime["pwnagotchi_dropin_file"] = "/etc/pwnagotchi/conf.d/airstack.toml"
    ctx.runtime["pwnagotchi_monstart_bin"] = "/usr/local/bin/airstack-monstart"
    ctx.runtime["pwnagotchi_monstop_bin"] = "/usr/local/bin/airstack-monstop"
    controls = InputController(config["hardware"]["controls"])
    manager = create_manager(ctx, root_dir=root_dir)

    start_mode = ctx.mode_store.load().get("mode", "home")
    if start_mode not in manager.mode_ids:
        start_mode = "home"
    manager.switch(start_mode)

    tick_hz = max(int(config["app"].get("tick_hz", 8)), 1)
    tick_s = 1.0 / tick_hz

    try:
        while True:
            for event in controls.poll():
                switch_target = manager.dispatch(event)
                if switch_target:
                    ctx.runtime["switch_to"] = switch_target

            manager.tick()
            pending = ctx.runtime.pop("switch_to", None)
            if pending:
                manager.switch(pending)
                ctx.mode_store.save({"mode": pending})
                ctx.buzzer.beep(duration_s=0.02)
            if manager.current_mode_id == "pwnagotchi" and getattr(manager.current, "proc", None) is not None:
                if manager.current.proc.poll() is None and manager.current.uses_external_display:
                    time.sleep(tick_s)
                    continue
            if not manager.uses_external_display:
                ctx.display.draw_lines(manager.render())
            time.sleep(tick_s)
    finally:
        ctx.rid_spoofer.stop()
        ctx.buzzer.cleanup()


if __name__ == "__main__":
    run()

