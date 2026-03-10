from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode


class RaspyjackLanMode(Mode):
    mode_id = "rj-lan"
    title = "Raspyjack LAN"
    uses_external_display = False

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.tools = [
            ("device_scout", "LAN Device Scout"),
            ("nmap_scan", "LAN Nmap Sweep"),
            ("auto_nmap_scan", "LAN Service Scan"),
            ("smb_probe", "LAN SMB Probe"),
            ("cam_finder", "LAN Cam Finder"),
            ("dns_leaker", "LAN DNS Leaker (45s)"),
        ]
        self.idx = 0
        self.proc: subprocess.Popen | None = None
        self.state = "Select a tool"
        self.detail = ""
        self.log_path = Path("/var/lib/airstack/rj-lan.log")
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
        return [
            "MODE: RJ LAN",
            f"> {label[:20]}",
            f"State: {self.state[:16]}",
            self.detail[:24] if self.detail else "Detail: --",
            "SEL start, BACK stop",
        ]

    def _build_command(self, tool_id: str) -> list[str]:
        cmd = [sys.executable, "-u", "-m", "airstack.tools.raspyjack_wireless", tool_id, "--iface", "eth0"]
        if tool_id == "dns_leaker":
            cmd.extend(["--seconds", "45"])
        return cmd

    def _start_selected(self) -> None:
        tool_id, label = self.tools[self.idx]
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
        except Exception as exc:
            self.proc = None
            self.state = "Launch failed"
            self.detail = str(exc)[:24]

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
                return

