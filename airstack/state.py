from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class JsonStore:
    def __init__(self, path: Path, default: dict[str, Any] | None = None) -> None:
        self.path = path
        self.default = default or {}

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return dict(self.default)
        try:
            with self.path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, ValueError, OSError):
            bad_path = self.path.with_suffix(self.path.suffix + ".bad")
            try:
                self.path.replace(bad_path)
            except Exception:
                pass
            return dict(self.default)

    def save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)

