"""Read postcard / map screenshots with an OpenAI-compatible vision model."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from pydantic import ValidationError

from .config import VisionConfig
from .models import VisionRead

SCHEMA_TEXT = """Return exactly one JSON object and nothing else (no markdown, no comments):
{
  "name_raw": string,             // place name exactly as printed
  "place_type": string or null,   // church, park, station, bridge, lake, castle, shrine,
                                  // temple, museum, or other
  "locality_hints": [string],     // town / island / district / region names you can see
  "country_guess": string or null,  // English country name
  "language_guess": string or null, // ISO 639-1 code of the place name's language
  "map_labels": [string],         // labels printed on a map (empty for postcards)
  "terrain": [string],            // e.g. coastline, fjord, lake, river, mountains, urban
  "confidence": number            // 0 to 1, how sure you are about name_raw
}"""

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

MAP_PROMPT = f"""This is a Pikmin Bloom map screenshot (app UI already cropped away).
- map_labels: every readable place name, road name and water body name printed on the map,
  copied exactly (keep ø å æ ü é and other special letters).
- name_raw: the most prominent place label, or "" if there is none.
- terrain: describe what the map shows, using words like coastline, fjord, lake, river,
  mountains, island, urban, rural, forest. Blue areas are water.
- locality_hints: towns or areas you can identify from the labels.

{SCHEMA_TEXT}"""


class VisionError(RuntimeError):
    pass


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
    def __init__(self, config: VisionConfig, client: httpx.Client) -> None:
        self.config = config
        self.client = client
        self._model: str | None = config.model or None
        self._json_mode = config.json_mode

    @property
    def base_url(self) -> str:
        return self.config.base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def model(self) -> str:
        if self._model:
            return self._model
        try:
            res = self.client.get(f"{self.base_url}/models", headers=self._headers(), timeout=30.0)
            res.raise_for_status()
            models = res.json().get("data") or []
        except (httpx.HTTPError, ValueError) as exc:
            raise VisionError(f"無法連到視覺模型 {self.base_url}：{exc}") from exc
        if not models:
            raise VisionError(f"{self.base_url}/models 沒有列出任何模型")
        self._model = str(models[0]["id"])
        return self._model

    def _chat(self, messages: list[dict[str, Any]]) -> str:
        body: dict[str, Any] = {
            "model": self.model(),
            "messages": messages,
            "temperature": self.config.temperature,
            "max_tokens": 800,
        }
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            res = self.client.post(
                f"{self.base_url}/chat/completions",
                json=body,
                headers=self._headers(),
                timeout=self.config.timeout_s,
            )
            if res.status_code in (400, 422) and self._json_mode:
                self._json_mode = False
                body.pop("response_format", None)
                res = self.client.post(
                    f"{self.base_url}/chat/completions",
                    json=body,
                    headers=self._headers(),
                    timeout=self.config.timeout_s,
                )
            res.raise_for_status()
            data = res.json()
            return str(data["choices"][0]["message"]["content"] or "")
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            raise VisionError(f"視覺模型呼叫失敗：{exc}") from exc

    def read(self, prompt: str, image_data_url: str, require_name: bool = True) -> VisionRead:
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
            content = self._chat(messages)
            try:
                read = VisionRead.model_validate(extract_json(content))
                if require_name and not read.name_raw:
                    raise ValueError("name_raw is empty")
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
        raise VisionError(f"視覺模型輸出格式錯誤（已重試一次）：{last_error}")
