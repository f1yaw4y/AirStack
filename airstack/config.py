from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(default_path: Path, user_path: Path | None = None) -> dict[str, Any]:
    with default_path.open("r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    if user_path and user_path.exists():
        with user_path.open("r", encoding="utf-8") as f:
            user_cfg = yaml.safe_load(f) or {}
        config = deep_merge(config, user_cfg)

    return config

