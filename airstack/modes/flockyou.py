from __future__ import annotations

import time
from datetime import datetime, timezone

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.services.ble import BleDevice


class FlockSquawkMode(Mode):
    mode_id = "flocksquawk"
    title = "FlockSquawk"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        cfg = ctx.config["modes"]["flocksquawk"]
        self.scan_interval_s = float(cfg.get("scan_interval_s", 5))
        self.name_patterns = [s.lower() for s in cfg.get("name_patterns", [])]
        self.oui_prefixes = [s.upper() for s in cfg.get("oui_prefixes", [])]
        self.manufacturer_ids = [s.lower() for s in cfg.get("manufacturer_ids", [])]
        self.last_scan = 0.0
        self.matches: dict[str, BleDevice] = {}
        self.match_records: dict[str, dict[str, object]] = {}
        self.last_reason = "none"
        self._message = "SELECT: export"

    def on_event(self, event: ButtonEvent) -> None:
        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            self.ctx.runtime["switch_to"] = "home"
            return
        if event.action in {ButtonAction.SELECT, ButtonAction.RIGHT}:
            rows = list(self.match_records.values())
            json_path, csv_path = self.ctx.exporter.export("flocksquawk_matches", rows)
            self._message = f"Saved: {json_path.name}"
            self.ctx.state_store.save({"flocksquawk_last_csv": str(csv_path), "flocksquawk_last_json": str(json_path)})
            self.ctx.buzzer.beep(duration_s=0.03)

    def tick(self) -> None:
        now = time.time()
        if now - self.last_scan < self.scan_interval_s:
            return
        self.last_scan = now

        for dev in self.ctx.ble.scan_once(timeout_s=2.5):
            reason = self._match_reason(dev)
            if reason:
                self.matches[dev.mac] = dev
                self.last_reason = reason
                self._record_match(dev, reason)
                self.ctx.buzzer.beep(duration_s=0.05, cooldown_s=0.3)

    def _match_reason(self, dev: BleDevice) -> str | None:
        if any(dev.mac.startswith(prefix) for prefix in self.oui_prefixes):
            return "OUI"
        if any(pattern in dev.name.lower() for pattern in self.name_patterns):
            return "Name"
        if any(mid in self.manufacturer_ids for mid in dev.manufacturer_ids):
            return "MFG"
        return None

    def _record_match(self, dev: BleDevice, reason: str) -> None:
        now_iso = datetime.now(tz=timezone.utc).isoformat()
        existing = self.match_records.get(dev.mac)
        if existing:
            existing["last_seen_utc"] = now_iso
            existing["rssi"] = dev.rssi
            existing["count"] = int(existing["count"]) + 1
            existing["last_reason"] = reason
            return
        self.match_records[dev.mac] = {
            "mac": dev.mac,
            "name": dev.name,
            "rssi": dev.rssi,
            "first_seen_utc": now_iso,
            "last_seen_utc": now_iso,
            "count": 1,
            "last_reason": reason,
            "manufacturer_ids": dev.manufacturer_ids,
            "service_uuids": dev.service_uuids,
        }

    def render(self) -> list[str]:
        last_mac = next(iter(self.matches.keys()), "--")
        message = self._message
        if not self.show_hints() and "SELECT" in message:
            message = "Ready"
        lines = [
            "MODE: FLOCKSQUAWK",
            f"Matches: {len(self.matches)}",
            f"Last MAC: {last_mac[-8:]}",
            f"Reason: {self.last_reason}",
            message[:24],
        ]
        if self.show_hints():
            lines.append("BACK/HOME: Menu")
        return lines

