import json
import os
import sqlite3

import pytest

from bloom_coords import storage
from bloom_coords.cache import HttpCache
from bloom_coords.examples import load_examples, upsert_example
from bloom_coords.storage import atomic_write_text, copy_unique, rename_unique

from .conftest import FIXTURES, load_fixture, make_engine, replay


def _no_sleep(_s: float) -> None:
    pass


# -- atomic writes / renames ---------------------------------------------------


def test_atomic_write_creates_folders_and_leaves_no_temp_files(data_dir):
    target = data_dir / "runs" / "紀錄 1.json"
    atomic_write_text(target, '{"name": "Kvaløy kirke"}')
    atomic_write_text(target, '{"name": "滝神社"}')
    assert json.loads(target.read_text(encoding="utf-8")) == {"name": "滝神社"}
    assert [p.name for p in target.parent.iterdir()] == ["紀錄 1.json"]


def test_atomic_write_retries_while_target_is_locked(data_dir, monkeypatch, no_retry_wait):
    real_replace = os.replace
    calls = {"n": 0}

    def flaky_replace(src, dst):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError(32, "being used by another process")
        real_replace(src, dst)

    monkeypatch.setattr(storage.os, "replace", flaky_replace)
    target = data_dir / "examples.jsonl"
    atomic_write_text(target, "x\n", sleep=_no_sleep)
    assert calls["n"] == 3
    assert target.read_text(encoding="utf-8") == "x\n"


def test_atomic_write_gives_up_and_cleans_temp(data_dir, monkeypatch, no_retry_wait):
    def always_locked(src, dst):
        raise PermissionError(32, "being used by another process")

    monkeypatch.setattr(storage.os, "replace", always_locked)
    target = data_dir / "examples.jsonl"
    with pytest.raises(PermissionError):
        atomic_write_text(target, "x\n", sleep=_no_sleep)
    assert list(data_dir.iterdir()) == []


def test_copy_unique_never_overwrites(data_dir):
    images = data_dir / "images"
    images.mkdir(parents=True)
    (images / "A_明信片.jpg").write_bytes(b"old")

    def make_name(n: int) -> str:
        return f"A_明信片_{n}.jpg" if n > 1 else "A_明信片.jpg"

    out = copy_unique(FIXTURES / "postcard-kaldfjord.jpg", images, make_name)
    assert out.name == "A_明信片_2.jpg"
    assert (images / "A_明信片.jpg").read_bytes() == b"old"


def test_rename_unique_keeps_name_when_already_right(data_dir):
    data_dir.mkdir(parents=True)
    f = data_dir / "A_明信片.jpg"
    f.write_bytes(b"x")
    assert rename_unique(f, lambda n: "A_明信片.jpg") == f
    assert f.read_bytes() == b"x"


def test_examples_are_written_atomically_with_unicode(data_dir):
    path = data_dir / "examples.jsonl"
    upsert_example(path, {"run_id": "r1", "name": "Kvaløy kirke", "lat": 69.68, "lon": 18.74})
    upsert_example(path, {"run_id": "r2", "name": "滝神社", "lat": 33.04, "lon": 131.92})
    upsert_example(path, {"run_id": "r1", "name": "Kvaløy kirke", "lat": 69.6806, "lon": 18.7442})
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    assert [r["run_id"] for r in rows] == ["r2", "r1"]
    assert {e.name for e in load_examples(path)} == {"Kvaløy kirke", "滝神社"}


# -- SQLite cache on a synced / locked folder ----------------------------------


def test_cache_uses_wal_and_busy_timeout(data_dir):
    path = data_dir / "cache.sqlite"
    cache = HttpCache(path, busy_timeout_s=2.5)
    cache.put("k", {"v": "Kvaløy"})
    assert cache.get("k") == {"v": "Kvaløy"}
    conn = cache._conn
    assert conn is not None
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 2500
    cache.close()


def test_cache_locked_at_open_is_skipped(data_dir):
    data_dir.mkdir(parents=True)
    path = data_dir / "cache.sqlite"
    holder = sqlite3.connect(str(path), isolation_level=None)
    try:
        holder.execute("CREATE TABLE t (x)")
        holder.execute("BEGIN EXCLUSIVE")
        cache = HttpCache(path, busy_timeout_s=0.05, retries=2, sleep=_no_sleep)
        assert not cache.enabled
        assert cache.get("k") is None
        cache.put("k", {"v": 1})  # silently skipped
        assert cache.errors and "略過快取" in cache.errors[0]
    finally:
        holder.close()


def test_cache_locked_mid_run_is_skipped(data_dir):
    path = data_dir / "cache.sqlite"
    cache = HttpCache(path, busy_timeout_s=0.05, retries=2, sleep=_no_sleep)
    cache.put("a", [1])
    holder = sqlite3.connect(str(path), isolation_level=None)
    try:
        holder.execute("BEGIN IMMEDIATE")
        holder.execute("INSERT INTO http_cache VALUES ('z', 0, '[]')")
        cache.put("b", [2])
        assert not cache.enabled
        assert cache.get("a") is None
        assert len(cache.errors) == 1
    finally:
        holder.close()
        cache.close()


def test_damaged_cache_file_is_skipped(data_dir):
    data_dir.mkdir(parents=True)
    path = data_dir / "cache.sqlite"
    path.write_bytes(b"this is not a database, OneDrive conflict copy" * 50)
    cache = HttpCache(path, sleep=_no_sleep)
    assert not cache.enabled
    assert cache.errors


def test_locate_still_works_when_cache_is_locked(settings):
    settings.terrain.enabled = False
    settings.geocode.cache_busy_timeout_s = 0.05
    settings.geocode.cache_retries = 2
    settings.ensure_data_dir()
    holder = sqlite3.connect(str(settings.cache_path), isolation_level=None)
    try:
        holder.execute("CREATE TABLE t (x)")
        holder.execute("BEGIN EXCLUSIVE")
        from bloom_coords.evaluate import _ocr_from_fixture

        fixture = load_fixture("kaldfjord-ocr.json")
        engine = make_engine(settings, replay("kaldfjord-ocr.json"))
        ocr = _ocr_from_fixture(fixture, settings.scoring.disagreement_penalty)
        located = engine.locate(ocr)
        engine.close()
    finally:
        holder.close()
    assert located.result.best is not None
    assert located.result.best.name == "Kvaløy kirke"
    assert any("略過快取" in w for w in located.result.warnings)
