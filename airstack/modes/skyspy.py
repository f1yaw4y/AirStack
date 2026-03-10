from __future__ import annotations

import time

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.interface_mode import switch_interface_mode
from airstack.runtime_config import get_wireless_interface


class DroneWatchMode(Mode):
    mode_id = "dronewatch"
    title = "DroneWatch"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.last_poll = 0.0
        self.poll_interval_s = 2.0
        self.total_seen = 0
        self.last_id = "--"
        self.status = "Passive RID scan"
        self._switching = False
        self._switch_delay_ticks = 0

    def on_enter(self) -> None:
        self._switching = True
        self._switch_delay_ticks = 1
        self.status = "Switching monitor"

    def on_event(self, event: ButtonEvent) -> None:
        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            self.ctx.runtime["switch_to"] = "home"

    def tick(self) -> None:
        if self._switching:
            if self._switch_delay_ticks > 0:
                self._switch_delay_ticks -= 1
                return
            iface = get_wireless_interface(self.ctx.config, default="wlan0mon")
            ok, msg = switch_interface_mode(iface, "monitor")
            self._switching = False
            self.status = "Passive RID scan" if ok else msg[:24]
            return
        now = time.time()
        if now - self.last_poll < self.poll_interval_s:
            return
        self.last_poll = now
        drones = self.ctx.remoteid.poll()
        self.total_seen = len(drones)
        if drones:
            self.last_id = drones[0].drone_id
            self.ctx.buzzer.beep(duration_s=0.04, cooldown_s=0.4)

    def render(self) -> list[str]:
        if self._switching:
            return ["", "{C}Switching to", "{C}monitor...", "", ""]
        backend = self.ctx.remoteid.backend
        lines = [
            "MODE: DRONEWATCH",
            f"Drones: {self.total_seen}",
            f"Last ID: {self.last_id}",
            f"Source: {backend}",
            self.status[:24],
        ]
        if self.show_hints():
            lines.append("BACK/HOME: Menu")
        return lines

