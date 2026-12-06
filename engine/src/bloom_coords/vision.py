"""Read postcard / map screenshots with an OpenAI-compatible vision model."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import ValidationError

from .config import VisionConfig
from .models import VisionRead

SCHEMA_TEXT = """Return exactly one JSON object and nothing else (no markdown, no comments):
{
  "name_raw": string,             // place name exactly as printed
  "name_en": string or null,      // the place's English name, if you know it
  "script": string or null,       // writing system of name_raw: latin, han, kana, hangul,
                                  // cyrillic, greek, arabic, thai, ...
  "language_guess": string or null, // ISO 639-1 code of the place name's language
  "place_type": string or null,   // church, park, station, bridge, lake, island, castle,
                                  // shrine, temple, museum, mountain, beach, or other
  "type_confidence": number,      // 0 to 1
  "country_guess": string or null,  // English country name
  "country_confidence": number,   // 0 to 1
  "city_guess": string or null,   // town or city the place is in
  "locality_hints": [string],     // town / island / district / region names you can see
  "map_labels": [string],         // labels printed on a map (empty for postcards)
  "terrain": [string],            // e.g. coastline, fjord, lake, river, mountains, urban
  "candidates": [                 // AT LEAST 3 possible identifications, best first
    {"name_original": string,     // name in the local language / as printed
     "name_en": string or null,
     "language": string or null,
     "country": string or null, "country_confidence": number,
     "city": string or null,
     "place_type": string or null, "type_confidence": number,
     "confidence": number}
  ],
  "confidence": number            // 0 to 1, how sure you are about name_raw
}
candidates: the first one is name_raw exactly as printed. Then add the official name in the
local language if it differs (e.g. "Kaldfjord Church" -> "Kaldfjord kirke" / "Kvaløy kirke"),
other spellings you are unsure between, and other real places the card could mean."""

SYSTEM_PROMPT = (
    "You read Pikmin Bloom screenshots and answer with a single JSON object only. "
    "Never translate, romanize or 'correct' names: copy every letter exactly, including "
    "ø å æ ä ö ü é è ß ł ą ę ś ż č ř and Japanese or Chinese characters."
)

POSTCARD_PROMPT_A = f"""This is a Pikmin Bloom postcard screenshot.
The photo is at the top. Under it there is a dark purple (sometimes blue) caption box.
Its first, larger line is the place name. The next line looks like
"距離：7,889,280mKvaløya": a distance in metres followed directly by the locality
(here "Kvaløya"). An optional sentence below may mention more places.

- name_raw: the first line of the caption box, copied letter by letter.
- locality_hints: the locality after the distance (without the number and "m"), plus any
  town or region named in the sentence below it. If a locality is a Chinese or Japanese
  transliteration of a foreign place (e.g. 科祖霍夫), keep it and also add the local spelling
  if you know it (Kożuchów).
- Ignore app UI text such as 記錄, 皮克敏, 花苗, 探險, 明信片, the clock and battery.
- Ignore any text that is part of the photo itself.

