import json
from pathlib import Path

import httpx
import pytest

from bloom_coords import cli, storage
from bloom_coords.pipeline import Engine

from .conftest import Router
from .test_naming import make_result

RUN_ID = "20261206-213005-abcdef"


@pytest.fixture
def data(data_dir, monkeypatch):
    monkeypatch.setenv("BLOOM_DATA_DIR", str(data_dir))
    return data_dir


@pytest.fixture
def geo(monkeypatch):
    """Route the CLI's geocoder calls to `state["handler"]` (None = no network allowed)."""
    state: dict = {"handler": None, "requests": []}

    def fallback(request: httpx.Request) -> httpx.Response:
        state["requests"].append(request)
        if state["handler"] is None:
            raise AssertionError(f"unexpected request {request.url}")
        return state["handler"](request)

    def factory(settings):
        settings.geocode.country_filter = False
        settings.vision.double_read = False
        settings.vision.title_zoom_pass = False
        settings.wiki.wikidata = False
        settings.wiki.geosearch = False
        settings.mapcheck.enabled = False
        router = Router(None, httpx.MockTransport(fallback))
        return Engine(
            settings,
            client=httpx.Client(transport=router),
            sleep=lambda s: None,
            llm_transport=router,
        )

    monkeypatch.setattr(cli, "Engine", factory)
    return state


def seed_run(data_dir: Path, uncertain: bool = True, label: str = "Kvaløy kirke") -> dict:
    images = data_dir / "images"
    images.mkdir(parents=True, exist_ok=True)
    prefix = "未確定_" if uncertain else ""
    saved = {
        "postcard": images / f"{prefix}{label}_明信片.png",
        "map": images / f"{prefix}{label}_地圖.jpg",
    }
    for path in saved.values():
        path.write_bytes(path.name.encode("utf-8"))
    record = make_result(best_name="Kvaløy kirke", uncertain=uncertain).model_dump(mode="json")
    record["run_id"] = RUN_ID
    record["saved_images"] = {k: str(v) for k, v in saved.items()}
    runs = data_dir / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{RUN_ID}.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return saved


def feedback(capsys, *argv) -> tuple[int, dict]:
    code = cli.main(["feedback", "--run-id", RUN_ID, "--json", *argv])
    return code, json.loads(capsys.readouterr().out)


def names(data_dir: Path) -> set[str]:
    return {p.name for p in (data_dir / "images").iterdir()}


def record(data_dir: Path) -> dict:
    return json.loads((data_dir / "runs" / f"{RUN_ID}.json").read_text(encoding="utf-8"))


def test_correct_drops_uncertain_prefix(data, geo, capsys):
    seed_run(data)
    code, out = feedback(capsys, "--correct")
    assert code == 0
    assert names(data) == {"Kvaløy kirke_明信片.png", "Kvaløy kirke_地圖.jpg"}
    assert Path(out["saved_images"]["postcard"]).name == "Kvaløy kirke_明信片.png"
    assert record(data)["saved_images"] == out["saved_images"]
    assert len(out["renamed"]) == 2 and out["warnings"] == []
    assert out["example"]["saved_images"] == out["saved_images"]
    assert geo["requests"] == []


def test_correct_without_prefix_leaves_files_alone(data, geo, capsys):
    saved = seed_run(data, uncertain=False)
    code, out = feedback(capsys, "--correct")
    assert code == 0 and out["renamed"] == []
    assert out["saved_images"]["postcard"] == str(saved["postcard"])


def test_correct_does_not_overwrite_an_existing_file(data, geo, capsys):
    seed_run(data)
    older = data / "images" / "Kvaløy kirke_明信片.png"
    older.write_bytes(b"older run")
    code, out = feedback(capsys, "--correct")
    assert code == 0
    assert older.read_bytes() == b"older run"
    assert Path(out["saved_images"]["postcard"]).name == "Kvaløy kirke_明信片_2.png"


def test_new_name_renames_with_rules(data, geo, capsys):
    seed_run(data, uncertain=False)
    code, out = feedback(
        capsys, "--lat", "69.6806", "--lon", "18.7442", "--name", 'Kvaløy kyrkje: "Tromsø"'
    )
    assert code == 0
    assert names(data) == {"Kvaløy kyrkje Tromsø_明信片.png", "Kvaløy kyrkje Tromsø_地圖.jpg"}
    assert out["example"]["name"] == 'Kvaløy kyrkje: "Tromsø"'
    assert record(data)["saved_images"]["map"].endswith("Kvaløy kyrkje Tromsø_地圖.jpg")
    assert geo["requests"] == []


