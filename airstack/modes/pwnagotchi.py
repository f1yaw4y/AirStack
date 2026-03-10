from __future__ import annotations

import os
import shlex
import signal
import socket
import subprocess
import time
from pathlib import Path

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.interface_mode import switch_interface_mode
from airstack.runtime_config import get_wireless_interface


class PwnagotchiMode(Mode):
    mode_id = "pwnagotchi"
    title = "Pwnagotchi"
    uses_external_display = False

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        cfg = ctx.config["modes"].get("pwnagotchi", {})
        self.launch_command = str(cfg.get("launch_command", "pwnagotchi"))
        self.workdir = str(cfg.get("workdir", "/home/pi"))
        self.stop_timeout_s = float(cfg.get("stop_timeout_s", 8))
        self.launch_log_path = str(cfg.get("launch_log_path", "/var/lib/airstack/pwnagotchi-launch.log"))
        self.status_log_path = str(cfg.get("status_log_path", "/etc/pwnagotchi/log/pwnagotchi.log"))
        self.handshake_dir = str(cfg.get("handshake_dir", "/etc/pwnagotchi/handshakes"))

        self.proc: subprocess.Popen | None = None
        self._detached_pid: int | None = None
        self._confirm_exit = False

        self.message = "Starting..."
        self.status_line = ""
        self.handshake_line = ""
        self._last_status_poll = 0.0

    def on_enter(self) -> None:
        self._confirm_exit = False
        iface = get_wireless_interface(self.ctx.config, default="wlan0mon")
        ok, msg = switch_interface_mode(iface, "monitor")
        if not ok:
            self.message = "Monitor not ready"
            self.status_line = msg[:24]
            return
        self._start()

    def on_exit(self) -> None:
        self._stop()
        self._stop_peer_services()

    def on_event(self, event: ButtonEvent) -> None:
        if self._confirm_exit:
            if event.action == ButtonAction.SELECT:
                self.message = "Rebooting"
                self._stop()
                self._stop_peer_services()
                try:
                    subprocess.Popen(["/usr/bin/systemctl", "reboot"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception:
                    pass
                return
            if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
                self._confirm_exit = False
                return
            return

        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            self._confirm_exit = True

    def tick(self) -> None:
        if self.proc is not None:
            code = self.proc.poll()
            if code is None:
                self.message = "Running"
                self._refresh_status()
                return
            if code == 0:
                detached = self._find_detached_pid()
                if detached is not None:
                    self._detached_pid = detached
                    self.proc = None
                    self.message = "Running"
                    self._refresh_status()
                    return
            self.message = f"Exited ({code})"
            self._load_last_error()
            self.proc = None
            return

        if self._detached_pid is not None:
            if self._pid_alive(self._detached_pid):
                self.message = "Running"
                self._refresh_status()
            else:
                self._detached_pid = None
                self.message = "Stopped"

    def render(self) -> list[str]:
        if self._confirm_exit:
            return [
                "{C}Leave pwnagotchi?",
                "{C}Reboot required",
                "{C}SELECT reboot",
                "{C}BACK cancel",
                "",
            ]

        pid = self.proc.pid if self.proc is not None else self._detached_pid
        pid_text = str(pid) if pid is not None else "--"
        status = self.status_line[:24] if self.status_line else "Status: --"
        handshake = self.handshake_line[:24] if self.handshake_line else "Handshakes: --"
        return [
            "MODE: PWNAGOTCHI",
            f"PID: {pid_text}",
            f"State: {self.message[:13]}",
            status,
            handshake,
        ]

    def _start(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.message = "Already running"
            return

        cmd = shlex.split(self.launch_command)
        if not cmd:
            self.message = "Launch command empty"
            return

        if Path(cmd[0]).name == "pwnagotchi-launcher":
            cmd = ["/home/pi/.pwn/bin/pwnagotchi"]

        if not Path(self.workdir).is_dir():
            self.message = "pwnagotchi dir missing"
            return

        mon_iface = get_wireless_interface(self.ctx.config, default="wlan0mon")
        if not self._wait_for_monitor_iface(mon_iface):
            self.message = "Monitor not ready"
            self.status_line = "iface missing/down"
            return

        ready, why = self._prepare_and_wait_peer_stack()
        if not ready:
            self.message = "Peer not ready"
            self.status_line = why[:24]
            return

        log_path = Path(self.launch_log_path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_file = open(log_path, "a", encoding="utf-8")
        try:
            self.proc = subprocess.Popen(
                cmd,
                cwd=self.workdir,
                stdout=log_file,
                stderr=log_file,
                stdin=subprocess.DEVNULL,
                preexec_fn=os.setsid,
            )
            self._detached_pid = None
            self.message = "Launching"
        except Exception:
            self.proc = None
            self.message = "Launch failed"
        finally:
            try:
                log_file.flush()
            except Exception:
                pass

    def _stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
                deadline = time.time() + self.stop_timeout_s
                while time.time() < deadline:
                    if self.proc.poll() is not None:
                        break
                    time.sleep(0.15)
                if self.proc.poll() is None:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
            except Exception:
                pass
        self.proc = None

        if self._detached_pid is not None:
            try:
                os.kill(self._detached_pid, signal.SIGTERM)
                time.sleep(0.2)
                if self._pid_alive(self._detached_pid):
                    os.kill(self._detached_pid, signal.SIGKILL)
            except Exception:
                pass
            self._detached_pid = None

    def _prepare_and_wait_peer_stack(self) -> tuple[bool, str]:
        for unit in ("bettercap.service", "pwngrid-peer.service"):
            try:
                subprocess.run(["systemctl", "restart", unit], check=False, timeout=14)
            except Exception:
                pass

        deadline = time.time() + 75.0
        last_reason = "pwngrid :8666 down"
        while time.time() < deadline:
            try:
                active = subprocess.run(
                    ["systemctl", "is-active", "--quiet", "pwngrid-peer.service"],
                    check=False,
                    timeout=2,
                )
                if active.returncode != 0:
                    last_reason = "pwngrid inactive"
                    time.sleep(0.45)
                    continue

                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.settimeout(1.0)
                    if sock.connect_ex(("127.0.0.1", 8666)) == 0:
                        return True, "Peer ready"

                last_reason = "pwngrid :8666 down"
            except Exception:
                last_reason = "peer check error"
            time.sleep(0.45)

        return False, last_reason

    def _wait_for_monitor_iface(self, iface: str) -> bool:
        deadline = time.time() + 10.0
        while time.time() < deadline:
            try:
                proc = subprocess.run(
                    ["/usr/sbin/iw", "dev", iface, "info"],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=2,
                )
                if proc.returncode == 0 and "type monitor" in proc.stdout:
                    return True
            except Exception:
                pass
            time.sleep(0.35)
        return False

    def _stop_peer_services(self) -> None:
        for unit in ("pwngrid-peer.service", "pwnagotchi.service"):
            try:
                subprocess.run(["systemctl", "stop", unit], check=False, timeout=10)
            except Exception:
                pass

    def _find_detached_pid(self) -> int | None:
        for cmd in (
            ["/usr/bin/pgrep", "-f", "/home/pi/.pwn/bin/pwnagotchi"],
            ["/usr/bin/pgrep", "-f", "python.*pwnagotchi"],
            ["/usr/bin/pgrep", "-f", "/usr/bin/pwnagotchi"],
        ):
            try:
                proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=2)
                if proc.returncode == 0 and proc.stdout.strip():
                    for token in proc.stdout.split():
                        if token.isdigit():
                            return int(token)
            except Exception:
                continue
        return None

    def _pid_alive(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def _refresh_status(self) -> None:
        now = time.time()
        if now - self._last_status_poll < 2.0:
            return
        self._last_status_poll = now
        self.status_line = self._extract_status_line()
        self.handshake_line = self._extract_handshake_line()

    def _extract_status_line(self) -> str:
        log_path = Path(self.status_log_path)
        if not log_path.exists():
            return "Status: log missing"
        try:
            lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            return "Status: log error"
        keywords = ("deauth", "assoc", "handshake", "pmkid", "pwnd", "disassoc", "attack", "probe", "sniff")
        for line in reversed(lines[-200:]):
            low = line.lower()
            if any(k in low for k in keywords):
                return f"Status: {line[-18:]}" if len(line) > 24 else f"Status: {line}"
        return "Status: idle"

    def _extract_handshake_line(self) -> str:
        base = Path(self.handshake_dir)
        if not base.exists():
            return "Handshakes: 0"
        count = 0
        last_name = ""
        try:
            for path in base.rglob("*"):
                if path.is_dir() or path.name.startswith(".") or "cache" in path.parts:
                    continue
                count += 1
                last_name = path.stem or path.name
        except Exception:
            return "Handshakes: ?"
        if last_name:
            return f"({count}) {last_name}"[:24]
        return f"Handshakes: {count}"

    def _load_last_error(self) -> None:
        log_path = Path(self.launch_log_path)
        if not log_path.exists():
            return
        try:
            lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            return
        for line in reversed(lines[-80:]):
            if line.strip():
                self.status_line = f"Err: {line.strip()}"[:24]
                return
