#!/usr/bin/env python3
from __future__ import annotations

import argparse
import time
from pathlib import Path

import yaml
from PIL import Image


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render boot splash to OLED")
    parser.add_argument("--config", default="/etc/airstack/config.yaml")
    parser.add_argument("--image", default="/etc/airstack/boot-splash.png")
    parser.add_argument("--hold-s", type=float, default=0.0)
    parser.add_argument("--hold-until-service", default="")
    return parser.parse_args()


def load_oled_config(path: Path) -> dict:
    default = {"type": "sh1106", "i2c_port": 1, "i2c_address": 0x3C, "width": 128, "height": 64, "rotate": 0}
    if not path.exists():
        return default
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    oled_cfg = cfg.get("hardware", {}).get("oled", {})
    merged = dict(default)
    merged.update(oled_cfg)
    return merged


def prepare_image(image_path: Path, width: int, height: int) -> Image.Image:
    src = Image.open(image_path).convert("RGB")
    gray = src.convert("L")
    # Keep dark content (black + blue logo) as lit pixels on black OLED background.
    mask = gray.point(lambda p: 255 if p < 185 else 0, mode="L")
    mask.thumbnail((width, height), Image.Resampling.LANCZOS)
    canvas = Image.new("1", (width, height), 0)
    x = (width - mask.width) // 2
    y = (height - mask.height) // 2
    canvas.paste(mask.convert("1"), (x, y))
    return canvas


def show(image: Image.Image, oled_cfg: dict) -> None:
    try:
        from luma.core.interface.serial import i2c, spi, noop
        from luma.core.error import DeviceNotFoundError
        from luma.oled.device import sh1106, ssd1306
    except Exception:
        return

    try:
        bus = str(oled_cfg.get("bus", "i2c")).lower()
        gpio_iface = noop()
        try:
            import RPi.GPIO as GPIO

            GPIO.setwarnings(False)
            GPIO.setmode(GPIO.BCM)
            gpio_iface = GPIO
        except Exception:
            gpio_iface = noop()

        if bus == "spi":
            spi_port = int(oled_cfg.get("spi_port", 0))
            spi_device = int(oled_cfg.get("spi_device", 0))
            spi_dc = int(oled_cfg.get("spi_dc", 24))
            spi_rst = int(oled_cfg.get("spi_rst", 25))
            serial = spi(port=spi_port, device=spi_device, gpio=gpio_iface, gpio_DC=spi_dc, gpio_RST=spi_rst)
        else:
            serial = i2c(port=int(oled_cfg.get("i2c_port", 1)), address=int(oled_cfg.get("i2c_address", 0x3C)))
        rotate = int(oled_cfg.get("rotate", 0))
        width = int(oled_cfg.get("width", 128))
        height = int(oled_cfg.get("height", 64))
        device_type = str(oled_cfg.get("type", "sh1106")).lower()
        if device_type == "ssd1306":
            dev = ssd1306(serial, width=width, height=height, rotate=rotate)
        else:
            dev = sh1106(serial, width=width, height=height, rotate=rotate)
        dev.display(image)
    except (DeviceNotFoundError, OSError, Exception):
        return


def main() -> int:
    args = parse_args()
    cfg_path = Path(args.config)
    image_path = Path(args.image)
    if not image_path.exists():
        repo_fallback = Path(__file__).resolve().parents[1] / "assets" / "boot-logo.png"
        image_path = repo_fallback
    if not image_path.exists():
        return 0

    oled_cfg = load_oled_config(cfg_path)
    image = prepare_image(image_path, int(oled_cfg.get("width", 128)), int(oled_cfg.get("height", 64)))
    show(image, oled_cfg)
    if args.hold_s > 0:
        time.sleep(args.hold_s)
    if args.hold_until_service:
        _wait_for_service(args.hold_until_service)
    return 0


def _wait_for_service(name: str) -> None:
    import subprocess

    while True:
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", "--quiet", name],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if proc.returncode == 0:
                return
        except Exception:
            return
        time.sleep(0.25)


if __name__ == "__main__":
    raise SystemExit(main())
