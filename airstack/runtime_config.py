from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def get_wireless_interface(config: dict[str, Any], default: str = "wlan1") -> str:
    wireless = config.get("wireless", {})
    iface = str(wireless.get("interface", "")).strip()
    if iface:
        return iface

    dronewatch = config.get("modes", {}).get("dronewatch", {})
    iface = str(dronewatch.get("capture_interface", "")).strip()
    if iface:
        return iface

    spoofer = config.get("modes", {}).get("remote_id_spoofer", {})
    iface = str(spoofer.get("interface", "")).strip()
    if iface:
        return iface

    return default


def set_wireless_interface(config: dict[str, Any], interface: str) -> None:
    iface = interface.strip()
    if not iface:
        return

    config.setdefault("wireless", {})
    config["wireless"]["interface"] = iface

    config.setdefault("modes", {})
    config["modes"].setdefault("dronewatch", {})
    config["modes"]["dronewatch"]["capture_interface"] = iface
    config["modes"].setdefault("remote_id_spoofer", {})
    config["modes"]["remote_id_spoofer"]["interface"] = iface


def save_config(path: Path, config: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    tmp.replace(path)


def write_pwnagotchi_dropin(path: Path, interface: str, mon_start_cmd: str, mon_stop_cmd: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "[main]\n"
        f'iface = "{interface}"\n'
        f'mon_start_cmd = "{mon_start_cmd}"\n'
        f'mon_stop_cmd = "{mon_stop_cmd}"\n'
        "no_restart = true\n"
    )
    path.write_text(content, encoding="utf-8")
