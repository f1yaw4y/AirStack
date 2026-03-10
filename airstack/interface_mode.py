from __future__ import annotations

import subprocess


def _base_iface(interface: str) -> str:
    iface = interface.strip()
    if iface.endswith("mon") and len(iface) > 3:
        return iface[:-3]
    return iface or "wlan0"


def interface_mode_state(interface: str) -> str:
    base = _base_iface(interface)

    def read_iface_type(name: str) -> str | None:
        try:
            proc = subprocess.run(
                ["/usr/sbin/iw", "dev", name, "info"],
                capture_output=True,
                text=True,
                check=False,
                timeout=2,
            )
        except Exception:
            return None
        if proc.returncode != 0:
            return None
        for raw_line in proc.stdout.splitlines():
            line = raw_line.strip()
            if line.startswith("type "):
                return line.split(" ", 1)[1]
        return "up"

    state = read_iface_type(base)
    mon = f"{base}mon"
    mon_state = read_iface_type(mon) if mon != base else None
    if mon_state == "monitor":
        return "monitor"
    if state:
        return state
    return "missing"


def stop_conflicting_wireless_services(base_iface: str) -> None:
    for cmd in (
        ["/usr/bin/pkill", "-f", "pwnagotchi-launcher"],
        ["/usr/bin/pkill", "-f", "/usr/bin/pwnagotchi"],
        ["/usr/bin/pkill", "-f", "python.*pwnagotchi"],
        ["/usr/bin/pkill", "-f", "pwngrid"],
        ["/usr/bin/pkill", "-f", "/usr/bin/bettercap"],
    ):
        try:
            subprocess.run(cmd, check=False, timeout=2)
        except Exception:
            pass

    for unit in ("bettercap.service", "pwngrid-peer.service", "pwnagotchi.service"):
        try:
            subprocess.run(["systemctl", "stop", unit], check=False, timeout=6)
        except Exception:
            pass


def _prepare_mode_switch(base_iface: str, enabling_monitor: bool) -> None:
    stop_conflicting_wireless_services(base_iface)
    if enabling_monitor:
        for unit in (
            f"wpa_supplicant@{base_iface}.service",
            "wpa_supplicant.service",
            "NetworkManager.service",
            "dhcpcd.service",
        ):
            try:
                subprocess.run(["systemctl", "stop", unit], check=False, timeout=6)
            except Exception:
                pass


def _restart_managed_services() -> None:
    for unit in ("wpa_supplicant.service", "dhcpcd.service", "NetworkManager.service"):
        try:
            active = subprocess.run(
                ["systemctl", "is-active", "--quiet", unit],
                check=False,
                timeout=3,
            )
            if active.returncode == 0:
                subprocess.run(["systemctl", "restart", unit], check=False, timeout=8)
        except Exception:
            pass


def switch_interface_mode(interface: str, target_mode: str) -> tuple[bool, str]:
    base = _base_iface(interface)
    target = target_mode.strip().lower()
    if target not in {"managed", "monitor"}:
        return False, "Invalid target mode"

    state = interface_mode_state(base)
    if target == "monitor" and state == "monitor":
        return True, "Mode: monitor"
    if target == "managed" and state != "monitor":
        return True, f"Mode: {state}"

    _prepare_mode_switch(base_iface=base, enabling_monitor=(target == "monitor"))
    cmd = ["/usr/local/bin/airstack-monstart", base] if target == "monitor" else ["/usr/local/bin/airstack-monstop", base]
    try:
        proc = subprocess.run(cmd, check=False, timeout=25, capture_output=True, text=True)
    except Exception:
        return False, "Monitor toggle failed"

    new_state = interface_mode_state(base)
    if target == "monitor":
        if proc.returncode == 0 and new_state == "monitor":
            return True, "Mode: monitor"
        return False, "Monitor not ready"

    if proc.returncode == 0 and new_state != "monitor":
        _restart_managed_services()
        return True, f"Mode: {new_state}"
    return False, "Managed mode failed"
