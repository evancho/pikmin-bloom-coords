"""`bloom-coords doctor`: can the engine reach the local vision model, and is a proxy in the way?"""

from __future__ import annotations

import ipaddress
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from PIL import Image, ImageDraw, ImageFont

from .config import Settings
from .images import load_image, resize_long_edge, to_data_url
from .vision import BODY_SNIPPET, POSTCARD_PROMPT_A, VisionClient, VisionError, extract_json

TEST_TEXT = "Tashiro Island"
TEST_PROMPT = (
    "Read the text in this image. Reply with only this JSON object: "
    '{"text": "<the text, copied exactly>"}'
)


def redact(url: str) -> str:
    """Hide user:password in a proxy URL."""
    parts = urlsplit(url if "://" in url else f"http://{url}")
    if "@" not in parts.netloc:
        return url
    return urlunsplit(parts._replace(netloc="***@" + parts.netloc.rsplit("@", 1)[1]))


def system_proxies() -> dict[str, str]:
    """What httpx with trust_env=True would read: env vars, else the Windows registry."""
    info = urllib.request.getproxies()
    return {k: v for k, v in info.items() if k in ("http", "https", "all", "no") and v}


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text.strip("[]"))
    except ValueError:
        return False
    return True


def _no_proxy_match(host: str, entry: str) -> bool:
    entry = entry.strip().lower()
    if "://" in entry:
        entry = urlsplit(entry).hostname or ""
    if not entry:
        return False
    if entry == "localhost" or _is_ip(entry):
        return host == entry.strip("[]")
    if entry.startswith("."):
        return host.endswith(entry)
    return host == entry or host.endswith("." + entry)


def env_proxy_for(url: str, proxies: dict[str, str] | None = None) -> str | None:
    """The proxy a default httpx client (trust_env=True) would send `url` through."""
    info = system_proxies() if proxies is None else proxies
    u = httpx.URL(url)
    host = u.host.lower()
    for entry in info.get("no", "").split(","):
        if entry.strip() == "*" or _no_proxy_match(host, entry):
            return None
    return info.get(u.scheme) or info.get("all") or None


def test_image() -> Image.Image:
    img = Image.new("RGB", (900, 220), (74, 40, 120))
    draw = ImageDraw.Draw(img)
    try:
        font: Any = ImageFont.load_default(size=72)
    except TypeError:
        font = ImageFont.load_default()
    draw.text((40, 70), TEST_TEXT, fill=(255, 255, 255), font=font)
    return img


def _step(name: str, vc: VisionClient, ok: bool, **extra: Any) -> dict[str, Any]:
    c = vc.last_call
    return {
        "step": name,
        "ok": ok,
        "method": c.get("method"),
        "url": c.get("url"),
        "status_code": c.get("status_code"),
        "elapsed_ms": c.get("elapsed_ms"),
        "attempts": c.get("attempts"),
        "server": c.get("server"),
        "body": c.get("body") if not ok else None,
        "error": c.get("error"),
        **extra,
    }


def _compare_default_client(url: str) -> dict[str, Any]:
    """GET /models the way the old engine did (httpx defaults, system proxy honoured)."""
    started = time.perf_counter()
    out: dict[str, Any] = {"step": "compare_default_httpx", "method": "GET", "url": url}
    try:
        with httpx.Client(timeout=10.0) as client:
            res = client.get(url)
        out.update(
            ok=res.is_success,
            status_code=res.status_code,
            server=res.headers.get("server"),
            body=None if res.is_success else res.text.strip()[:BODY_SNIPPET],
            error=None,
        )
    except httpx.HTTPError as exc:
        out.update(
            ok=False, status_code=None, server=None, body=None, error=f"{type(exc).__name__}: {exc}"
        )
    out["elapsed_ms"] = round((time.perf_counter() - started) * 1000)
    return out


def run_doctor(
    settings: Settings,
    image: Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    vc_cfg = settings.vision
    vc = VisionClient(vc_cfg, sleep=sleep)
    base_url = vc.base_url
    proxies = system_proxies()
    default_proxy = env_proxy_for(f"{base_url}/models", proxies)
    report: dict[str, Any] = {
        "base_url": base_url,
        "model_setting": vc_cfg.model or None,
        "proxy": {
            "system": {k: (v if k == "no" else redact(v)) for k, v in proxies.items()},
            "default_httpx_proxy": redact(default_proxy) if default_proxy else None,
            "engine_uses_proxy": vc.client.trust_env,
        },
        "connection": {
            "keepalive": False,
            "retries": max(0, vc_cfg.retries),
            "retry_delays_s": vc.retry_delays(),
        },
        "steps": [],
    }
    steps: list[dict[str, Any]] = report["steps"]
    if default_proxy:
        steps.append(_compare_default_client(f"{base_url}/models"))

    try:
        try:
            models = vc.list_models()
            steps.append(_step("models", vc, True, models=models))
        except VisionError as exc:
            steps.append(_step("models", vc, False, message=str(exc)))
            report["ok"] = False
            report["conclusion"] = _conclusion(report)
            return report

        try:
            if image is not None:
                url = to_data_url(resize_long_edge(load_image(image), vc_cfg.max_long_edge))
                read = vc.read(POSTCARD_PROMPT_A, url)
                steps.append(
                    _step("chat", vc, True, image=str(image), reply=read.name_raw, matched=None)
                )
            else:
                reply = vc.ask(TEST_PROMPT, to_data_url(test_image()))
                try:
                    text = str(extract_json(reply).get("text") or "")
                except (ValueError, AttributeError):
                    text = reply.strip()[:BODY_SNIPPET]
                matched = TEST_TEXT.lower() in " ".join(text.lower().split())
                steps.append(
                    _step("chat", vc, True, image="(內建測試圖)", reply=text, matched=matched)
                )
        except VisionError as exc:
            steps.append(_step("chat", vc, False, message=str(exc)))
    finally:
        vc.close()

    report["ok"] = all(s["ok"] for s in steps if s["step"] != "compare_default_httpx")
    report["conclusion"] = _conclusion(report)
    return report


def _conclusion(report: dict[str, Any]) -> str:
    steps = {s["step"]: s for s in report["steps"]}
    compare = steps.get("compare_default_httpx")
    proxy = report["proxy"]["default_httpx_proxy"]
    if report["ok"]:
        if compare and not compare["ok"]:
            got = f"HTTP {compare['status_code']}" if compare["status_code"] else compare["error"]
            return (
                f"系統代理（{proxy}）會攔截送到本機模型的請求，預設 httpx 經過它得到 {got}；"
                "引擎已經改成不走代理，連線正常。"
            )
        if compare:
            return "連線正常（系統有代理，但引擎不走代理）。"
        return "連線正常。"
    failed = next(
        s for s in report["steps"] if not s["ok"] and s["step"] != "compare_default_httpx"
    )
    if failed["status_code"] is None:
        return (
            f"引擎連不到 {report['base_url']}：{failed['error']}。"
            "請確認 llama-server 有在跑，port 和 base_url 是否正確。"
        )
    if failed["status_code"] in (502, 504):
        return (
            f"引擎沒走代理仍然拿到 HTTP {failed['status_code']}：base_url 指到的可能不是 "
            "llama-server 本身（例如中間有反向代理或轉送程式），回應內容見上面。"
        )
    return f"{failed['step']} 失敗：HTTP {failed['status_code']}，回應內容見上面。"
