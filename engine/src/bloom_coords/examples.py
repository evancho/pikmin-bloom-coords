from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .scoring import Example


def load_examples(path: Path) -> list[Example]:
    if not path.is_file():
        return []
    out: list[Example] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            out.append(
                Example(
                    name=str(row.get("name") or ""),
                    lat=float(row["lat"]),
                    lon=float(row["lon"]),
                    name_raw=str(row.get("name_raw") or ""),
                )
            )
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
    return out


def upsert_example(path: Path, row: dict[str, Any]) -> None:
    """Append a row, replacing an earlier row for the same run_id."""
    path.parent.mkdir(parents=True, exist_ok=True)
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                if json.loads(line).get("run_id") == row.get("run_id"):
                    continue
            except json.JSONDecodeError:
                pass
            kept.append(line)
    kept.append(json.dumps(row, ensure_ascii=False))
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")
