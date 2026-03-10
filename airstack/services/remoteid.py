from __future__ import annotations

import json
import random
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from math import nan
from typing import Any


@dataclass
class RemoteDrone:
    drone_id: str
    operator_id: str
    lat: float
    lon: float
    altitude_m: float
    speed_m_s: float
    heading_deg: float
    last_seen: float = field(default_factory=time.time)


class RemoteIdService:
    def __init__(
        self,
        interface: str,
        parser: str,
        poll_duration_s: float = 2.0,
        stale_after_s: float = 20.0,
        allow_stub: bool = True,
    ) -> None:
        self.interface = interface
        self.parser = parser
        self.poll_duration_s = poll_duration_s
        self.stale_after_s = stale_after_s
        self.allow_stub = allow_stub
        self.available = self._detect_tool()
        self._drones: dict[str, RemoteDrone] = {}
        self.backend = "stub"
        if self.available:
            self.backend = parser

    @property
    def drones(self) -> list[RemoteDrone]:
        return sorted(self._drones.values(), key=lambda d: d.last_seen, reverse=True)

    def _detect_tool(self) -> bool:
        if self.parser == "tshark":
            return shutil.which("tshark") is not None
        return False

    def poll(self) -> list[RemoteDrone]:
        if self.available:
            self._poll_tshark()
        elif self.allow_stub:
            self._stub_update()
        self._prune_stale()
        return self.drones

    def _poll_tshark(self) -> None:
        packets = self._capture_tshark_packets(
            display_filter="opendroneid || droneid || wlan.vs.oui == fa:0b:bc || wlan.vs.oui == 0xfa0bbc"
        )
        if not packets:
            return

        now = time.time()
        for packet in packets:
            flat = self._flatten_dict(packet)
            source = self._pick_first_str(flat, ["wlan.sa", "radiotap.addr", "wlan.ta"], default="UNKNOWN")
            drone_id = self._pick_first_str(
                flat,
                [
                    "opendroneid.basic_id.uas_id",
                    "droneid.basic_id.uas_id",
                    "opendroneid.uas_id",
                    "droneid.uas_id",
                ],
                default=source,
            )
            operator_id = self._pick_first_str(
                flat,
                ["opendroneid.operator_id", "droneid.operator_id"],
                default="",
            )
            lat = self._pick_float(flat, ["opendroneid.location.latitude", "droneid.latitude", "opendroneid.latitude"])
            lon = self._pick_float(
                flat,
                ["opendroneid.location.longitude", "droneid.longitude", "opendroneid.longitude"],
            )
            altitude = self._pick_float(
                flat,
                ["opendroneid.location.altitude_geo", "opendroneid.location.altitude_baro", "droneid.altitude"],
            )
            speed = self._pick_float(flat, ["opendroneid.location.speed_horizontal", "droneid.speed"])
            heading = self._pick_float(flat, ["opendroneid.location.direction", "droneid.heading"])

            key = f"{drone_id}|{source}"
            self._drones[key] = RemoteDrone(
                drone_id=drone_id,
                operator_id=operator_id,
                lat=lat,
                lon=lon,
                altitude_m=altitude,
                speed_m_s=speed,
                heading_deg=heading,
                last_seen=now,
            )

    def _capture_tshark_packets(self, display_filter: str) -> list[dict[str, Any]]:
        duration = max(int(round(self.poll_duration_s)), 1)
        cmd = [
            "tshark",
            "-I",
            "-n",
            "-l",
            "-i",
            self.interface,
            "-a",
            f"duration:{duration}",
            "-Y",
            display_filter,
            "-T",
            "json",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=duration + 3)
        except Exception:
            return []
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        try:
            parsed = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return []
        if isinstance(parsed, list):
            return parsed
        return []

    def _flatten_dict(self, data: Any, prefix: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {}
        if isinstance(data, dict):
            for key, value in data.items():
                new_prefix = f"{prefix}.{key}" if prefix else key
                out.update(self._flatten_dict(value, new_prefix))
        elif isinstance(data, list):
            for idx, value in enumerate(data):
                new_prefix = f"{prefix}[{idx}]"
                out.update(self._flatten_dict(value, new_prefix))
        else:
            out[prefix] = data
        return out

    def _pick_first_str(self, flat: dict[str, Any], preferred_keys: list[str], default: str = "") -> str:
        for pref in preferred_keys:
            for key, value in flat.items():
                if pref in key and value is not None and str(value).strip():
                    return str(value).strip()
        return default

    def _pick_float(self, flat: dict[str, Any], preferred_keys: list[str]) -> float:
        for pref in preferred_keys:
            for key, value in flat.items():
                if pref not in key or value is None:
                    continue
                try:
                    return float(str(value).split(",")[0].strip())
                except ValueError:
                    continue
        return nan

    def _prune_stale(self) -> None:
        now = time.time()
        stale_keys = [key for key, drone in self._drones.items() if (now - drone.last_seen) > self.stale_after_s]
        for key in stale_keys:
            del self._drones[key]

    def _stub_update(self) -> None:
        now = time.time()
        if random.random() < 0.65:
            return
        drone_id = f"RID-{random.randint(1000, 9999)}"
        self._drones[drone_id] = RemoteDrone(
            drone_id=drone_id,
            operator_id=f"OP-{random.randint(100, 999)}",
            lat=round(37.0 + random.random(), 6),
            lon=round(-122.0 + random.random(), 6),
            altitude_m=round(random.uniform(20, 140), 1),
            speed_m_s=round(random.uniform(0, 20), 1),
            heading_deg=round(random.uniform(0, 359), 1),
            last_seen=now,
        )

