from __future__ import annotations

import base64
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image

from bloom_coords.config import Settings, load_settings
from bloom_coords.http_record import ReplayTransport
from bloom_coords.pipeline import Engine

ENGINE_DIR = Path(__file__).resolve().parents[1]
FIXTURES = ENGINE_DIR / "tests" / "fixtures"
HTTP_FIXTURES = FIXTURES / "http"
LLM_BASE = "http://127.0.0.1:8080/v1"


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(__import__("os").environ):
        if key.startswith("BLOOM_"):
            monkeypatch.delenv(key, raising=False)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return load_settings(home=tmp_path, config_path=ENGINE_DIR / "config.toml")


def load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def replay(name: str) -> ReplayTransport:
    return ReplayTransport.from_file(HTTP_FIXTURES / name)


class Router(httpx.BaseTransport):
    """Send LLM calls to a handler and everything else to a fallback transport."""

    def __init__(
        self,
        llm: Callable[[httpx.Request], httpx.Response] | None,
        fallback: httpx.BaseTransport | None = None,
    ) -> None:
        self.llm = llm
        self.fallback = fallback
        self.llm_requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith(LLM_BASE):
            self.llm_requests.append(request)
            if self.llm is None:
                raise httpx.ConnectError("connection refused", request=request)
            return self.llm(request)
        if self.fallback is None:
            raise AssertionError(f"unexpected request {request.url}")
        return self.fallback.handle_request(request)


def make_engine(settings: Settings, transport: httpx.BaseTransport) -> Engine:
    client = httpx.Client(transport=transport)
    return Engine(settings, client=client, sleep=lambda _s: None)


def chat_response(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def models_response(*ids: str) -> httpx.Response:
    return httpx.Response(200, json={"data": [{"id": i} for i in ids]})


def request_image_size(request: httpx.Request) -> tuple[int, int]:
    body = json.loads(request.content)
    for part in body["messages"][1]["content"]:
        if part.get("type") == "image_url":
            data = part["image_url"]["url"].split(",", 1)[1]
            return Image.open(io.BytesIO(base64.b64decode(data))).size
    raise AssertionError("no image in request")


def kaldfjord_llm(reads: list[dict[str, Any]], map_read: dict[str, Any] | None):
    """Fake vision server: postcard prompts get `reads` in order, map prompt gets map_read."""
    state = {"i": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return models_response("fake-vl-model")
        body = json.loads(request.content)
        prompt = body["messages"][1]["content"][0]["text"]
        if "map screenshot" in prompt:
            return chat_response(json.dumps(map_read))
        read = reads[min(state["i"], len(reads) - 1)]
        state["i"] += 1
        return chat_response(json.dumps(read, ensure_ascii=False))

    return handler
