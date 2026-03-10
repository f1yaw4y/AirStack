from __future__ import annotations

import subprocess
import time

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.runtime_config import get_wireless_interface


class HomeMode(Mode):
    mode_id = "home"
    title = "Home"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        plugin_items = self._load_plugin_items()
        self._menus: dict[str, list[tuple[str, str, str]]] = {
            "main": [
                ("mode", "pwnagotchi", "Pwnagotchi"),
                ("submenu", "rjwireless", "Raspyjack Wireless"),
                ("submenu", "rjlan", "Raspyjack LAN"),
                ("submenu", "trackers", "Trackers"),
                ("submenu", "spoof", "Spoof"),
                ("mode", "reports", "Reports"),
                ("mode", "settings", "Settings"),
            ],
            "trackers": [
                ("mode", "flocksquawk", "FlockSquawk"),
                ("mode", "proxtrack", "ProxTrack"),
                ("mode", "tracker", "Tracker"),
                ("mode", "dronewatch", "DroneWatch"),
            ],
            "spoof": [
                ("mode", "remote-id-spoofer", "Remote-ID Spoofer"),
            ],
            "rjwireless": [
                ("mode", "rjw-quick", "Quick WiFi Connect"),
                ("mode", "rjw-deauth", "Deauth Detect"),
                ("mode", "rjw-wardrive", "Wardrive Scan"),
                ("mode", "rjw-analyzer", "WiFi Analyzer"),
                ("mode", "rjw-dns", "DNS Leaker"),
                ("mode", "rjw-scout", "Device Scout"),
                ("mode", "rjw-cam", "Cam Finder"),
                ("mode", "rjw-nmap", "Nmap Sweep"),
                ("mode", "rjw-auto", "Auto Nmap Scan"),
                ("mode", "rjw-smb", "SMB Probe"),
            ],
            "rjlan": [
                ("mode", "rjl-scout", "LAN Device Scout"),
                ("mode", "rjl-nmap", "LAN Nmap Sweep"),
                ("mode", "rjl-auto", "LAN Service Scan"),
                ("mode", "rjl-smb", "LAN SMB Probe"),
                ("mode", "rjl-cam", "LAN Cam Finder"),
                ("mode", "rjl-dns", "LAN DNS Leaker"),
            ],
        }
        for mode_id, label in plugin_items:
            self._menus["main"].append(("mode", mode_id, label))

        self._menu_stack: list[str] = ["main"]
        self._indices: dict[str, int] = {key: 0 for key in self._menus}
        self._scroll: dict[str, int] = {key: 0 for key in self._menus}
        self._last_ip_check = 0.0
        self._cached_ip = "--"

    def on_event(self, event: ButtonEvent) -> None:
        menu_key = self._menu_stack[-1]
        items = self._menus.get(menu_key, [])
        if not items:
            return
        idx = self._indices.get(menu_key, 0)

        if event.action == ButtonAction.UP:
            idx = (idx - 1) % len(items)
            self._indices[menu_key] = idx
            self._sync_scroll(menu_key, idx)
        elif event.action == ButtonAction.DOWN:
            idx = (idx + 1) % len(items)
            self._indices[menu_key] = idx
            self._sync_scroll(menu_key, idx)
        elif event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            if len(self._menu_stack) > 1:
                self._menu_stack.pop()
        elif event.action in {ButtonAction.SELECT, ButtonAction.RIGHT}:
            kind, target, _label = items[idx]
            if kind == "submenu":
                if target in self._menus:
                    self._menu_stack.append(target)
                    self._sync_scroll(target, self._indices.get(target, 0))
                return
            self.ctx.mode_store.save({"mode": target})
            self.ctx.runtime["switch_to"] = target

    def tick(self) -> None:
        pass


    def _get_ip_line(self) -> str:
        now = time.time()
        if now - self._last_ip_check < 5.0:
            return f"IP: {self._cached_ip}"
        self._last_ip_check = now
        iface = get_wireless_interface(self.ctx.config, default="wlan0")
        try:
            proc = subprocess.run(["ip", "-o", "-4", "addr", "show", iface], capture_output=True, text=True, check=False, timeout=2)
        except Exception:
            proc = None
        ip_addr = "--"
        if proc and proc.returncode == 0:
            parts = proc.stdout.strip().split()
            for idx, part in enumerate(parts):
                if part == "inet" and idx + 1 < len(parts):
                    ip_addr = parts[idx + 1].split("/")[0]
                    break
        self._cached_ip = ip_addr
        return f"IP: {ip_addr}"

    def _load_plugin_items(self) -> list[tuple[str, str]]:
        raw = self.ctx.runtime.get("plugin_home_items", [])
        if not isinstance(raw, list):
            return []
        out: list[tuple[str, str]] = []
        seen: set[str] = set()
        for item in raw:
            if not isinstance(item, (tuple, list)) or len(item) != 2:
                continue
            mode_id = str(item[0]).strip()
            label = str(item[1]).strip() or mode_id
            if not mode_id or mode_id in seen:
                continue
            seen.add(mode_id)
            out.append((mode_id, label))
        return out

    def _sync_scroll(self, menu_key: str, idx: int) -> None:
        visible = 3
        start = self._scroll.get(menu_key, 0)
        if idx < start:
            start = idx
        elif idx >= start + visible:
            start = idx - visible + 1
        self._scroll[menu_key] = max(start, 0)

    def render(self) -> list[str]:
        menu_key = self._menu_stack[-1]
        items = self._menus.get(menu_key, [])
        idx = self._indices.get(menu_key, 0)
        start = self._scroll.get(menu_key, 0)
        titles = {
            "main": "Menu",
            "trackers": "Trackers",
            "spoof": "Spoof",
            "rjwireless": "RJ Wireless",
            "rjlan": "RJ LAN",
        }
        title = titles.get(menu_key, menu_key.capitalize())

        lines = [
            f"{{C}}{title}",
            "{HR}",
            self._get_ip_line() if self.ctx.config.get("ui", {}).get("show_ip", False) else "",
        ]
        for row in range(3):
            item_idx = start + row
            if item_idx >= len(items):
                lines.append("")
                continue
            kind, _target, label = items[item_idx]
            suffix = " >" if kind == "submenu" else ""
            prefix = ">" if item_idx == idx else " "
            lines.append(f"{prefix}{label}{suffix}"[:24])
        return lines