def test_correct_with_name_renames_too(data, geo, capsys):
    seed_run(data)
    code, _ = feedback(capsys, "--correct", "--name", "滝神社")
    assert code == 0
    assert names(data) == {"滝神社_明信片.png", "滝神社_地圖.jpg"}


def test_coordinates_only_use_reverse_geocoding(data, geo, capsys):
    seed_run(data, label="Kaldfjord Church")

    def reverse(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/reverse")
        assert request.url.params["lat"] == "69.680600"
        return httpx.Response(
            200,
            json={
                "lat": "69.6806",
                "lon": "18.7442",
                "name": "Kvaløy kirke",
                "display_name": "Kvaløy kirke, Kaldfjordvegen, Kaldfjord, Tromsø, Norge",
                "category": "amenity",
                "type": "place_of_worship",
                "address": {"country": "Norge", "country_code": "no"},
            },
        )

    geo["handler"] = reverse
    code, out = feedback(capsys, "--lat", "69.6806", "--lon", "18.7442")
    assert code == 0
    assert names(data) == {"Kvaløy kirke_明信片.png", "Kvaløy kirke_地圖.jpg"}
    assert out["example"]["name"] == "Kvaløy kirke"
    assert out["warnings"] == []
    assert len(geo["requests"]) == 1


HOUSE_50 = {
    "lat": "69.6806",
    "lon": "18.7442",
    "name": "",
    "category": "place",
    "type": "house",
    "display_name": "50, Fjordvegen, Under Eidet, Kaldfjord, Tromsø, Troms, 9107, Norge",
    "address": {
        "house_number": "50",
        "road": "Fjordvegen",
        "hamlet": "Kjoselv",
        "village": "Kaldfjord",
        "city": "Tromsø",
        "country": "Norge",
        "country_code": "no",
    },
}


@pytest.mark.parametrize(
    "poi",
    [
        httpx.Response(200, json={"error": "Unable to geocode"}),
        # a named POI 80 m away is somebody else's shop, not this landmark
        httpx.Response(200, json={"lat": "69.6813", "lon": "18.7442", "name": "Kiosk"}),
    ],
)
def test_reverse_falls_back_to_road_and_village_not_house_number(data, geo, capsys, poi):
    seed_run(data, label="Kaldfjord Church")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("layer") == "poi":
            return poi
        return httpx.Response(200, json=HOUSE_50)

    geo["handler"] = handler
    code, out = feedback(capsys, "--lat", "69.6806", "--lon", "18.7442")
    assert code == 0
    assert out["example"]["name"] == "Fjordvegen, Kjoselv"
    assert names(data) == {"Fjordvegen, Kjoselv_明信片.png", "Fjordvegen, Kjoselv_地圖.jpg"}


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, text="boom"),
        httpx.Response(200, json={"error": "Unable to geocode"}),
    ],
)
def test_reverse_failure_only_drops_prefix(data, geo, capsys, response):
    seed_run(data, label="Kaldfjord Church")
    geo["handler"] = lambda _req: response
    code, out = feedback(capsys, "--lat", "69.6806", "--lon", "18.7442")
    assert code == 0
    assert names(data) == {"Kaldfjord Church_明信片.png", "Kaldfjord Church_地圖.jpg"}
    assert out["warnings"] and "保留原檔名" in out["warnings"][0]


def test_locked_file_is_reported_not_fatal(data, geo, capsys, monkeypatch, no_retry_wait):
    saved = seed_run(data)

    def locked(src, dst):
        raise PermissionError(32, "being used by another process")

    monkeypatch.setattr(storage, "_rename_no_overwrite", locked)
    code, out = feedback(capsys, "--correct")
    assert code == 0
    assert out["renamed"] == []
    assert len(out["warnings"]) == 2 and all("改檔名失敗" in w for w in out["warnings"])
    assert saved["postcard"].is_file()
    assert record(data)["saved_images"]["postcard"] == str(saved["postcard"])
    assert (data / "examples.jsonl").is_file()


def test_missing_saved_file_is_a_warning(data, geo, capsys):
    saved = seed_run(data)
    saved["map"].unlink()
    code, out = feedback(capsys, "--correct")
    assert code == 0
    assert any("找不到已存的截圖" in w for w in out["warnings"])
    assert Path(out["saved_images"]["postcard"]).name == "Kvaløy kirke_明信片.png"
