from __future__ import annotations

import csv
import json
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class ExportService:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def export(self, name: str, rows: list[dict[str, Any]]) -> tuple[Path, Path]:
        ts = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        safe_name = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in name)
        json_path = self.base_dir / f"{safe_name}_{ts}.json"
        csv_path = self.base_dir / f"{safe_name}_{ts}.csv"

        normalized = [self._normalize_row(r) for r in rows]
        self._write_json(json_path, normalized)
        self._write_csv(csv_path, normalized)
        return json_path, csv_path

    def _normalize_row(self, row: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in row.items():
            if is_dataclass(value):
                out[key] = asdict(value)
            elif isinstance(value, (list, dict, tuple)):
                out[key] = json.dumps(value, sort_keys=True)
            else:
                out[key] = value
        return out

    def _write_json(self, path: Path, rows: list[dict[str, Any]]) -> None:
        with path.open("w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, sort_keys=True)

    def _write_csv(self, path: Path, rows: list[dict[str, Any]]) -> None:
        if not rows:
            with path.open("w", encoding="utf-8") as f:
                f.write("")
            return
        fieldnames: list[str] = []
        seen: set[str] = set()
        for row in rows:
            for key in row.keys():
                if key not in seen:
                    fieldnames.append(key)
                    seen.add(key)
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)

