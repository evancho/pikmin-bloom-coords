"""File names for saved screenshots: `[未確定_]<地標名稱>_<明信片|地圖>[_n].<ext>`."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime

from .models import RunResult

MAX_NAME_LEN = 80
UNCERTAIN_PREFIX = "未確定_"
UNRECOGNIZED_PREFIX = "未辨識_"
ROLE_LABELS = {"postcard": "明信片", "map": "地圖"}

_INVALID = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in "123456789¹²³"),
    *(f"LPT{i}" for i in "123456789¹²³"),
}
_ROLE_SUFFIX = re.compile(r"^(?P<label>.*)_(?:" + "|".join(ROLE_LABELS.values()) + r")(?:_\d+)?$")


def sanitize_name(name: str | None, max_len: int = MAX_NAME_LEN) -> str:
    """Make a landmark name safe as part of a Windows file name, keeping ø, 中文, かな."""
    s = " ".join(unicodedata.normalize("NFC", name or "").split())
    s = _INVALID.sub("", s)
    s = " ".join(s.split()).strip(" .")
    head, dot, rest = s.partition(".")
    if head.strip().upper() in _RESERVED:
        s = f"{head.strip()}_{dot}{rest}"
    if len(s) > max_len:
        s = s[:max_len].rstrip(" .")
    return s


def build_filename(prefix: str, label: str, role: str, ext: str, n: int = 1) -> str:
    serial = f"_{n}" if n > 1 else ""
    return f"{prefix}{label}_{ROLE_LABELS[role]}{serial}{ext}"


def image_label(result: RunResult, now: datetime | None = None) -> tuple[str, bool]:
    """Return (label, recognized). Uses best.name, else the read name, else a timestamp."""
    names: list[str] = []
    if result.best is not None:
        names.append(result.best.name)
    names.extend(result.ocr.name_variants)
    names.extend(r.name_raw for r in result.ocr.reads if r.name_raw)
    for name in names:
        label = sanitize_name(name)
        if label:
            return label, True
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f"{UNRECOGNIZED_PREFIX}{stamp}", False


def image_prefix(result: RunResult, recognized: bool) -> str:
    return UNCERTAIN_PREFIX if result.uncertain and recognized else ""


def split_saved_name(stem: str) -> tuple[bool, str]:
    """`未確定_X_明信片_2` -> (True, "X"); falls back to the whole stem."""
    uncertain = stem.startswith(UNCERTAIN_PREFIX)
    if uncertain:
        stem = stem[len(UNCERTAIN_PREFIX) :]
    m = _ROLE_SUFFIX.match(stem)
    return uncertain, (m.group("label") if m else stem)
