"""How the engine talks to the local vision model: proxy, keep-alive, retries, errors."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from bloom_coords import cli
from bloom_coords.doctor import env_proxy_for, redact, run_doctor
from bloom_coords.vision import POSTCARD_PROMPT_A, VisionClient, VisionError

from .conftest import chat_response, models_response

GOOD = {"name_raw": "Tashiro Island", "locality_hints": ["Ishinomaki"], "confidence": 0.9}
DATA_URL = "data:image/jpeg;base64,AAAA"
DEAD_PROXY = "http://127.0.0.1:9"


class FakeLLM:
    """A real llama-server stand-in on 127.0.0.1, speaking HTTP/1.1 (keep-alive capable)."""

    def __init__(self) -> None:
        self.seen: list[dict] = []
        self.chat_replies: list[tuple[int, str]] = []
        self.chat_default = (
            200,
            json.dumps({"choices": [{"message": {"content": json.dumps(GOOD)}}]}),
        )
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _send(self, status: int, body: str) -> None:
                data = body.encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _note(self) -> None:
                fake.seen.append(
                    {
                        "path": self.path,
                        "port": self.client_address[1],
                        "connection": self.headers.get("Connection"),
                    }
                )

            def do_GET(self):
                self._note()
                self._send(200, json.dumps({"data": [{"id": "fake-vl"}]}))

            def do_POST(self):
                self._note()
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                status, body = fake.chat_replies.pop(0) if fake.chat_replies else fake.chat_default
                self._send(status, body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def reply_text(self, text: str) -> None:
        content = json.dumps({"text": text})
        self.chat_default = (200, json.dumps({"choices": [{"message": {"content": content}}]}))


@pytest.fixture
def fake_llm():
    fake = FakeLLM()
    fake.thread.start()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def system_proxy(monkeypatch):
    """Every proxy variable points at a closed port, like a proxy that can't reach 127.0.0.1."""
    for key in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(key, raising=False)
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.setenv(key, DEAD_PROXY)


def mock_vc(settings, handler, sleeps: list[float] | None = None) -> VisionClient:
    return VisionClient(
        settings.vision,
        httpx.MockTransport(handler),
        sleep=(sleeps.append if sleeps is not None else lambda _s: None),
    )


# -- retries ------------------------------------------------------------------


def test_502_then_success_is_retried_on_a_fresh_connection(settings):
    chat_statuses = iter([502, 200])
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return models_response("m")
        if next(chat_statuses) == 502:
            return httpx.Response(502, text="Bad Gateway")
        return chat_response(json.dumps(GOOD))

    vc = mock_vc(settings, handler, sleeps)
    first_client = vc.client
    read = vc.read(POSTCARD_PROMPT_A, DATA_URL)
    assert read.name_raw == "Tashiro Island"
    assert sleeps == [1.0]
    assert vc.last_call["attempts"] == 2
    assert first_client.is_closed
    assert vc.client is not first_client and not vc.client.is_closed


def test_gives_up_after_three_retries_with_status_body_and_base_url(settings):
    sleeps: list[float] = []
    body = "<html>502 Bad Gateway from proxy</html>" + "x" * 500

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return models_response("m")
        return httpx.Response(502, text=body, headers={"Server": "squid"})

    with pytest.raises(VisionError) as info:
        mock_vc(settings, handler, sleeps).read(POSTCARD_PROMPT_A, DATA_URL)
    assert sleeps == [1.0, 2.0, 4.0]
    d = info.value.details
    assert d["status_code"] == 502
    assert d["attempts"] == 4
    assert d["base_url"] == "http://127.0.0.1:8080/v1"
    assert d["body"] == body[:300]
    assert d["server"] == "squid"
    assert d["trust_env"] is False
    msg = str(info.value)
    assert "HTTP 502" in msg and "base_url=http://127.0.0.1:8080/v1" in msg
    assert "Server: squid" in msg and "502 Bad Gateway from proxy" in msg


def test_connection_errors_are_retried(settings):
    state = {"calls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        state["calls"] += 1
        if state["calls"] <= 2:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        if request.url.path.endswith("/models"):
            return models_response("m")
        return chat_response(json.dumps(GOOD))

    sleeps: list[float] = []
    assert mock_vc(settings, handler, sleeps).read(POSTCARD_PROMPT_A, DATA_URL).name_raw
    assert sleeps == [1.0, 2.0]


def test_unreachable_server_reports_error_and_base_url(settings):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("[WinError 10061] connection refused")

    with pytest.raises(VisionError) as info:
        mock_vc(settings, handler).read(POSTCARD_PROMPT_A, DATA_URL)
    d = info.value.details
    assert d["status_code"] is None and d["attempts"] == 4
    assert "ConnectError" in d["error"]
    assert "連不到視覺模型" in str(info.value) and "127.0.0.1:8080" in str(info.value)


def test_other_errors_are_not_retried(settings):
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return models_response("m")
        return httpx.Response(500, json={"error": "model crashed"})

    with pytest.raises(VisionError) as info:
        mock_vc(settings, handler, sleeps).read(POSTCARD_PROMPT_A, DATA_URL)
    assert sleeps == []
    assert info.value.details["attempts"] == 1
    assert "model crashed" in str(info.value)


def test_retry_count_comes_from_config(settings):
    settings.vision.retries = 1
    settings.vision.retry_backoff_s = 0.5
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Loading model")

    with pytest.raises(VisionError):
        mock_vc(settings, handler, sleeps).read(POSTCARD_PROMPT_A, DATA_URL)
    assert sleeps == [0.5]


# -- proxy and keep-alive ---------------------------------------------------------


def test_client_ignores_proxy_env_and_closes_connections(settings, system_proxy):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("connection"))
        if request.url.path.endswith("/models"):
            return models_response("m")
        return chat_response(json.dumps(GOOD))

    vc = mock_vc(settings, handler)
    vc.read(POSTCARD_PROMPT_A, DATA_URL)
    assert vc.client.trust_env is False
    assert seen == ["close", "close"]


