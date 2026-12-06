import json

import httpx
import pytest

from bloom_coords.vision import POSTCARD_PROMPT_A, VisionClient, VisionError, extract_json

from .conftest import (
    FIXTURES,
    Router,
    chat_response,
    make_engine,
    models_response,
    request_image_size,
)

GOOD = {
    "name_raw": "Kaldfjord Church",
    "place_type": "church",
    "locality_hints": ["Kvaløya"],
    "country_guess": "Norway",
    "language_guess": "en",
    "map_labels": [],
    "terrain": [],
    "confidence": 0.9,
}
DATA_URL = "data:image/jpeg;base64,AAAA"


def client_for(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_model_is_taken_from_models_endpoint(settings):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/models"):
            return models_response("qwen-vl", "other")
        body = json.loads(request.content)
        assert body["model"] == "qwen-vl"
        assert body["response_format"] == {"type": "json_object"}
        return chat_response(json.dumps(GOOD))

    vc = VisionClient(settings.vision, client_for(handler))
    read = vc.read(POSTCARD_PROMPT_A, DATA_URL)
    assert read.name_raw == "Kaldfjord Church"
    assert calls[0] == "/v1/models"


def test_env_model_skips_models_endpoint(settings, monkeypatch):
    settings.vision.model = "my-model"

    def handler(request: httpx.Request) -> httpx.Response:
        assert not request.url.path.endswith("/models")
        assert json.loads(request.content)["model"] == "my-model"
        return chat_response(json.dumps(GOOD))

    VisionClient(settings.vision, client_for(handler)).read(POSTCARD_PROMPT_A, DATA_URL)


def test_invalid_json_is_retried_once(settings):
    replies = iter(
        ["Sure! The name is Kaldfjord Church.", "```json\n" + json.dumps(GOOD) + "\n```"]
    )
    chats = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return models_response("m")
        chats.append(json.loads(request.content))
        return chat_response(next(replies))

    read = VisionClient(settings.vision, client_for(handler)).read(POSTCARD_PROMPT_A, DATA_URL)
    assert read.name_raw == "Kaldfjord Church"
    assert len(chats) == 2
    assert chats[1]["messages"][-1]["role"] == "user"


def test_invalid_twice_raises(settings):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return models_response("m")
        return chat_response('{"name_raw": "", "confidence": 0.1}')

    with pytest.raises(VisionError):
        VisionClient(settings.vision, client_for(handler)).read(POSTCARD_PROMPT_A, DATA_URL)


def test_server_without_json_mode_falls_back(settings):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return models_response("m")
        body = json.loads(request.content)
        seen.append("response_format" in body)
        if "response_format" in body:
            return httpx.Response(400, json={"error": "response_format not supported"})
        return chat_response(json.dumps(GOOD))

    VisionClient(settings.vision, client_for(handler)).read(POSTCARD_PROMPT_A, DATA_URL)
    assert seen == [True, False]


def test_schema_coercion():
    from bloom_coords.models import VisionRead

    r = VisionRead.model_validate(
        {"name_raw": " Kvaløy kirke ", "terrain": "coastline, fjord", "confidence": 85}
    )
    assert r.name_raw == "Kvaløy kirke"
    assert r.terrain == ["coastline", "fjord"]
    assert r.confidence == 0.85
    assert extract_json('noise {"a": 1} tail') == {"a": 1}


def test_two_prompts_disagreeing_lower_confidence_and_keep_both(settings):
    reads = [dict(GOOD, confidence=0.9), dict(GOOD, name_raw="Koldlord Church", confidence=0.7)]
    state = {"i": 0}

    def llm(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return models_response("m")
        r = reads[state["i"]]
        state["i"] += 1
        return chat_response(json.dumps(r))

    router = Router(llm)
    engine = make_engine(settings, router)
    ocr, errors = engine.read_images(FIXTURES / "postcard-kaldfjord.jpg")
    assert errors == []
    assert ocr.names_agree is False
    assert ocr.name_variants == ["Kaldfjord Church", "Koldlord Church"]
    assert ocr.read_confidence == pytest.approx(0.8 * settings.scoring.disagreement_penalty)
    chat_requests = [r for r in router.llm_requests if r.url.path.endswith("/chat/completions")]
    assert len(chat_requests) == 2
    # Full screenshot is 1206x2622: it is shrunk to a 1600 px long edge.
    assert max(request_image_size(chat_requests[0])) == 1600
    # The second prompt gets the caption-card crop (wide, short).
    w, h = request_image_size(chat_requests[1])
    assert w > h


def test_agreeing_reads_keep_special_letters(settings):
    from bloom_coords.models import VisionRead
    from bloom_coords.pipeline import summarize_reads

    a = VisionRead(name_raw="Kvaloy kirke", confidence=0.9)
    b = VisionRead(name_raw="Kvaløy kirke", confidence=0.8)
    ocr = summarize_reads([a, b], None, 0.6)
    assert ocr.names_agree is True
    assert ocr.name_variants == ["Kvaløy kirke"]
    assert ocr.read_confidence == pytest.approx(0.85)
