from __future__ import annotations

import subprocess
import time
from pathlib import Path

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.runtime_config import get_wireless_interface, save_config, set_wireless_interface, write_pwnagotchi_dropin


class SettingsMode(Mode):
    mode_id = "settings"
    title = "Settings"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self._rows = ["Wireless Adapter", "Toggle Monitor", "Buzzer", "Show IP", "Apply Runtime", "Save+Restart", "Save+Reboot"]
        self._row_idx = 0
        self._message = "Adjust settings"
        self._message_until = 0.0
        self.interfaces = self._discover_interfaces()
        self.selected_iface = get_wireless_interface(ctx.config, default="wlan0mon")
        if self.selected_iface == "wlan0" and "wlan0mon" in self.interfaces:
            # Prefer the monitor-capable interface when it already exists.
            self.selected_iface = "wlan0mon"
        if self.selected_iface not in self.interfaces:
            self.interfaces.insert(0, self.selected_iface)
        self._iface_idx = self.interfaces.index(self.selected_iface)

    def on_event(self, event: ButtonEvent) -> None:
        if event.action == ButtonAction.BACK:
            self.ctx.runtime["switch_to"] = "home"
            return
        if event.action == ButtonAction.UP:
            self._row_idx = (self._row_idx - 1) % len(self._rows)
            return
        if event.action == ButtonAction.DOWN:
            self._row_idx = (self._row_idx + 1) % len(self._rows)
            return
        if event.action == ButtonAction.LEFT and self._row_idx != 0:
            self.ctx.runtime["switch_to"] = "home"
            return
        if event.action in {ButtonAction.LEFT, ButtonAction.RIGHT} and self._row_idx == 0:
            direction = -1 if event.action == ButtonAction.LEFT else 1
            self._iface_idx = (self._iface_idx + direction) % len(self.interfaces)
            self.selected_iface = self.interfaces[self._iface_idx]
            self._message = f"Iface {self.selected_iface}"
            return
        if event.action not in {ButtonAction.SELECT, ButtonAction.RIGHT}:
            return
        if self._row_idx == 0:
            self._iface_idx = (self._iface_idx + 1) % len(self.interfaces)
            self.selected_iface = self.interfaces[self._iface_idx]
            self._message = f"Iface {self.selected_iface}"
            return
        if self._row_idx == 1:
            self._toggle_monitor_mode()
        elif self._row_idx == 2:
            self._toggle_buzzer()
        elif self._row_idx == 3:
            self._toggle_show_ip()
        elif self._row_idx == 4:
            self._apply_runtime()
        elif self._row_idx == 5:
            self._save_and_restart()
        elif self._row_idx == 6:
            self._save_and_reboot()

    def tick(self) -> None:
        pass

    def render(self) -> list[str]:
        mode_state = self._interface_mode_state(self.selected_iface)
        monitor_hint = "OK" if mode_state == "monitor" else "!"
        msg = self._message
        if time.time() > self._message_until and self._message not in {"Adjust settings", ""}:
            msg = ""
        rows = list(self._rows)
        rows[2] = f"Buzzer: {'ON' if self.ctx.buzzer.enabled else 'OFF'}"
        rows[3] = "Show IP: ON" if self._show_ip_enabled() else "Show IP: OFF"
        lines = [
            "MODE: SETTINGS",
            f"Iface: {self.selected_iface[:16]}",
            f"State: {mode_state} {monitor_hint}",
            f"> {rows[self._row_idx]}",
            msg[:24],
        ]
        if self.show_hints():
            lines.insert(4, "UP/DN row L/R iface")
        return lines

    def _discover_interfaces(self) -> list[str]:
        interfaces: list[str] = []
        net_dir = Path("/sys/class/net")
        if net_dir.exists():
            for iface_dir in sorted(net_dir.iterdir()):
                name = iface_dir.name
                if (iface_dir / "wireless").exists() or name.endswith("mon"):
                    interfaces.append(iface_dir.name)
        if not interfaces:
            interfaces = ["wlan0", "wlan0mon", "wlan1"]
        return interfaces

    def _interface_mode_state(self, iface: str) -> str:
        base_iface = iface[:-3] if iface.endswith("mon") and len(iface) > 3 else iface

        def read_iface_type(name: str) -> str | None:
            try:
                proc = subprocess.run(["/usr/sbin/iw", "dev", name, "info"], capture_output=True, text=True, check=False, timeout=2)
            except Exception:
                return None
            if proc.returncode != 0:
                return None
            for raw_line in proc.stdout.splitlines():
                line = raw_line.strip()
                if line.startswith("type "):
                    return line.split(" ", 1)[1]
            return "up"

        state = read_iface_type(base_iface)
        mon_iface = f"{base_iface}mon"
        mon_state = read_iface_type(mon_iface) if mon_iface != base_iface else None
        if mon_state == "monitor":
            return "monitor"
        if state:
            return state
        try:
            proc = subprocess.run(["/sbin/ip", "link", "show", base_iface], capture_output=True, text=True, check=False, timeout=2)
        except Exception:
            proc = None
        if proc and proc.returncode == 0:
            text = proc.stdout
            if "state UP" in text:
                return "up"
            if "state DOWN" in text:
                return "down"
            return "unknown"
        return "missing"

    def _is_default_route(self, iface: str) -> bool:
        try:
            proc = subprocess.run(["ip", "route", "show", "default"], capture_output=True, text=True, check=False, timeout=2)
        except Exception:
            return False
        if proc.returncode != 0:
            return False
        return f"dev {iface}" in proc.stdout


    def _show_ip_enabled(self) -> bool:
        ui = self.ctx.config.get("ui", {})
        return bool(ui.get("show_ip", False))

    def _toggle_show_ip(self) -> None:
        ui = self.ctx.config.setdefault("ui", {})
        ui["show_ip"] = not self._show_ip_enabled()
        state = "ON" if self._show_ip_enabled() else "OFF"
        self._message = f"Show IP: {state}"

    def _toggle_buzzer(self) -> None:
        self.ctx.buzzer.enabled = not self.ctx.buzzer.enabled
        state = "ON" if self.ctx.buzzer.enabled else "OFF"
        self._message = f"Buzzer: {state}"
        if self.ctx.buzzer.enabled:
            self.ctx.buzzer.beep(duration_s=0.03)

    def _apply_runtime(self) -> None:
        set_wireless_interface(self.ctx.config, self.selected_iface)
        self.ctx.remoteid.interface = self.selected_iface
        was_running = bool(self.ctx.rid_spoofer.running)
        self.ctx.rid_spoofer.stop()
        self.ctx.rid_spoofer.interface = self.selected_iface
        if was_running:
            self.ctx.rid_spoofer.start()
        script_path = str(self.ctx.runtime.get("monitor_setup_script", ""))
        if script_path:
            try:
                base_iface = self.selected_iface[:-3] if self.selected_iface.endswith("mon") and len(self.selected_iface) > 3 else self.selected_iface
                subprocess.run(["/bin/bash", script_path, base_iface], check=False, timeout=12)
            except Exception:
                self._message = "Iface set, mon fail"
                return
        self._update_pwnagotchi_dropin()
        self._message = f"Applied {self.selected_iface}"

    def _toggle_monitor_mode(self) -> None:
        base_iface = self.selected_iface[:-3] if self.selected_iface.endswith("mon") and len(self.selected_iface) > 3 else self.selected_iface
        state = self._interface_mode_state(base_iface)
        enabling_monitor = state != "monitor"
        try:
            self._prepare_mode_switch(base_iface=base_iface, enabling_monitor=enabling_monitor)
            if state == "monitor":
                cmd = ["/usr/local/bin/airstack-monstop", base_iface]
            else:
                cmd = ["/usr/local/bin/airstack-monstart", base_iface]
            proc = subprocess.run(cmd, check=False, timeout=12, capture_output=True, text=True)
            err = proc.stderr.strip() if proc.stderr else ""
            new_state = self._interface_mode_state(base_iface)
            if proc.returncode == 0 and new_state != state:
                # Ignore transient stderr noise when the recovery path succeeds.
                self._restart_mode_services(new_state)
                self._message = f"Mode: {new_state}"
            elif proc.returncode != 0:
                self._message = f"Error rc={proc.returncode}"
            elif new_state == state:
                self._message = f"Mode unchanged: {new_state}"
            else:
                # If state changed but command surfaced stderr, still prefer final state.
                self._restart_mode_services(new_state)
                self._message = f"Mode: {new_state}"
        except Exception:
            self._message = "Monitor toggle failed"
        self._message_until = time.time() + 4.0

    def _prepare_mode_switch(self, base_iface: str, enabling_monitor: bool) -> None:
        # Stop known wireless consumers that can keep the interface busy.
        for cmd in (
            ["/usr/bin/pkill", "-f", "pwnagotchi-launcher"],
            ["/usr/bin/pkill", "-f", "/usr/bin/pwnagotchi"],
            ["/usr/bin/pkill", "-f", "python.*pwnagotchi"],
            ["/usr/bin/pkill", "-f", "/usr/bin/bettercap"],
        ):
            try:
                subprocess.run(cmd, check=False, timeout=2)
            except Exception:
                pass
        for unit in ("bettercap.service",):
            try:
                subprocess.run(["systemctl", "stop", unit], check=False, timeout=5)
            except Exception:
                pass
        # Releasing the managed interface from networking daemons is required
        # on some kernels/drivers before monitor mode can be enabled.
        if enabling_monitor:
            iface_units = (
                f"wpa_supplicant@{base_iface}.service",
                "wpa_supplicant.service",
                "NetworkManager.service",
                "dhcpcd.service",
            )
            for unit in iface_units:
                try:
                    subprocess.run(["systemctl", "stop", unit], check=False, timeout=6)
                except Exception:
                    pass

    def _restart_mode_services(self, mode_state: str) -> None:
        # When switching back to managed mode, restart common network managers
        # so DHCP/connectivity recovers automatically.
        if mode_state != "managed":
            return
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

    def _save_and_restart(self) -> None:
        self._apply_runtime()
        self._save_config()
        self._message = "Restarting service"
        try:
            subprocess.run(["systemctl", "restart", "airstack.service"], check=False, timeout=15)
        except Exception:
            self._message = "Restart failed"

    def _save_and_reboot(self) -> None:
        self._apply_runtime()
        self._save_config()
        self._message = "Rebooting"
        try:
            subprocess.run(["reboot"], check=False, timeout=5)
        except Exception:
            self._message = "Reboot failed"

    def _save_config(self) -> None:
        cfg_path = Path(str(self.ctx.runtime.get("config_path", "/etc/airstack/config.yaml")))
        save_config(cfg_path, self.ctx.config)

    def _update_pwnagotchi_dropin(self) -> None:
        dropin_path = Path(str(self.ctx.runtime.get("pwnagotchi_dropin_file", "/etc/pwnagotchi/conf.d/airstack.toml")))
        monstart = str(self.ctx.runtime.get("pwnagotchi_monstart_bin", "/usr/local/bin/airstack-monstart"))
        monstop = str(self.ctx.runtime.get("pwnagotchi_monstop_bin", "/usr/local/bin/airstack-monstop"))
        write_pwnagotchi_dropin(dropin_path, self.selected_iface, monstart, monstop)