def test_real_request_bypasses_system_proxy(settings, fake_llm, system_proxy):
    # Sanity check: with httpx defaults the request goes to the dead proxy and fails.
    with pytest.raises(httpx.HTTPError):
        httpx.get(f"{fake_llm.base_url}/models", timeout=5)

    settings.vision.base_url = fake_llm.base_url
    vc = VisionClient(settings.vision, sleep=lambda _s: None)
    try:
        read = vc.read(POSTCARD_PROMPT_A, DATA_URL)
    finally:
        vc.close()
    assert read.name_raw == "Tashiro Island"
    assert [s["path"] for s in fake_llm.seen] == ["/v1/models", "/v1/chat/completions"]


def test_every_request_uses_a_new_connection(settings, fake_llm):
    settings.vision.base_url = fake_llm.base_url
    vc = VisionClient(settings.vision, sleep=lambda _s: None)
    try:
        vc.read(POSTCARD_PROMPT_A, DATA_URL)
        vc.read(POSTCARD_PROMPT_A, DATA_URL)
    finally:
        vc.close()
    ports = [s["port"] for s in fake_llm.seen]
    assert len(ports) == 3 and len(set(ports)) == 3
    assert {s["connection"] for s in fake_llm.seen} == {"close"}


def test_real_502_is_retried(settings, fake_llm):
    fake_llm.chat_replies = [(502, "Bad Gateway")]
    settings.vision.base_url = fake_llm.base_url
    sleeps: list[float] = []
    vc = VisionClient(settings.vision, sleep=sleeps.append)
    try:
        assert vc.read(POSTCARD_PROMPT_A, DATA_URL).name_raw == "Tashiro Island"
    finally:
        vc.close()
    assert sleeps == [1.0]
    assert [s["path"] for s in fake_llm.seen].count("/v1/chat/completions") == 2


# -- doctor -----------------------------------------------------------------------


def test_env_proxy_for_follows_no_proxy():
    proxies = {"http": "http://user:secret@proxy:3128", "https": "http://proxy:3128"}
    assert env_proxy_for("http://127.0.0.1:8080/v1", proxies) == proxies["http"]
    assert (
        env_proxy_for("http://127.0.0.1:8080/v1", {**proxies, "no": "localhost,127.0.0.1"}) is None
    )
    assert env_proxy_for("http://localhost:8080/v1", {**proxies, "no": "localhost"}) is None
    assert env_proxy_for("http://127.0.0.1:8080/v1", {**proxies, "no": "*"}) is None
    assert env_proxy_for("http://a.example.com/", {**proxies, "no": "example.com"}) is None
    assert env_proxy_for("http://badexample.com/", {**proxies, "no": "example.com"})
    assert env_proxy_for("http://127.0.0.1:8080/v1", {}) is None
    assert redact(proxies["http"]) == "http://***@proxy:3128"


def test_doctor_shows_proxy_would_break_but_engine_works(settings, fake_llm, system_proxy):
    fake_llm.reply_text("Tashiro Island")
    settings.vision.base_url = fake_llm.base_url
    report = run_doctor(settings, sleep=lambda _s: None)
    assert report["ok"] is True
    assert report["proxy"]["default_httpx_proxy"] == DEAD_PROXY
    assert report["proxy"]["engine_uses_proxy"] is False
    steps = {s["step"]: s for s in report["steps"]}
    assert steps["compare_default_httpx"]["ok"] is False
    assert steps["models"]["status_code"] == 200 and steps["models"]["models"] == ["fake-vl"]
    assert steps["chat"]["status_code"] == 200
    assert steps["chat"]["matched"] is True
    assert steps["chat"]["elapsed_ms"] >= 0
    assert "系統代理" in report["conclusion"] and "不走代理" in report["conclusion"]


def test_doctor_reports_failure_with_status_and_body(settings, fake_llm):
    fake_llm.chat_default = (502, "upstream connect error")
    settings.vision.base_url = fake_llm.base_url
    report = run_doctor(settings, sleep=lambda _s: None)
    assert report["ok"] is False
    chat = report["steps"][-1]
    assert chat["status_code"] == 502 and chat["attempts"] == 4
    assert chat["body"] == "upstream connect error"
    assert "HTTP 502" in report["conclusion"]


def test_doctor_cli(fake_llm, monkeypatch, capsys):
    fake_llm.reply_text("Tashiro Island")
    monkeypatch.setenv("BLOOM_LLM_BASE_URL", fake_llm.base_url)
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(key, raising=False)
    assert cli.main(["doctor", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["base_url"] == fake_llm.base_url and report["ok"] is True

    assert cli.main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "不走代理" in out and "HTTP 200" in out and "讀到：Tashiro Island（正確）" in out
