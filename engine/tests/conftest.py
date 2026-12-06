from __future__ import annotations

import base64
import io
import json
import os
import shutil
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


_SKIP_DIRS = {".venv", ".pytest_cache", ".ruff_cache", "__pycache__"}


def _engine_tree() -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for root, dirs, files in os.walk(ENGINE_DIR):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            st = (Path(root) / name).stat()
            out[os.path.relpath(Path(root) / name, ENGINE_DIR)] = (st.st_size, st.st_mtime_ns)
    return out


@pytest.fixture(autouse=True, scope="session")
def _repo_untouched():
    """No test may create or modify files inside the engine/ checkout."""
    before = _engine_tree()
    yield
    after = _engine_tree()
    changed = sorted(k for k in after.keys() | before.keys() if after.get(k) != before.get(k))
    assert not changed, f"tests wrote into the repo: {changed}"


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory):
    """Clear BLOOM_* and point BLOOM_HOME at a scratch copy of config.toml, so a real
    engine/config.local.toml (with the user's data_dir) is never picked up."""
    for key in list(os.environ):
        if key.startswith("BLOOM_"):
            monkeypatch.delenv(key, raising=False)
    home = tmp_path_factory.mktemp("home")
    shutil.copy(ENGINE_DIR / "config.toml", home / "config.toml")
    monkeypatch.setenv("BLOOM_HOME", str(home))


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "圖片 資料" / "bloom coords"


@pytest.fixture
def settings(tmp_path: Path, data_dir: Path) -> Settings:
    return load_settings(home=tmp_path, config_path=ENGINE_DIR / "config.toml", data_dir=data_dir)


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


def make_engine(
    settings: Settings,
    transport: httpx.BaseTransport,
    *,
    keep_new_providers: bool = False,
) -> Engine:
    """Build an Engine whose HTTP goes through `transport`.

    By default the new Wikidata / Wikipedia / map-label Overpass / countrycodes
    paths are switched off so recorded Nominatim+Photon fixtures still replay.
    Pass keep_new_providers=True when the test mocks those endpoints itself.
    """
    if not keep_new_providers:
        settings.geocode.country_filter = False
        settings.wiki.wikidata = False
        settings.wiki.geosearch = False
        settings.mapcheck.enabled = False
    # Recorded / stubbed vision replies are written for the two classic passes.
    settings.vision.double_read = False
    settings.vision.title_zoom_pass = False
    client = httpx.Client(transport=transport)
    return Engine(settings, client=client, sleep=lambda _s: None, llm_transport=transport)


@pytest.fixture
def no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    from bloom_coords import storage

    monkeypatch.setattr(storage, "RETRY_DELAYS_S", (0.0, 0.0))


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
