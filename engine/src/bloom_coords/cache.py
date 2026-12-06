from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")


class HttpCache:
    """Tiny SQLite cache for geocoder / Overpass JSON responses.

    The database may live in a OneDrive folder, where the sync client can hold the file
    locked. WAL mode plus a busy timeout absorbs short locks; a lock that outlasts the
    retries (or a damaged file) switches the cache off for the rest of the run so the
    lookups still go ahead, and the reason is kept in `errors`.
    """

    def __init__(
        self,
        path: Path | None,
        ttl_days: float = 30,
        busy_timeout_s: float = 5.0,
        retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.ttl_s = ttl_days * 86400
        self.path = path
        self.errors: list[str] = []
        self._busy_timeout_s = busy_timeout_s
        self._retries = max(1, retries)
        self._sleep = sleep
        self._conn: sqlite3.Connection | None = None
        if path is not None:
            self._guard("開啟", self._open)

    @property
    def enabled(self) -> bool:
        return self._conn is not None

    def _open(self) -> None:
        assert self.path is not None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=self._busy_timeout_s)
        try:
            conn.execute(f"PRAGMA busy_timeout = {int(self._busy_timeout_s * 1000)}")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS http_cache ("
                " key TEXT PRIMARY KEY, fetched_at REAL NOT NULL, body TEXT NOT NULL)"
            )
            conn.commit()
        except BaseException:
            conn.close()
            raise
        self._conn = conn

    def _guard(self, action: str, fn: Callable[[], T]) -> T | None:
        last: Exception | None = None
        for attempt in range(self._retries):
            try:
                return fn()
            except sqlite3.OperationalError as exc:
                last = exc
                if self._conn is not None:
                    try:
                        self._conn.rollback()
                    except sqlite3.Error:
                        pass
                if attempt + 1 < self._retries:
                    self._sleep(0.5 * (attempt + 1))
            except (sqlite3.Error, OSError) as exc:
                last = exc
                break
        self._disable(f"快取{action}失敗（{self.path}），這次略過快取繼續查：{last}")
        return None

    def _disable(self, message: str) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
            self._conn = None
        if message not in self.errors:
            self.errors.append(message)

    @staticmethod
    def make_key(url: str, params: dict[str, Any] | None = None, body: str | None = None) -> str:
        parts = [url]
        if params:
            parts.append("&".join(f"{k}={params[k]}" for k in sorted(params)))
        if body:
            parts.append(body)
        return "|".join(parts)

    def get(self, key: str) -> Any | None:
        conn = self._conn
        if conn is None:
            return None
        row = self._guard(
            "讀取",
            lambda: conn.execute(
                "SELECT fetched_at, body FROM http_cache WHERE key = ?", (key,)
            ).fetchone(),
        )
        if not row:
            return None
        fetched_at, body = row
        if time.time() - fetched_at > self.ttl_s:
            return None
        return json.loads(body)

    def put(self, key: str, value: Any) -> None:
        conn = self._conn
        if conn is None:
            return
        body = json.dumps(value, ensure_ascii=False)

        def write() -> None:
            conn.execute(
                "INSERT OR REPLACE INTO http_cache (key, fetched_at, body) VALUES (?, ?, ?)",
                (key, time.time(), body),
            )
            conn.commit()

        self._guard("寫入", write)

    def purge_expired(self) -> int:
        conn = self._conn
        if conn is None:
            return 0

        def purge() -> int:
            cur = conn.execute(
                "DELETE FROM http_cache WHERE fetched_at < ?", (time.time() - self.ttl_s,)
            )
            conn.commit()
            return cur.rowcount

        return self._guard("清理", purge) or 0

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
