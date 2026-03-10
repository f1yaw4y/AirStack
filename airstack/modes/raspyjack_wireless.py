from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.runtime_config import get_wireless_interface


class RaspyjackWirelessMode(Mode):
    mode_id = "rj-wireless"
    title = "Raspyjack Wireless"
    uses_external_display = False

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.tools = [
            ("quick_wifi_connect", "Quick WiFi Connect"),
            ("dns_leaker", "DNS Leaker (45s)"),
            ("deauth_detect", "Deauth Detect"),
            ("wardrive_scan", "Wardrive Scan (45s)"),
            ("wifi_analyzer", "WiFi Analyzer (45s)"),
            ("smb_probe", "SMB Probe"),
            ("device_scout", "Device Scout"),
            ("cam_finder", "Cam Finder"),
            ("auto_nmap_scan", "Auto Nmap Scan"),
            ("nmap_scan", "Nmap Sweep"),
        ]
        self.idx = 0
        self.proc: subprocess.Popen | None = None
        self.state = "Select a tool"
        self.detail = ""
        self.counter = ""
        self.log_path = Path("/var/lib/airstack/rj-wireless.log")
        self._last_poll = 0.0

    def on_exit(self) -> None:
        self._stop_running()

    def on_event(self, event: ButtonEvent) -> None:
        if event.action == ButtonAction.UP and self.proc is None:
            self.idx = (self.idx - 1) % len(self.tools)
            return
        if event.action == ButtonAction.DOWN and self.proc is None:
            self.idx = (self.idx + 1) % len(self.tools)
            return
        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            if self.proc is not None:
                self._stop_running()
                self.state = "Stopped"
                return
            self.ctx.runtime["switch_to"] = "home"
            return
        if event.action in {ButtonAction.SELECT, ButtonAction.RIGHT} and self.proc is None:
            self._start_selected()

    def tick(self) -> None:
        if self.proc is None:
            return
        code = self.proc.poll()
        if code is None:
            self.state = "Running"
            self._refresh_detail()
            return
        self.state = f"Exited ({code})"
        self._refresh_detail(force=True)
        self.proc = None

    def render(self) -> list[str]:
        _, label = self.tools[self.idx]
        lines = [
            "MODE: RJ WIRELESS",
            f"> {label[:20]}",
            f"State: {self.state[:16]}",
            self.detail[:24] if self.detail else "Detail: --",
            self.counter[:24] if self.counter else "SEL start, BACK stop",
        ]
        return lines

    def _base_iface(self) -> str:
        iface = str(get_wireless_interface(self.ctx.config, default="wlan0"))
        if iface.endswith("mon") and len(iface) > 3:
            return iface[:-3]
        return iface

    def _mon_iface(self) -> str:
        iface = str(get_wireless_interface(self.ctx.config, default="wlan0mon"))
        if iface.endswith("mon") and len(iface) > 3:
            return iface
        return f"{iface}mon"

    def _build_command(self, tool_id: str) -> list[str]:
        cmd = [sys.executable, "-u", "-m", "airstack.tools.raspyjack_wireless", tool_id]
        if tool_id in {"dns_leaker", "smb_probe", "nmap_scan"}:
            cmd.extend(["--iface", self._base_iface()])
        if tool_id == "deauth_detect":
            cmd.extend(["--iface", self._mon_iface(), "--seconds", "0"])
        if tool_id == "wardrive_scan":
            cmd.extend(["--iface", self._mon_iface(), "--seconds", "45"])
        if tool_id == "wifi_analyzer":
            cmd.extend(["--iface", self._mon_iface(), "--seconds", "45"])
        if tool_id == "dns_leaker":
            cmd.extend(["--seconds", "45"])
        return cmd

    def _start_selected(self) -> None:
        tool_id, label = self.tools[self.idx]
        if tool_id in {"deauth_detect", "wardrive_scan", "wifi_analyzer"} and not self._ensure_monitor_ready():
            self.state = "Monitor not ready"
            self.detail = "Use Toggle Monitor"
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("w", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] starting {tool_id}\n")
        try:
            log_file = self.log_path.open("a", encoding="utf-8")
            self.proc = subprocess.Popen(
                self._build_command(tool_id),
                cwd="/home/pi/AirStack" if os.path.isdir("/home/pi/AirStack") else None,
                stdout=log_file,
                stderr=log_file,
                stdin=subprocess.DEVNULL,
                preexec_fn=os.setsid,
            )
            self.state = f"Launching {label[:10]}"
            self.detail = ""
            self.counter = ""
        except Exception as exc:
            self.proc = None
            self.state = "Launch failed"
            self.detail = str(exc)[:24]
            self.counter = ""

    def _ensure_monitor_ready(self) -> bool:
        base = self._base_iface()
        mon = self._mon_iface()
        try:
            proc = subprocess.run(["/usr/sbin/iw", "dev", mon, "info"], check=False, capture_output=True, text=True, timeout=2)
            if proc.returncode == 0 and "type monitor" in proc.stdout:
                return True
            subprocess.run(["/usr/local/bin/airstack-monstart", base], check=False, capture_output=True, text=True, timeout=12)
            proc = subprocess.run(["/usr/sbin/iw", "dev", mon, "info"], check=False, capture_output=True, text=True, timeout=2)
            return proc.returncode == 0 and "type monitor" in proc.stdout
        except Exception:
            return False

    def _stop_running(self) -> None:
        if self.proc is None:
            return
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            time.sleep(0.2)
            if self.proc.poll() is None:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
        except Exception:
            pass
        self.proc = None

    def _refresh_detail(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_poll < 1.0:
            return
        self._last_poll = now
        if not self.log_path.exists():
            return
        try:
            lines = self.log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            return
        for line in reversed(lines[-20:]):
            text = line.strip()
            if text:
                self.detail = text[-24:]
                break
        for line in reversed(lines[-60:]):
            text = line.strip().lower()
            match = re.search(r"d=(\d+)\s+x=(\d+)", text)
            if match:
                self.counter = f"Deauth:{match.group(1)} Dis:{match.group(2)}"
                return
        self.counter = ""
