from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from airstack.hardware.buzzer import Buzzer
from airstack.hardware.oled import OledDisplay
from airstack.services.ble import BleScannerService
from airstack.services.exporter import ExportService
from airstack.services.rid_spoofer import RemoteIdSpooferService
from airstack.services.remoteid import RemoteIdService
from airstack.state import JsonStore


@dataclass
class AppContext:
    config: dict[str, Any]
    display: OledDisplay
    buzzer: Buzzer
    ble: BleScannerService
    remoteid: RemoteIdService
    rid_spoofer: RemoteIdSpooferService
    exporter: ExportService
    mode_store: JsonStore
    state_store: JsonStore
    runtime: dict[str, Any] = field(default_factory=dict)

