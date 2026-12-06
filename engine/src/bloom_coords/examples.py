from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from .models import VisionRead
from .scoring import Example
from .storage import atomic_write_text
from .text import country_code, language_code, norm_key, normalize_place_type


def load_example_rows(path: Path, exclude_run_id: str | None = None) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        if exclude_run_id and row.get("run_id") == exclude_run_id:
            continue
        rows.append(row)
    return rows


def load_examples(path: Path, exclude_run_id: str | None = None) -> list[Example]:
    out: list[Example] = []
    for row in load_example_rows(path, exclude_run_id):
        try:
            out.append(
                Example(
                    name=str(row.get("name") or ""),
                    lat=float(row["lat"]),
                    lon=float(row["lon"]),
                    name_raw=str(row.get("name_raw") or ""),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def upsert_example(path: Path, row: dict[str, Any]) -> None:
    """Append a row, replacing an earlier row for the same run_id."""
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
    atomic_write_text(path, "\n".join(kept) + "\n")


def _row_country(row: dict[str, Any]) -> str | None:
    return (str(row.get("country_code") or "").lower() or None) or country_code(
        str(row.get("country") or "") or None
    )


def select_fewshot(
    rows: list[dict[str, Any]], read: VisionRead | None, k: int
) -> list[dict[str, Any]]:
    """Up to k confirmed examples most like `read` (newest first when nothing is known yet)."""
    usable = [r for r in rows if r.get("name") and r.get("name_raw")]
    if k <= 0 or not usable:
        return []
    if read is None:
        return list(reversed(usable))[:k]
    cc = country_code(read.country_guess)
    lang = language_code(read.language_guess, read.country_guess)
    ptype = normalize_place_type(read.place_type)
    names = [n for n in read.name_forms() if n]

    def score(item: tuple[int, dict[str, Any]]) -> tuple[float, int]:
        i, row = item
        s = 0.0
        if cc and _row_country(row) == cc:
            s += 3.0
        if lang and language_code(str(row.get("language") or "") or None) == lang:
            s += 1.0
        if ptype and normalize_place_type(str(row.get("place_type") or "") or None) == ptype:
            s += 1.0
        raw = str(row.get("name_raw") or "")
        if raw and names:
            # Prefer ratio/token_sort over token_set so a shared "Church" does not dominate.
            s += (
                max(
                    max(
                        fuzz.ratio(norm_key(n), norm_key(raw)),
                        fuzz.token_sort_ratio(norm_key(n), norm_key(raw)),
                    )
                    for n in names
                )
                / 40.0
            )
        return s, i

    ranked = sorted(enumerate(usable), key=score, reverse=True)
    return [row for _, row in ranked[:k]]
