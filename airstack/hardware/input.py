from __future__ import annotations

import time
from dataclasses import dataclass

from airstack.events import ButtonAction, ButtonEvent


@dataclass
class _Binding:
    pin: int
    action: ButtonAction
    last_state: int = 1
    last_change: float = 0.0


class InputController:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.active_low = bool(cfg.get("active_low", True))
        self.invert_y_axis = bool(cfg.get("invert_y_axis", True))
        self.debounce_ms = int(cfg.get("debounce_ms", 70))
        self.repeat_delay_ms = int(cfg.get("repeat_delay_ms", 120))
        up_action = ButtonAction.DOWN if self.invert_y_axis else ButtonAction.UP
        down_action = ButtonAction.UP if self.invert_y_axis else ButtonAction.DOWN
        self.bindings: list[_Binding] = [
            _Binding(int(cfg.get("joystick_up", 6)), up_action),
            _Binding(int(cfg.get("joystick_down", 19)), down_action),
            _Binding(int(cfg.get("joystick_left", 5)), ButtonAction.LEFT),
            _Binding(int(cfg.get("joystick_right", 26)), ButtonAction.RIGHT),
            _Binding(int(cfg.get("joystick_press", 13)), ButtonAction.SELECT),
            _Binding(int(cfg.get("key1_select", 21)), ButtonAction.SELECT),
            _Binding(int(cfg.get("key2_home", 20)), ButtonAction.INFO),
            _Binding(int(cfg.get("key3_back", 16)), ButtonAction.BACK),
        ]
        self.available = False
        self._gpio = None
        self._init_gpio()

    def _init_gpio(self) -> None:
        try:
            import RPi.GPIO as GPIO

            GPIO.setwarnings(False)
            GPIO.setmode(GPIO.BCM)
            pud = GPIO.PUD_UP if self.active_low else GPIO.PUD_DOWN
            for binding in self.bindings:
                GPIO.setup(binding.pin, GPIO.IN, pull_up_down=pud)
                binding.last_state = GPIO.input(binding.pin)
                binding.last_change = time.time()
            self._gpio = GPIO
            self.available = True
        except Exception:
            self.available = False

    def poll(self) -> list[ButtonEvent]:
        if not self.available or self._gpio is None:
            return []

        now = time.time()
        events: list[ButtonEvent] = []
        for binding in self.bindings:
            state = self._gpio.input(binding.pin)
            if state != binding.last_state:
                binding.last_state = state
                binding.last_change = now
                continue
            pressed = (state == 0) if self.active_low else (state == 1)
            elapsed_ms = (now - binding.last_change) * 1000
            if pressed and elapsed_ms >= self.debounce_ms:
                events.append(ButtonEvent(action=binding.action, timestamp=now))
                binding.last_change = now + (self.repeat_delay_ms / 1000.0)
        return events

