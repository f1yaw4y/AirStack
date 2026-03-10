from __future__ import annotations

import time

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.services.ble import BleDevice


class ProxTrackMode(Mode):
    mode_id = "proxtrack"
    title = "ProxTrack"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        cfg = ctx.config["modes"]["proxtrack"]
        self.scan_interval_s = float(cfg.get("scan_interval_s", 3))
        self.rssi_close = int(cfg.get("rssi_close", -55))
        self.rssi_far = int(cfg.get("rssi_far", -85))
        self.last_scan = 0.0
        self.recent: list[BleDevice] = []
        self.target_idx = 0
        self.target_mac: str | None = None
        self.target_rssi: int | None = None

    def on_event(self, event: ButtonEvent) -> None:
        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            self.ctx.runtime["switch_to"] = "home"
        elif event.action == ButtonAction.UP and self.recent:
            self.target_idx = (self.target_idx - 1) % len(self.recent)
        elif event.action == ButtonAction.DOWN and self.recent:
            self.target_idx = (self.target_idx + 1) % len(self.recent)
        elif event.action in {ButtonAction.SELECT, ButtonAction.RIGHT} and self.recent:
            self.target_mac = self.recent[self.target_idx].mac
            self.ctx.buzzer.beep(duration_s=0.03)

    def tick(self) -> None:
        now = time.time()
        if now - self.last_scan < self.scan_interval_s:
            return
        self.last_scan = now
        self.recent = self.ctx.ble.scan_once(timeout_s=2.0)[:8]
        if self.target_mac is None:
            return
        for dev in self.recent:
            if dev.mac == self.target_mac:
                self.target_rssi = dev.rssi
                cooldown = self._cooldown_for_rssi(dev.rssi)
                self.ctx.buzzer.beep(duration_s=0.03, cooldown_s=cooldown)
                return
        self.target_rssi = None

    def _cooldown_for_rssi(self, rssi: int) -> float:
        if rssi >= self.rssi_close:
            return 0.08
        if rssi <= self.rssi_far:
            return 0.9
        span = self.rssi_close - self.rssi_far
        pos = max(min(rssi - self.rssi_far, span), 0)
        return 0.9 - (0.82 * (pos / span))

    def render(self) -> list[str]:
        selected = self.recent[self.target_idx] if self.recent else None
        selected_text = "No devices"
        if selected:
            selected_text = f"{selected.name[:8]} {selected.rssi}"
        target_text = self.target_mac[-8:] if self.target_mac else "None"
        track_text = f"{self.target_rssi} dBm" if self.target_rssi is not None else "--"
        lines = [
            "MODE: PROXTRACK",
            f"Pick: {selected_text}",
            f"Target: {target_text}",
            f"Track: {track_text}",
        ]
        if self.show_hints():
            lines.extend(["SELECT: lock target", "BACK/LEFT: Home"])
        return lines

