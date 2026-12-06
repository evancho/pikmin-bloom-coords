"""Record live Nominatim / Photon / Overpass responses for OCR-only fixtures.

Usage (from engine/):
    uv run python scripts/record_http.py tests/fixtures/kaldfjord-ocr.json

Writes tests/fixtures/http/<fixture-stem>.json, which the pytest suite replays
so the scoring tests never touch the network.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

from bloom_coords.config import load_settings
from bloom_coords.evaluate import _ocr_from_fixture
from bloom_coords.http_record import RecordingTransport
from bloom_coords.pipeline import Engine, output_json


def record(fixture: Path) -> Path:
    settings = load_settings()
    out = fixture.parent / "http" / f"{fixture.stem}.json"
    transport = RecordingTransport(out)
    transport.records = {}
    client = httpx.Client(transport=transport, follow_redirects=True)
    engine = Engine(settings, client=client, use_cache=False)
    data = json.loads(fixture.read_text(encoding="utf-8"))
    ocr = _ocr_from_fixture(data, settings.scoring.disagreement_penalty)
    located = engine.locate(ocr, run_id="record")
    transport.save()
    print(output_json(located.result))
    if located.errors:
        print("errors:", located.errors, file=sys.stderr)
    return out


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print("recorded", record(Path(arg)), file=sys.stderr)
