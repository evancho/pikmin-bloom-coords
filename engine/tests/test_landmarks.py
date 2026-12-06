"""Local landmark library + few-shot selection."""

import json

import httpx

from bloom_coords import cli
from bloom_coords.examples import select_fewshot
from bloom_coords.landmarks import (
    Landmark,
    load_landmarks,
    match_landmarks,
    name_similarity,
    upsert_landmark,
)
from bloom_coords.models import VisionRead
from bloom_coords.pipeline import Engine
from bloom_coords.scoring import haversine_km

from .conftest import FIXTURES, Router, kaldfjord_llm, load_fixture, replay

KALDFJORD = load_fixture("kaldfjord-ocr.json")


def test_name_similarity_handles_cjk_and_word_order():
    assert name_similarity("Kvaløy kirke", "Kvaloy kirke") >= 90
    assert name_similarity("Kaldfjord Church", "Church Kaldfjord") >= 85
    assert name_similarity("ニシハマ", "ニシ浜") >= 85
    assert name_similarity("Bielice", "Warsaw") < 60


def test_upsert_merges_nearby_and_moves_corrected_run(tmp_path):
    path = tmp_path / "landmarks.jsonl"
    first = upsert_landmark(
        path,
        Landmark(
            name="Kvaløy kirke",
            lat=69.6806,
            lon=18.7442,
            aliases=["Kaldfjord Church"],
            name_raw="Kaldfjord Church",
            country="Norway",
            country_code="no",
            place_type="church",
            run_ids=["run-a"],
        ),
    )
    assert first.confirmations == 1
    second = upsert_landmark(
        path,
        Landmark(
            name="Kvaløy kirke",
            lat=69.6807,
            lon=18.7443,
            aliases=["Kvaløy Church"],
            name_raw="Kaldfjord Church",
            country="Norway",
            country_code="no",
            place_type="church",
            run_ids=["run-b"],
        ),
    )
    assert second.confirmations == 2
    assert set(second.aliases) >= {"Kaldfjord Church", "Kvaløy Church"}
    assert len(load_landmarks(path)) == 1

    # Correcting run-a to a different place removes it from the old entry.
    upsert_landmark(
        path,
        Landmark(
            name="Somewhere else",
            lat=60.0,
            lon=10.0,
            run_ids=["run-a"],
            country_code="no",
        ),
    )
    entries = load_landmarks(path)
    assert len(entries) == 2
    church = next(e for e in entries if e.name == "Kvaløy kirke")
    assert church.run_ids == ["run-b"]


def test_match_landmarks_boosts_candidate(settings, data_dir):
    upsert_landmark(
        settings.landmarks_path,
        Landmark(
            name="Kvaløy kirke",
            lat=69.6806,
            lon=18.7442,
            aliases=["Kaldfjord Church"],
            name_raw="Kaldfjord Church",
            country="Norway",
            country_code="no",
            place_type="church",
            run_ids=["seed"],
        ),
    )
    hits = match_landmarks(
        load_landmarks(settings.landmarks_path),
        ["Kaldfjord Church"],
        "no",
        85.0,
    )
    assert hits and hits[0][1] >= 0.85

    settings.terrain.enabled = False
    settings.learning.landmarks = True
    router = Router(
        kaldfjord_llm(KALDFJORD["ocr"]["reads"], KALDFJORD["ocr"]["map"]),
        replay("kaldfjord-ocr.json"),
    )
    engine = Engine(
        settings,
        client=httpx.Client(transport=router),
        sleep=lambda _s: None,
        llm_transport=router,
    )
    # Disable providers that aren't on the tape, but keep landmarks.
    settings.geocode.country_filter = False
    settings.wiki.wikidata = False
    settings.wiki.geosearch = False
    settings.mapcheck.enabled = False
    from bloom_coords.evaluate import _ocr_from_fixture

    located = engine.locate(_ocr_from_fixture(KALDFJORD, settings.scoring.disagreement_penalty))
    assert any(c.provider == "landmarks" for c in located.candidates)
    assert located.clusters[0].features.get("landmark") is not None
    assert haversine_km(located.result.best.lat, located.result.best.lon, 69.6806, 18.7442) <= 1.0


def test_feedback_writes_landmarks_jsonl(data_dir, monkeypatch, capsys):
    state = {
        "llm": kaldfjord_llm(KALDFJORD["ocr"]["reads"], KALDFJORD["ocr"]["map"]),
        "fallback": replay("kaldfjord-ocr.json"),
    }

    def factory(settings):
        settings.geocode.country_filter = False
        settings.vision.double_read = False
        settings.vision.title_zoom_pass = False
        settings.wiki.wikidata = False
        settings.wiki.geosearch = False
        settings.mapcheck.enabled = False
        router = Router(state["llm"], state["fallback"])
        return Engine(
            settings,
            client=httpx.Client(transport=router),
            sleep=lambda s: None,
            llm_transport=router,
        )

    monkeypatch.setattr(cli, "Engine", factory)
    monkeypatch.setenv("BLOOM_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BLOOM_TERRAIN", "0")
    code = cli.main(["run", "--image", str(FIXTURES / "postcard-kaldfjord.jpg"), "--json"])
    assert code == 0
    run_id = json.loads(capsys.readouterr().out)["run_id"]
    code = cli.main(["feedback", "--run-id", run_id, "--correct", "--json"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["landmark"]["name"] == "Kvaløy kirke"
    assert (data_dir / "landmarks.jsonl").is_file()
    rows = [
        json.loads(line)
        for line in (data_dir / "landmarks.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert rows[0]["aliases"] or rows[0]["name_raw"]


def test_select_fewshot_prefers_same_country_and_type():
    rows = [
        {
            "name": "A",
            "name_raw": "Foo Church",
            "country_code": "no",
            "place_type": "church",
            "language": "en",
        },
        {
            "name": "B",
            "name_raw": "Bar Park",
            "country_code": "jp",
            "place_type": "park",
            "language": "ja",
        },
        {
            "name": "C",
            "name_raw": "Kaldfjord kirke",
            "country_code": "no",
            "place_type": "church",
            "language": "no",
        },
    ]
    read = VisionRead(
        name_raw="Kaldfjord Church",
        place_type="church",
        country_guess="Norway",
        language_guess="en",
        confidence=0.9,
    )
    chosen = select_fewshot(rows, read, 2)
    assert [c["name"] for c in chosen] == ["C", "A"]
