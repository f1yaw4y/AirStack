from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class Buzzer:
    pin: int
    enabled: bool = True
    _gpio: object | None = None
    _last_beep_at: float = 0.0
    available: bool = False

    @classmethod
    def from_gpio(cls, pin: int) -> "Buzzer":
        buzzer = cls(pin=pin)
        try:
            import RPi.GPIO as GPIO

            GPIO.setwarnings(False)
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(pin, GPIO.OUT)
            GPIO.output(pin, GPIO.LOW)
            buzzer._gpio = GPIO
            buzzer.available = True
        except Exception:
            buzzer.available = False
        return buzzer

    def beep(self, duration_s: float = 0.08, cooldown_s: float = 0.0) -> None:
        if not self.enabled:
            return
        now = time.time()
        if cooldown_s > 0 and now - self._last_beep_at < cooldown_s:
            return
        self._last_beep_at = now
        if not self.available or self._gpio is None:
            return
        self._gpio.output(self.pin, self._gpio.HIGH)
        time.sleep(max(duration_s, 0.01))
        self._gpio.output(self.pin, self._gpio.LOW)

    def cleanup(self) -> None:
        if self.available and self._gpio is not None:
            self._gpio.output(self.pin, self._gpio.LOW)
            self._gpio.cleanup(self.pin)

