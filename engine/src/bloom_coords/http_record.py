"""Record real HTTP responses once, replay them in tests (no network needed)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx


def request_key(request: httpx.Request) -> str:
    key = f"{request.method} {request.url}"
    if request.method != "GET":
        body = request.content.decode("utf-8", errors="replace")
        if body:
            key += f" {body}"
    return key


class RecordingTransport(httpx.BaseTransport):
    def __init__(self, path: Path, inner: httpx.BaseTransport | None = None) -> None:
        self.path = path
        self.inner = inner or httpx.HTTPTransport()
        self.records: dict[str, Any] = {}
        if path.is_file():
            self.records = json.loads(path.read_text(encoding="utf-8"))

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self.inner.handle_request(request)
        response.read()
        if response.status_code == 200:
            self.records[request_key(request)] = json.loads(response.content)
        return response

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.records, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )


class ReplayTransport(httpx.BaseTransport):
    """Serve recorded responses; unknown requests get 404 and are listed in .missing."""

    def __init__(self, records: dict[str, Any]) -> None:
        self.records = records
        self.missing: list[str] = []
        self.seen: list[str] = []

    @classmethod
    def from_file(cls, path: Path) -> ReplayTransport:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        key = request_key(request)
        self.seen.append(key)
        if key not in self.records:
            self.missing.append(key)
            return httpx.Response(404, json={"error": "not recorded"})
        return httpx.Response(200, json=self.records[key])
