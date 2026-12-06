"""Copy recognised screenshots into <data>/images and rename them after feedback."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .models import RunResult
from .naming import (
    ROLE_LABELS,
    build_filename,
    image_label,
    image_prefix,
    sanitize_name,
    split_saved_name,
)
from .storage import copy_unique, rename_unique


def save_screenshots(
    images_dir: Path,
    result: RunResult,
    inputs: dict[str, Path | None],
    sleep: Callable[[float], None] = time.sleep,
    now: datetime | None = None,
) -> tuple[dict[str, str], list[str]]:
    """Copy each input (role -> path) into images_dir; returns (saved paths, warnings)."""
    label, recognized = image_label(result, now)
    prefix = image_prefix(result, recognized)
    saved: dict[str, str] = {}
    warnings: list[str] = []
    for role, src in inputs.items():
        if src is None:
            continue
        ext = src.suffix

        def make_name(n: int, role: str = role, ext: str = ext) -> str:
            return build_filename(prefix, label, role, ext, n)

        try:
            saved[role] = str(copy_unique(src, images_dir, make_name, sleep))
        except OSError as exc:
            warnings.append(f"{ROLE_LABELS[role]}截圖存檔失敗：{exc}")
    return saved, warnings


@dataclass
class RenameOutcome:
    saved_images: dict[str, str]
    renamed: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def rename_screenshots(
    saved_images: dict[str, str],
    new_name: str | None,
    sleep: Callable[[float], None] = time.sleep,
) -> RenameOutcome:
    """Drop the 未確定_ prefix, and switch to `new_name` when one is given."""
    out = RenameOutcome(saved_images=dict(saved_images))
    new_label = sanitize_name(new_name) if new_name else ""
    for role, raw in saved_images.items():
        if role not in ROLE_LABELS:
            continue
        path = Path(raw)
        uncertain, label = split_saved_name(path.stem)
        if not new_label and not uncertain:
            continue
        if not path.is_file():
            out.warnings.append(f"找不到已存的截圖，略過改名：{path}")
            continue

        def make_name(
            n: int, label: str = new_label or label, role: str = role, ext: str = path.suffix
        ) -> str:
            return build_filename("", label, role, ext, n)

        try:
            new_path = rename_unique(path, make_name, sleep)
        except OSError as exc:
            out.warnings.append(f"改檔名失敗，保留原檔名 {path.name}：{exc}")
            continue
        if new_path != path:
            out.saved_images[role] = str(new_path)
            out.renamed.append({"from": str(path), "to": str(new_path)})
    return out
