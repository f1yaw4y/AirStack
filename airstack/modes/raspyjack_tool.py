from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.interface_mode import interface_mode_state, stop_conflicting_wireless_services, switch_interface_mode
from airstack.runtime_config import get_wireless_interface


class RaspyjackToolMode(Mode):
    uses_external_display = False

    def __init__(self, ctx, tool_id: str, label: str, family: str) -> None:
        super().__init__(ctx)
        self.tool_id = tool_id
        self.label = label
        self.family = family  # "wireless" or "lan"
        self.proc: subprocess.Popen | None = None
        self.state = "Ready"
        self.detail = "SELECT starts tool"
        self.counter = ""
        suffix = "wireless" if family == "wireless" else "lan"
        self.log_path = Path(f"/var/lib/airstack/rj-{suffix}-{tool_id}.log")
        self.report_dir = Path(self.ctx.config.get("app", {}).get("data_dir", "/var/lib/airstack")) / "reports"
        self.report_retention = int(self.ctx.config.get("app", {}).get("report_retention", 100))
        self._last_poll = 0.0
        self._show_report = False
        self._report_title = ""
        self._report_lines: list[str] = []
        self._report_scroll = 0
        self._switching = False
        self._switch_delay_ticks = 0
        self._switch_target_mode = ""

    def on_exit(self) -> None:
        self._stop_running()

    def on_event(self, event: ButtonEvent) -> None:
        if event.action == ButtonAction.INFO:
            self._toggle_report_view()
            return

        if self._switching:
            if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
                self._switching = False
                self._switch_target_mode = ""
                self.state = "Cancelled"
                self.detail = ""
            return

        if self._show_report:
            if event.action == ButtonAction.UP:
                self._report_scroll = max(self._report_scroll - 1, 0)
                return
            if event.action == ButtonAction.DOWN:
                max_scroll = max(0, len(self._report_lines) - 3)
                self._report_scroll = min(self._report_scroll + 1, max_scroll)
                return
            if event.action in {ButtonAction.BACK, ButtonAction.LEFT, ButtonAction.SELECT, ButtonAction.RIGHT}:
                self._show_report = False
                return

        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            if self.proc is not None:
                self._stop_running()
            self.ctx.runtime["switch_to"] = "home"
            return
        if event.action in {ButtonAction.SELECT, ButtonAction.RIGHT}:
            if self.proc is None:
                self._start_tool()
            else:
                self._stop_running()
                self.state = "Stopped"

    def tick(self) -> None:
        if self._switching:
            if self._switch_delay_ticks > 0:
                self._switch_delay_ticks -= 1
                return
            if self.family == "wireless" and self._is_monitor_tool():
                stop_conflicting_wireless_services(self._base_iface())
            ok, msg = switch_interface_mode(self._base_iface(), self._switch_target_mode)
            self._switching = False
            target = self._switch_target_mode
            self._switch_target_mode = ""
            if not ok:
                self.state = "Mode switch failed"
                self.detail = msg[:24]
                return
            self._launch_tool_process()
            self.state = f"Launching {target[:7]}"
            return
        if self.proc is None:
            return
        code = self.proc.poll()
        if code is None:
            self.state = "Running"
            self._refresh_detail()
            return
        self.state = "Complete" if code == 0 else f"Exited ({code})"
        self._refresh_detail(force=True)
        self.proc = None
        if self.family == "lan":
            self._finalize_report()

    def render(self) -> list[str]:
        if self._switching:
            return ["", "{C}Switching to", f"{{C}}{self._switch_target_mode}...", "", ""]
        if self._show_report:
            title = self._report_title or "Report"
            rows: list[str] = [f"{{C}}{title[:24]}", "{HR}"]
            start = self._report_scroll
            for row in range(3):
                idx = start + row
                if idx < len(self._report_lines):
                    rows.append(self._report_lines[idx][:24])
                else:
                    rows.append("")
            return rows

        title = "RJ WIRELESS" if self.family == "wireless" else "RJ LAN"
        return [
            f"MODE: {title}",
            self.label[:24],
            f"State: {self.state[:16]}",
            self.detail[:24] if self.detail else "Detail: --",
            self.counter[:24] if self.counter else "SEL start/stop K2 report",
        ]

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

    def _is_monitor_tool(self) -> bool:
        return self.tool_id in {"deauth_detect", "wardrive_scan", "wifi_analyzer"}

    def _build_command(self) -> list[str]:
        cmd = [sys.executable, "-u", "-m", "airstack.tools.raspyjack_wireless", self.tool_id]
        if self.family == "lan":
            cmd.extend(["--iface", "eth0"])
            if self.tool_id == "dns_leaker":
                cmd.extend(["--seconds", "45"])
            return cmd

        if self.tool_id in {"dns_leaker", "smb_probe", "nmap_scan", "device_scout", "cam_finder", "auto_nmap_scan"}:
            cmd.extend(["--iface", self._base_iface()])
        if self.tool_id == "deauth_detect":
            cmd.extend(["--iface", self._mon_iface(), "--seconds", "0"])
        if self.tool_id in {"wardrive_scan", "wifi_analyzer"}:
            cmd.extend(["--iface", self._mon_iface(), "--seconds", "45"])
        if self.tool_id == "dns_leaker":
            cmd.extend(["--seconds", "45"])
        return cmd

    def _start_tool(self) -> None:
        if self.family == "wireless":
            self._switch_target_mode = "monitor" if self._is_monitor_tool() else "managed"
            if self._switch_target_mode == "monitor":
                # Skip transition overlay when already monitor and no known conflicts.
                if interface_mode_state(self._base_iface()) == "monitor" and not self._has_wireless_conflicts():
                    self._launch_tool_process()
                    return
            self._switching = True
            self._switch_delay_ticks = 1
            self.state = f"Switching {self._switch_target_mode[:7]}"
            self.detail = ""
            self.counter = ""
            return
        self._launch_tool_process()

    def _has_wireless_conflicts(self) -> bool:
        for cmd in (
            ["/usr/bin/pgrep", "-f", "pwnagotchi-launcher"],
            ["/usr/bin/pgrep", "-f", "/usr/bin/pwnagotchi"],
            ["/usr/bin/pgrep", "-f", "python.*pwnagotchi"],
            ["/usr/bin/pgrep", "-f", "pwngrid"],
            ["/usr/bin/pgrep", "-f", "/usr/bin/bettercap"],
        ):
            try:
                proc = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=2)
                if proc.returncode == 0 and proc.stdout.strip():
                    return True
            except Exception:
                continue
        for unit in ("pwngrid-peer.service", "pwnagotchi.service", "bettercap.service"):
            try:
                proc = subprocess.run(["systemctl", "is-active", "--quiet", unit], check=False, timeout=2)
                if proc.returncode == 0:
                    return True
            except Exception:
                continue
        return False

    def _launch_tool_process(self) -> None:
        self._show_report = False
        self._report_lines = []
        self._report_scroll = 0
        self._report_title = ""
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("w", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] starting {self.tool_id}\n")
        try:
            log_file = self.log_path.open("a", encoding="utf-8")
            self.proc = subprocess.Popen(
                self._build_command(),
                cwd="/home/pi/AirStack" if os.path.isdir("/home/pi/AirStack") else None,
                stdout=log_file,
                stderr=log_file,
                stdin=subprocess.DEVNULL,
                preexec_fn=os.setsid,
            )
            self.state = "Launching"
            self.detail = ""
            self.counter = ""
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
        for line in reversed(lines[-24:]):
            text = line.strip()
            if text:
                self.detail = text[-24:]
                break
        if self.tool_id == "deauth_detect":
            for line in reversed(lines[-80:]):
                text = line.strip().lower()
                match = re.search(r"d=(\d+)\s+x=(\d+)", text)
                if match:
                    self.counter = f"Deauth:{match.group(1)} Dis:{match.group(2)}"
                    return
            self.counter = ""

    def _toggle_report_view(self) -> None:
        if self.family != "lan":
            self.detail = "Reports for LAN tools"
            return
        if self.proc is not None:
            self.detail = "Wait for scan finish"
            return
        if self._show_report:
            self._show_report = False
            return
        if not self._report_lines:
            self._load_latest_report_for_tool()
        if not self._report_lines:
            self.detail = "No saved report"
            return
        self._report_scroll = 0
        self._show_report = True

    def _load_latest_report_for_tool(self) -> None:
        try:
            files = sorted(self.report_dir.glob(f"*-{self.tool_id}.json"), reverse=True)
            if not files:
                return
            payload = json.loads(files[0].read_text(encoding="utf-8"))
            lines = payload.get("lines", [])
            if isinstance(lines, list):
                self._report_lines = [str(line)[:24] for line in lines if str(line).strip()]
            self._report_title = str(payload.get("label", self.label))[:24]
        except Exception:
            return

    def _finalize_report(self) -> None:
        lines = self._extract_report_lines()
        if not lines:
            lines = [self.detail or "No output"]
        self._report_lines = [line[:24] for line in lines if line.strip()]
        self._report_scroll = 0
        self._report_title = self.label[:24]
        self._save_report(lines)

    def _extract_report_lines(self) -> list[str]:
        if not self.log_path.exists():
            return []
        try:
            raw_lines = self.log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            return []

        out: list[str] = []
        for line in raw_lines:
            text = line.strip()
            if text.startswith("RESULT "):
                out.append(text.replace("RESULT ", "", 1))
        if not out:
            for line in raw_lines:
                text = line.strip()
                if text.startswith("Nmap scan report for "):
                    out.append(text.replace("Nmap scan report for ", "host ", 1))
                elif "/tcp" in text and " open " in f" {text} ":
                    out.append(text)
                elif text.startswith("Alive hosts:") or text.startswith("Discovered:") or text.startswith("Hosts with 445:"):
                    out.append(text)
                elif text.startswith("Camera-like hosts:") or text.startswith("Open service lines:"):
                    out.append(text)
                elif text.startswith("DNS queries:") or text.startswith("Top:"):
                    out.append(text)

        if not out:
            out = [line.strip() for line in raw_lines if line.strip()]

        deduped: list[str] = []
        seen: set[str] = set()
        for line in out:
            if line in seen:
                continue
            seen.add(line)
            deduped.append(line)
        return deduped[:160]

    def _save_report(self, lines: list[str]) -> None:
        try:
            self.report_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            base = f"{stamp}-{self.tool_id}"
            payload = {
                "timestamp": stamp,
                "tool_id": self.tool_id,
                "label": self.label,
                "family": self.family,
                "state": self.state,
                "lines": lines,
                "log_path": str(self.log_path),
            }
            (self.report_dir / f"{base}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
            txt = [f"Report: {self.label}", f"Timestamp: {stamp}", f"State: {self.state}", ""]
            txt.extend(lines)
            (self.report_dir / f"{base}.txt").write_text("\n".join(txt) + "\n", encoding="utf-8")
            self._prune_old_reports()
        except Exception:
            pass

    def _prune_old_reports(self) -> None:
        keep = self.report_retention
        if keep <= 0:
            return
        try:
            report_files = sorted(self.report_dir.glob("*.json"), reverse=True)
            old = report_files[keep:]
            for json_path in old:
                txt_path = json_path.with_suffix(".txt")
                try:
                    json_path.unlink(missing_ok=True)
                except TypeError:
                    if json_path.exists():
                        json_path.unlink()
                try:
                    txt_path.unlink(missing_ok=True)
                except TypeError:
                    if txt_path.exists():
                        txt_path.unlink()
        except Exception:
            return

