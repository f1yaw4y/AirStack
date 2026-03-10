from __future__ import annotations

from dataclasses import dataclass


@dataclass
class OledDisplay:
    width: int
    height: int
    _backend: object | None = None
    _draw: object | None = None
    _image: object | None = None
    _font: object | None = None
    available: bool = False

    @classmethod
    def from_config(cls, cfg: dict) -> "OledDisplay":
        width = int(cfg.get("width", 128))
        height = int(cfg.get("height", 64))
        display = cls(width=width, height=height)
        display._init_backend(cfg)
        return display

    def _init_backend(self, cfg: dict) -> None:
        try:
            from luma.core.interface.serial import i2c, spi, noop
            from luma.core.render import canvas
            from luma.core.error import DeviceNotFoundError
            from luma.oled.device import sh1106, ssd1306
            from PIL import Image, ImageDraw, ImageFont
        except Exception:
            self.available = False
            return

        try:
            gpio_iface = noop()
            try:
                import RPi.GPIO as GPIO

                GPIO.setwarnings(False)
                GPIO.setmode(GPIO.BCM)
                gpio_iface = GPIO
            except Exception:
                gpio_iface = noop()

            bus = str(cfg.get("bus", "i2c")).lower()
            if bus == "spi":
                spi_port = int(cfg.get("spi_port", 0))
                spi_device = int(cfg.get("spi_device", 0))
                spi_dc = int(cfg.get("spi_dc", 24))
                spi_rst = int(cfg.get("spi_rst", 25))
                serial = spi(port=spi_port, device=spi_device, gpio=gpio_iface, gpio_DC=spi_dc, gpio_RST=spi_rst)
            else:
                serial = i2c(port=int(cfg.get("i2c_port", 1)), address=int(cfg.get("i2c_address", 0x3C)))
            rotate = int(cfg.get("rotate", 0))
            device_type = str(cfg.get("type", "sh1106")).lower()
            if device_type == "ssd1306":
                backend = ssd1306(serial, width=self.width, height=self.height, rotate=rotate)
            else:
                backend = sh1106(serial, width=self.width, height=self.height, rotate=rotate)
        except (DeviceNotFoundError, OSError, Exception):
            self.available = False
            return

        self._backend = backend
        self._image = Image.new("1", (self.width, self.height))
        self._draw = ImageDraw.Draw(self._image)
        self._font = ImageFont.load_default()
        self.available = True

    def draw_lines(self, lines: list[str]) -> None:
        lines = lines[:6]
        if not self.available:
            return
        assert self._draw is not None and self._image is not None and self._backend is not None and self._font is not None
        self._draw.rectangle((0, 0, self.width, self.height), outline=0, fill=0)
        y = 0
        for line in lines:
            text = line[:24]
            x = 0
            if text == "{HR}":
                y_line = min(self.height - 1, y + 8)
                self._draw.line((0, y_line, self.width - 1, y_line), fill=255, width=1)
                y += 10
                continue
            if text.startswith("{C}"):
                text = text[3:]
                try:
                    bbox = self._draw.textbbox((0, 0), text, font=self._font)
                    text_w = max(0, int(bbox[2] - bbox[0]))
                    x = max(0, (self.width - text_w) // 2)
                except Exception:
                    x = 0
            self._draw.text((x, y), text, font=self._font, fill=255)
            y += 10
        self._backend.display(self._image)