{SCHEMA_TEXT}"""

POSTCARD_PROMPT_B = f"""Transcribe the caption card of a Pikmin Bloom postcard.
Step 1. Find the bold title line inside the coloured caption card (not text inside the photo,
not the app's menu). Copy it exactly as printed into name_raw; keep the original language
and accents, do not translate it.
Step 2. Find the line that starts with 距離 / 距离 / Distance. After the number and the
letter "m" comes a place name (it may be glued to the "m", like "280mKvaløya"). Put that
place name, and any other town, island or region mentioned on the card, in locality_hints.
For a locality written as a Chinese/Japanese transliteration of a foreign town, add its
local-language spelling as an extra hint when you know it.
Step 3. Guess the country and the language of the title.

{SCHEMA_TEXT}"""

TITLE_PROMPT = f"""This image is the title line of a Pikmin Bloom postcard caption, zoomed in.
Copy the title letter by letter into name_raw (keep accents and special letters; do not
translate). Then fill in what you can tell about the place it names.

{SCHEMA_TEXT}"""

MAP_SCHEMA_TEXT = """Return exactly one JSON object and nothing else (no markdown, no comments):
{
  "name_raw": string,             // the most prominent place label, or ""
  "road_names": [string],         // every readable street / road name
  "place_names": [string],        // towns, villages, districts, islands, POIs
  "water_names": [string],        // seas, fjords, bays, lakes, rivers
  "map_labels": [string],         // any other readable label
  "terrain": [string],            // coastline, fjord, lake, river, mountains, island,
                                  // urban, rural, forest
  "locality_hints": [string],     // towns or areas you can identify from the labels
  "country_guess": string or null,
  "language_guess": string or null,
  "confidence": number
}"""

MAP_PROMPT = f"""This is a Pikmin Bloom map screenshot (app UI already cropped away).
Copy every readable label exactly (keep ø å æ ü é and other special letters), sorted into
road_names, place_names and water_names. Blue areas are water. Do not invent labels.

{MAP_SCHEMA_TEXT}"""


def fewshot_block(rows: list[dict[str, Any]]) -> str:
    """Confirmed earlier cards, shown to the model as worked examples."""
    lines: list[str] = []
    for row in rows:
        caption = str(row.get("name_raw") or "").strip()
        answer = str(row.get("name") or "").strip()
        if not caption or not answer:
            continue
        hints = [str(h) for h in row.get("locality_hints") or [] if h]
        where = ", ".join(x for x in (row.get("place_type"), row.get("country")) if x)
        line = f'- caption "{caption}"'
        if hints:
            line += f" (locality: {', '.join(hints[:2])})"
        line += f" -> {answer}" + (f" ({where})" if where else "")
        lines.append(line)
    if not lines:
        return ""
    return (
        "\n\nEarlier cards whose places were confirmed (they show how captions map to real "
        "places; this card is a different card, so only use them as guidance):\n" + "\n".join(lines)
    )


RETRY_STATUSES = frozenset({502, 503, 504})
_RETRY_ERRORS = (httpx.NetworkError, httpx.RemoteProtocolError, httpx.ConnectTimeout)
BODY_SNIPPET = 300


def make_llm_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """HTTP client for the local vision model.

    trust_env=False: httpx otherwise routes 127.0.0.1 through HTTP(S)_PROXY or the
    Windows system proxy, and the proxy answers 502. No keep-alive: llama-server
    closes idle connections, and a reused dead connection fails the next request.
    """
    return httpx.Client(
        transport=transport,
        trust_env=False,
        limits=httpx.Limits(max_keepalive_connections=0),
        headers={"Connection": "close"},
    )


class VisionError(RuntimeError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details: dict[str, Any] = details or {}


def extract_json(text: str) -> Any:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.IGNORECASE | re.MULTILINE).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    start = t.find("{")
    end = t.rfind("}")
    if start >= 0 and end > start:
        return json.loads(t[start : end + 1])
    raise json.JSONDecodeError("no JSON object found", t, 0)


class VisionClient:
    def __init__(
        self,
        config: VisionConfig,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self._transport = transport
        self._sleep = sleep
        self.client = make_llm_client(transport)
        self._model: str | None = config.model or None
        self._json_mode = config.json_mode
        self.last_call: dict[str, Any] = {}

    @property
    def base_url(self) -> str:
        return self.config.base_url.rstrip("/")

    def retry_delays(self) -> list[float]:
        return [self.config.retry_backoff_s * 2**i for i in range(max(0, self.config.retries))]

    def close(self) -> None:
        self.client.close()

    def _reconnect(self) -> None:
        self.client.close()
        self.client = make_llm_client(self._transport)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def _record(
        self,
        method: str,
        url: str,
        attempts: int,
        started: float,
        response: httpx.Response | None = None,
        error: Exception | None = None,
    ) -> None:
        self.last_call = {
            "base_url": self.base_url,
            "method": method,
            "url": url,
            "status_code": response.status_code if response is not None else None,
            "body": response.text.strip()[:BODY_SNIPPET] if response is not None else "",
            "server": response.headers.get("server") if response is not None else None,
            "error": f"{type(error).__name__}: {error}" if error is not None else None,
            "attempts": attempts,
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "trust_env": self.client.trust_env,
        }

    def describe_last_call(self) -> str:
        c = self.last_call
        where = f"{c.get('method')} {c.get('url')}，base_url={c.get('base_url')}"
        tries = f"試了 {c.get('attempts')} 次"
        if c.get("status_code") is None:
            return f"連不到視覺模型（{where}，{tries}）：{c.get('error')}"
        server = f"，Server: {c['server']}" if c.get("server") else ""
        return (
            f"視覺模型回 HTTP {c['status_code']}（{where}，{tries}{server}）："
            f"{c.get('body') or '（沒有內容）'}"
        )

    def _request(
        self, method: str, path: str, timeout: float, json_body: dict[str, Any] | None = None
    ) -> httpx.Response:
        """Send one request, retrying 502/503/504 and dropped connections with backoff."""
        url = f"{self.base_url}{path}"
        delays = self.retry_delays()
        attempts = 0
        while True:
            attempts += 1
            started = time.perf_counter()
            try:
                res = self.client.request(
                    method, url, json=json_body, headers=self._headers(), timeout=timeout
                )
            except httpx.HTTPError as exc:
                self._record(method, url, attempts, started, error=exc)
                if isinstance(exc, _RETRY_ERRORS) and delays:
                    self._reconnect()
                    self._sleep(delays.pop(0))
                    continue
                raise VisionError(self.describe_last_call(), dict(self.last_call)) from exc
            self._record(method, url, attempts, started, response=res)
            if res.status_code in RETRY_STATUSES and delays:
                self._reconnect()
                self._sleep(delays.pop(0))
                continue
            return res

    def _ok(self, res: httpx.Response) -> httpx.Response:
        if res.is_success:
            return res
        raise VisionError(self.describe_last_call(), dict(self.last_call))

    def list_models(self) -> list[str]:
        res = self._ok(self._request("GET", "/models", timeout=30.0))
        try:
            ids = [str(m["id"]) for m in res.json().get("data") or []]
        except (ValueError, AttributeError, KeyError, TypeError) as exc:
            raise VisionError(
                f"{self.base_url}/models 回應格式不對：{exc}；回應：{self.last_call.get('body')}",
                dict(self.last_call),
            ) from exc
        if not self._model and ids:
            self._model = ids[0]
        return ids

    def model(self) -> str:
        if not self._model:
            self.list_models()
        if not self._model:
            raise VisionError(f"{self.base_url}/models 沒有列出任何模型", dict(self.last_call))
        return self._model

    def _chat(self, messages: list[dict[str, Any]], temperature: float | None = None) -> str:
        body: dict[str, Any] = {
            "model": self.model(),
            "messages": messages,
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": 1200,
        }
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        res = self._request("POST", "/chat/completions", self.config.timeout_s, body)
        if res.status_code in (400, 422) and self._json_mode:
            self._json_mode = False
            body.pop("response_format", None)
            res = self._request("POST", "/chat/completions", self.config.timeout_s, body)
        self._ok(res)
        try:
            return str(res.json()["choices"][0]["message"]["content"] or "")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise VisionError(
                f"視覺模型回應格式不對：{exc}；回應：{self.last_call.get('body')}",
                dict(self.last_call),
            ) from exc

    def ask(self, prompt: str, image_data_url: str) -> str:
        """One image + prompt, raw reply text (used by `doctor`)."""
        return self._chat(
            [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_data_url}},
                    ],
                }
            ]
        )

    def read(
        self,
        prompt: str,
        image_data_url: str,
        require_name: bool = True,
        temperature: float | None = None,
        source: str | None = None,
    ) -> VisionRead:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_data_url}},
                ],
            },
        ]
        last_error = ""
        for attempt in range(2):
            content = self._chat(messages, temperature)
            try:
                read = VisionRead.model_validate(extract_json(content))
                if require_name and not read.name_raw:
                    raise ValueError("name_raw is empty")
                read.source = source
                return read
            except (json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
                last_error = str(exc).splitlines()[0]
                if attempt == 0:
                    messages.append({"role": "assistant", "content": content})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"That was not valid ({last_error}). Reply again with only "
                                "the JSON object described above."
                            ),
                        }
                    )
        raise VisionError(f"視覺模型輸出格式錯誤（已重試一次）：{last_error}", dict(self.last_call))
