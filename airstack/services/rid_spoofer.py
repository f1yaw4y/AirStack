from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass


@dataclass
class SpooferProfile:
    ssid: str
    uas_id: str
    operator_id: str
    lat: float
    lon: float
    altitude_m: float
    speed_m_s: float
    heading_deg: float


class RemoteIdSpooferService:
    def __init__(self, interface: str, interval_s: float = 0.15) -> None:
        self.interface = interface
        self.interval_s = max(interval_s, 0.05)
        self.available = False
        self.running = False
        self.last_error = ""
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._sender = None
        self._profile = SpooferProfile(
            ssid="RID-SIM",
            uas_id="SIM-0001",
            operator_id="OP-001",
            lat=37.421999,
            lon=-122.084057,
            altitude_m=42.0,
            speed_m_s=6.5,
            heading_deg=90.0,
        )
        self._init_backend()

    def _init_backend(self) -> None:
        try:
            from scapy.all import Dot11, Dot11Beacon, Dot11Elt, RadioTap, sendp  # type: ignore

            self._sender = {
                "RadioTap": RadioTap,
                "Dot11": Dot11,
                "Dot11Beacon": Dot11Beacon,
                "Dot11Elt": Dot11Elt,
                "sendp": sendp,
            }
            self.available = True
        except Exception as exc:
            self.available = False
            self.last_error = f"backend init failed: {exc}"

    def set_profile(self, profile: SpooferProfile) -> None:
        self._profile = profile

    def mutate_profile(self) -> None:
        # Keep telemetry dynamic for lab simulation traffic.
        self._profile.lat += random.uniform(-0.00005, 0.00005)
        self._profile.lon += random.uniform(-0.00005, 0.00005)
        self._profile.altitude_m = max(5.0, self._profile.altitude_m + random.uniform(-0.8, 0.8))
        self._profile.speed_m_s = max(0.0, self._profile.speed_m_s + random.uniform(-0.3, 0.3))
        self._profile.heading_deg = (self._profile.heading_deg + random.uniform(-5.0, 5.0)) % 360.0

    def start(self) -> None:
        if not self.available:
            return
        if self.running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self.running = True

    def stop(self) -> None:
        if not self.running:
            return
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
        self._thread = None
        self.running = False

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.mutate_profile()
                frame = self._build_beacon_frame()
                self._sender["sendp"](frame, iface=self.interface, verbose=False)
            except Exception as exc:
                self.last_error = str(exc)
            time.sleep(self.interval_s)

    def _build_beacon_frame(self):
        assert self._sender is not None
        bssid = self._pseudo_bssid(self._profile.uas_id)
        payload = (
            f"RIDSIM|uas={self._profile.uas_id}|op={self._profile.operator_id}|"
            f"lat={self._profile.lat:.6f}|lon={self._profile.lon:.6f}|"
            f"alt={self._profile.altitude_m:.1f}|spd={self._profile.speed_m_s:.1f}|"
            f"hdg={self._profile.heading_deg:.1f}"
        ).encode("ascii", errors="ignore")[:220]
        vendor_ie = b"\xfa\x0b\xbc" + payload
        return (
            self._sender["RadioTap"]()
            / self._sender["Dot11"](type=0, subtype=8, addr1="ff:ff:ff:ff:ff:ff", addr2=bssid, addr3=bssid)
            / self._sender["Dot11Beacon"](cap="ESS+privacy")
            / self._sender["Dot11Elt"](ID="SSID", info=self._profile.ssid.encode("ascii", errors="ignore"), len=len(self._profile.ssid))
            / self._sender["Dot11Elt"](ID="Rates", info=b"\x82\x84\x8b\x96\x0c\x12\x18\x24")
            / self._sender["Dot11Elt"](ID=221, info=vendor_ie)
        )

    def _pseudo_bssid(self, seed: str) -> str:
        h = abs(hash(seed))
        octets = [0x02, (h >> 0) & 0xFF, (h >> 8) & 0xFF, (h >> 16) & 0xFF, (h >> 24) & 0xFF, (h >> 32) & 0xFF]
        return ":".join(f"{o:02x}" for o in octets)

