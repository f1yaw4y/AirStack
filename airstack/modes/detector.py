from __future__ import annotations

import time
from datetime import datetime, timezone

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.services.ble import BleDevice


class TrackerMode(Mode):
    mode_id = "tracker"
    title = "Tracker"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        cfg = ctx.config["modes"]["tracker"]
        self.scan_interval_s = float(cfg.get("scan_interval_s", 5))
        self.watch_oui = [s.upper() for s in cfg.get("watch_oui", [])]
        self.watch_names = [s.lower() for s in cfg.get("watch_names", [])]
        self.watch_macs = [s.upper() for s in cfg.get("watch_macs", [])]
        self.last_scan = 0.0
        self.last_hit: BleDevice | None = None
        self.hit_count = 0
        self.match_records: dict[str, dict[str, object]] = {}
        self._message = "SELECT: export"

    def on_event(self, event: ButtonEvent) -> None:
        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            self.ctx.runtime["switch_to"] = "home"
            return
        if event.action in {ButtonAction.SELECT, ButtonAction.RIGHT}:
            rows = list(self.match_records.values())
            json_path, csv_path = self.ctx.exporter.export("tracker_matches", rows)
            self._message = f"Saved: {json_path.name}"
            self.ctx.state_store.save({"tracker_last_csv": str(csv_path), "tracker_last_json": str(json_path)})
            self.ctx.buzzer.beep(duration_s=0.03)

    def tick(self) -> None:
        now = time.time()
        if now - self.last_scan < self.scan_interval_s:
            return
        self.last_scan = now
        for dev in self.ctx.ble.scan_once(timeout_s=2.5):
            if self._is_match(dev):
                self.last_hit = dev
                self.hit_count += 1
                self._record_match(dev)
                self.ctx.buzzer.beep(duration_s=0.06, cooldown_s=0.25)

    def _is_match(self, dev: BleDevice) -> bool:
        if dev.mac in self.watch_macs:
            return True
        if any(dev.mac.startswith(prefix) for prefix in self.watch_oui):
            return True
        dev_name = dev.name.lower()
        return any(tag in dev_name for tag in self.watch_names)

    def _record_match(self, dev: BleDevice) -> None:
        now_iso = datetime.now(tz=timezone.utc).isoformat()
        existing = self.match_records.get(dev.mac)
        if existing:
            existing["last_seen_utc"] = now_iso
            existing["rssi"] = dev.rssi
            existing["count"] = int(existing["count"]) + 1
            return
        self.match_records[dev.mac] = {
            "mac": dev.mac,
            "name": dev.name,
            "rssi": dev.rssi,
            "first_seen_utc": now_iso,
            "last_seen_utc": now_iso,
            "count": 1,
            "manufacturer_ids": dev.manufacturer_ids,
            "service_uuids": dev.service_uuids,
        }

    def render(self) -> list[str]:
        hit = "None"
        if self.last_hit:
            hit = f"{self.last_hit.name[:10]} {self.last_hit.rssi}dBm"
        message = self._message
        if not self.show_hints() and "SELECT" in message:
            message = "Ready"
        lines = [
            "MODE: TRACKER",
            f"Hits: {self.hit_count}",
            f"Last: {hit}",
            f"Scan: {int(self.scan_interval_s)}s",
            message[:24],
        ]
        if self.show_hints():
            lines.append("BACK/HOME: Menu")
        return lines

