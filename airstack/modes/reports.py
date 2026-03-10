from __future__ import annotations

import json
from pathlib import Path

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode


class ReportsMode(Mode):
    mode_id = "reports"
    title = "Reports"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.report_dir = Path(self.ctx.config.get("app", {}).get("data_dir", "/var/lib/airstack")) / "reports"
        self._rows: list[dict] = []
        self._idx = 0
        self._scroll = 0
        self._view_lines: list[str] = []
        self._view_title = ""
        self._view_scroll = 0
        self._in_view = False

    def on_enter(self) -> None:
        self._load_rows()

    def on_event(self, event: ButtonEvent) -> None:
        if self._in_view:
            if event.action == ButtonAction.UP:
                self._view_scroll = max(self._view_scroll - 1, 0)
                return
            if event.action == ButtonAction.DOWN:
                max_scroll = max(0, len(self._view_lines) - 3)
                self._view_scroll = min(self._view_scroll + 1, max_scroll)
                return
            if event.action in {ButtonAction.BACK, ButtonAction.LEFT, ButtonAction.SELECT, ButtonAction.RIGHT, ButtonAction.INFO}:
                self._in_view = False
                return
            return

        if event.action == ButtonAction.UP and self._rows:
            self._idx = (self._idx - 1) % len(self._rows)
            self._sync_scroll()
            return
        if event.action == ButtonAction.DOWN and self._rows:
            self._idx = (self._idx + 1) % len(self._rows)
            self._sync_scroll()
            return
        if event.action in {ButtonAction.SELECT, ButtonAction.RIGHT, ButtonAction.INFO} and self._rows:
            self._open_selected()
            return
        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            self.ctx.runtime["switch_to"] = "home"

    def tick(self) -> None:
        pass

    def render(self) -> list[str]:
        if self._in_view:
            lines = [f"{{C}}{self._view_title[:24]}", "{HR}"]
            for row in range(3):
                idx = self._view_scroll + row
                if idx < len(self._view_lines):
                    lines.append(self._view_lines[idx][:24])
                else:
                    lines.append("")
            return lines

        lines = ["{C}Reports", "{HR}"]
        start = self._scroll
        if not self._rows:
            lines.extend(["No reports saved", "Run LAN scans first", "BACK home"])
            return lines
        for row in range(3):
            idx = start + row
            if idx >= len(self._rows):
                lines.append("")
                continue
            item = self._rows[idx]
            prefix = ">" if idx == self._idx else " "
            label = f"{item.get('stamp', '--')} {item.get('tool', '')}"
            lines.append(f"{prefix}{label}"[:24])
        return lines

    def _sync_scroll(self) -> None:
        visible = 3
        if self._idx < self._scroll:
            self._scroll = self._idx
            return
        if self._idx >= self._scroll + visible:
            self._scroll = self._idx - visible + 1

    def _load_rows(self) -> None:
        self._rows = []
        self._idx = 0
        self._scroll = 0
        if not self.report_dir.exists():
            return
        for path in sorted(self.report_dir.glob("*.json"), reverse=True):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                stamp = str(payload.get("timestamp", path.stem.split("-", 1)[0]))
                label = str(payload.get("label", payload.get("tool_id", "report")))
                self._rows.append({"path": path, "stamp": stamp[-6:], "tool": label[:14]})
            except Exception:
                continue

    def _open_selected(self) -> None:
        if not self._rows:
            return
        path = self._rows[self._idx]["path"]
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            lines = payload.get("lines", [])
            self._view_lines = [str(line)[:24] for line in lines if str(line).strip()]
            if not self._view_lines:
                self._view_lines = ["No lines in report"]
            self._view_title = str(payload.get("label", "Report"))[:24]
            self._view_scroll = 0
            self._in_view = True
        except Exception:
            self._view_lines = ["Failed to read report"]
            self._view_title = "Report Error"
            self._view_scroll = 0
            self._in_view = True
