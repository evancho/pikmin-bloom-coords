from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any


class HttpCache:
    """Tiny SQLite cache for geocoder / Overpass JSON responses."""

    def __init__(self, path: Path | None, ttl_days: float = 30) -> None:
        self.ttl_s = ttl_days * 86400
        self._conn: sqlite3.Connection | None = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(path)
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS http_cache ("
                " key TEXT PRIMARY KEY, fetched_at REAL NOT NULL, body TEXT NOT NULL)"
            )
            self._conn.commit()

    @staticmethod
    def make_key(url: str, params: dict[str, Any] | None = None, body: str | None = None) -> str:
        parts = [url]
        if params:
            parts.append("&".join(f"{k}={params[k]}" for k in sorted(params)))
        if body:
            parts.append(body)
        return "|".join(parts)

    def get(self, key: str) -> Any | None:
        if self._conn is None:
            return None
        row = self._conn.execute(
            "SELECT fetched_at, body FROM http_cache WHERE key = ?", (key,)
        ).fetchone()
        if not row:
            return None
        fetched_at, body = row
        if time.time() - fetched_at > self.ttl_s:
            return None
        return json.loads(body)

    def put(self, key: str, value: Any) -> None:
        if self._conn is None:
            return
        self._conn.execute(
            "INSERT OR REPLACE INTO http_cache (key, fetched_at, body) VALUES (?, ?, ?)",
            (key, time.time(), json.dumps(value, ensure_ascii=False)),
        )
        self._conn.commit()

    def purge_expired(self) -> int:
        if self._conn is None:
            return 0
        cur = self._conn.execute(
            "DELETE FROM http_cache WHERE fetched_at < ?", (time.time() - self.ttl_s,)
        )
        self._conn.commit()
        return cur.rowcount

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
