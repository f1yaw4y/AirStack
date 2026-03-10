from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ButtonAction(str, Enum):
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"
    SELECT = "select"
    INFO = "info"
    HOME = "home"
    BACK = "back"


@dataclass
class ButtonEvent:
    action: ButtonAction
    timestamp: float

