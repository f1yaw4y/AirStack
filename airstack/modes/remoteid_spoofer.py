from __future__ import annotations

from airstack.events import ButtonAction, ButtonEvent
from airstack.framework.mode import Mode
from airstack.interface_mode import switch_interface_mode
from airstack.runtime_config import get_wireless_interface
from airstack.services.rid_spoofer import SpooferProfile


class RemoteIdSpooferMode(Mode):
    mode_id = "remote-id-spoofer"
    title = "Remote-ID Spoofer"

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        cfg = ctx.config["modes"].get("remote_id_spoofer", {})
        self.interface = str(cfg.get("interface", get_wireless_interface(ctx.config, default="wlan1")))
        self.profile = SpooferProfile(
            ssid=str(cfg.get("ssid", "RID-SIM")),
            uas_id=str(cfg.get("uas_id", "SIM-0001")),
            operator_id=str(cfg.get("operator_id", "OP-001")),
            lat=float(cfg.get("lat", 37.421999)),
            lon=float(cfg.get("lon", -122.084057)),
            altitude_m=float(cfg.get("altitude_m", 42.0)),
            speed_m_s=float(cfg.get("speed_m_s", 6.5)),
            heading_deg=float(cfg.get("heading_deg", 90.0)),
        )
        self.message = "SELECT start/stop"
        self._mode_ready = True
        self._switching = False
        self._switch_delay_ticks = 0
        self.ctx.rid_spoofer.interface = self.interface
        self.ctx.rid_spoofer.set_profile(self.profile)

    def on_enter(self) -> None:
        self._mode_ready = False
        self._switching = True
        self._switch_delay_ticks = 1
        self.message = "Switching monitor"

    def on_exit(self) -> None:
        self.ctx.rid_spoofer.stop()

    def on_event(self, event: ButtonEvent) -> None:
        if self._switching:
            return
        if event.action in {ButtonAction.BACK, ButtonAction.LEFT}:
            self.ctx.rid_spoofer.stop()
            self.ctx.runtime["switch_to"] = "home"
            return
        if event.action in {ButtonAction.SELECT, ButtonAction.RIGHT}:
            if not self._mode_ready:
                self.message = "Monitor not ready"
                return
            if self.ctx.rid_spoofer.running:
                self.ctx.rid_spoofer.stop()
                self.message = "Spoofing stopped"
            else:
                self.ctx.rid_spoofer.start()
                if self.ctx.rid_spoofer.running:
                    self.message = "Spoofing active"
                else:
                    self.message = "Start failed"

    def tick(self) -> None:
        if self._switching:
            if self._switch_delay_ticks > 0:
                self._switch_delay_ticks -= 1
                return
            ok, msg = switch_interface_mode(self.interface, "monitor")
            self._mode_ready = ok
            self._switching = False
            if not ok:
                self.message = msg[:24]
            return
        if self.ctx.rid_spoofer.last_error:
            self.message = f"ERR {self.ctx.rid_spoofer.last_error[:18]}"

    def render(self) -> list[str]:
        if self._switching:
            return ["", "{C}Switching to", "{C}monitor...", "", ""]
        status = "ON" if self.ctx.rid_spoofer.running else "OFF"
        backend = "scapy" if self.ctx.rid_spoofer.available else "unavail"
        message = self.message
        if not self.show_hints() and "SELECT" in message:
            message = "Ready"
        lines = [
            "MODE: REMOTE-ID",
            f"Spoofer: {status}",
            f"Iface: {self.interface[:13]}",
            f"TX: {backend}",
            message[:24],
        ]
        if self.show_hints():
            lines.append("BACK/HOME: Menu")
        return lines

