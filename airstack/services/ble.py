from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field


@dataclass
class BleDevice:
    mac: str
    name: str
    rssi: int
    manufacturer_ids: list[str] = field(default_factory=list)
    service_uuids: list[str] = field(default_factory=list)
    last_seen: float = field(default_factory=time.time)


class BleScannerService:
    def __init__(self) -> None:
        self.available = False
        self._bleak = None
        self._devices: dict[str, BleDevice] = {}
        self._try_init()

    def _try_init(self) -> None:
        try:
            from bleak import BleakScanner

            self._bleak = BleakScanner
            self.available = True
        except Exception:
            self.available = False

    @property
    def devices(self) -> list[BleDevice]:
        return sorted(self._devices.values(), key=lambda d: d.last_seen, reverse=True)

    def scan_once(self, timeout_s: float = 3.0) -> list[BleDevice]:
        if self.available and self._bleak is not None:
            return self._scan_bleak(timeout_s)
        return self._scan_stub()

    def _scan_bleak(self, timeout_s: float) -> list[BleDevice]:
        async def _do_scan() -> dict:
            return await self._bleak.discover(timeout=timeout_s, return_adv=True)

        try:
            results = asyncio.run(_do_scan())
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            results = loop.run_until_complete(_do_scan())
            loop.close()
        except Exception:
            return self._scan_stub()

        now = time.time()
        for mac, pair in results.items():
            device, adv = pair
            manufacturer_data = getattr(adv, "manufacturer_data", {}) or {}
            mfg_ids = [f"{int(k):04x}" for k in manufacturer_data.keys()]
            uuids = list(getattr(adv, "service_uuids", []) or [])
            self._devices[mac] = BleDevice(
                mac=mac.upper(),
                name=(device.name or getattr(adv, "local_name", "") or "Unknown").strip(),
                rssi=int(getattr(adv, "rssi", getattr(device, "rssi", -100))),
                manufacturer_ids=mfg_ids,
                service_uuids=uuids,
                last_seen=now,
            )
        return self.devices

    def _scan_stub(self) -> list[BleDevice]:
        now = time.time()
        for _ in range(random.randint(1, 4)):
            mac = ":".join(f"{random.randint(0, 255):02X}" for _ in range(6))
            self._devices[mac] = BleDevice(
                mac=mac,
                name=random.choice(["Unknown", "BLE-CAM", "SensorTag", "Flock Device"]),
                rssi=random.randint(-95, -40),
                manufacturer_ids=random.choice([["09c8"], [], ["004c"]]),
                service_uuids=[],
                last_seen=now,
            )
        return self.devices

