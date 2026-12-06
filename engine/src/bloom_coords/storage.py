"""Crash- and sync-safe file writes for the data folder (often inside OneDrive).

Everything is written to a temporary file in the target folder and then renamed into
place, so a sync client never uploads a half-written file. Renames retry while the file
is locked (Windows raises PermissionError when another process has it open). Image
copies and renames never overwrite an existing file: a free `_2`, `_3`, ... name is
picked instead.
"""

from __future__ import annotations

import os
import secrets
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

T = TypeVar("T")

RETRY_DELAYS_S: tuple[float, ...] = (0.2, 0.5, 1.0, 2.0)
MAX_SERIAL = 9999


class StorageError(OSError):
    pass


def _retry_locked(fn: Callable[[], T], sleep: Callable[[float], None]) -> T:
    delays = list(RETRY_DELAYS_S)
    while True:
        try:
            return fn()
        except PermissionError:
            if not delays:
                raise
            sleep(delays.pop(0))


def _tmp_name(target: Path) -> Path:
    return target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")


def atomic_write_text(path: Path, text: str, sleep: Callable[[float], None] = time.sleep) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_name(path)
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        _retry_locked(lambda: os.replace(tmp, path), sleep)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _rename_no_overwrite(src: Path, dst: Path) -> None:
    if os.name == "nt":
        os.rename(src, dst)  # raises FileExistsError instead of replacing
        return
    try:
        os.link(src, dst)  # atomic "create only if absent" on POSIX
    except FileExistsError:
        raise
    except OSError:
        if os.path.lexists(dst):
            raise FileExistsError(str(dst)) from None
        os.rename(src, dst)
        return
    os.unlink(src)


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def place_unique(
    src: Path,
    directory: Path,
    make_name: Callable[[int], str],
    sleep: Callable[[float], None] = time.sleep,
    current: Path | None = None,
) -> Path:
    """Rename `src` to the first free `directory / make_name(n)` for n = 1, 2, ...

    `current` is the file's present path when renaming an existing file; reaching it
    means the file already has the wanted name, so it is left alone.
    """
    for n in range(1, MAX_SERIAL + 1):
        dst = directory / make_name(n)
        if current is not None and _same_path(dst, current):
            return current
        if os.path.lexists(dst):
            continue
        try:
            _retry_locked(lambda dst=dst: _rename_no_overwrite(src, dst), sleep)
            return dst
        except FileExistsError:
            continue
    raise StorageError(f"同名檔案太多：{directory / make_name(1)}")


def copy_unique(
    src: Path,
    directory: Path,
    make_name: Callable[[int], str],
    sleep: Callable[[float], None] = time.sleep,
) -> Path:
    """Copy `src` byte for byte into `directory` under the first free name."""
    directory.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_name(directory / make_name(1))
    try:
        shutil.copy2(src, tmp)
        return place_unique(tmp, directory, make_name, sleep)
    finally:
        tmp.unlink(missing_ok=True)


def rename_unique(
    path: Path,
    make_name: Callable[[int], str],
    sleep: Callable[[float], None] = time.sleep,
) -> Path:
    return place_unique(path, path.parent, make_name, sleep, current=path)
