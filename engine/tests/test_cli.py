import json
import shutil
from pathlib import Path

import httpx
import pytest

from bloom_coords import cli
from bloom_coords.pipeline import Engine

from .conftest import FIXTURES, Router, kaldfjord_llm, load_fixture, replay

KALDFJORD = load_fixture("kaldfjord-ocr.json")


@pytest.fixture
def home(data_dir, monkeypatch):
    """The data folder the CLI writes to (via BLOOM_DATA_DIR); has CJK and spaces."""
    monkeypatch.setenv("BLOOM_DATA_DIR", str(data_dir))
    monkeypatch.setenv("BLOOM_TERRAIN", "0")
    return data_dir


@pytest.fixture
def fake_engine(monkeypatch):
    """Patch the CLI's Engine to use a fake vision server + recorded geocoder replies."""
    state: dict = {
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
    return state


def run_cli(capsys, *argv):
    code = cli.main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_run_json_outputs_spec_fields_and_saves_run(home, fake_engine, capsys):
    code, out, _ = run_cli(
        capsys,
        "run",
        "--image",
        str(FIXTURES / "postcard-kaldfjord.jpg"),
        "--map",
        str(FIXTURES / "map-kaldfjord.jpg"),
        "--json",
    )
    assert code == 0
    data = json.loads(out)
    for key in ("run_id", "ocr", "best", "alternatives", "uncertain", "uncertain_reason"):
        assert key in data
    assert len(data["ocr"]["reads"]) == 2
    best = data["best"]
    assert set(best) == {"name", "country", "lat", "lon", "maps_url", "confidence", "reasons"}
    assert best["name"] == "Kvaløy kirke"
    assert abs(best["lat"] - 69.6806) < 0.001 and abs(best["lon"] - 18.7442) < 0.001
    assert best["maps_url"] == f"https://www.google.com/maps?q={best['lat']:.5f},{best['lon']:.5f}"
    assert len(data["alternatives"]) == 2
    saved = home / "runs" / f"{data['run_id']}.json"
    assert saved.is_file()
    record = json.loads(saved.read_text(encoding="utf-8"))
    assert record["best"] == best
    assert record["saved_images"] == data["saved_images"]


def test_run_saves_screenshots_named_after_landmark(home, fake_engine, capsys):
    postcard = FIXTURES / "postcard-kaldfjord.jpg"
    argv = ["run", "--image", str(postcard), "--map", str(FIXTURES / "map-kaldfjord.jpg")]
    _, out, _ = run_cli(capsys, *argv, "--json")
    saved = json.loads(out)["saved_images"]
    assert saved == {
        "postcard": str(home / "images" / "Kvaløy kirke_明信片.jpg"),
        "map": str(home / "images" / "Kvaløy kirke_地圖.jpg"),
    }
    assert Path(saved["postcard"]).read_bytes() == postcard.read_bytes()

    _, out, _ = run_cli(capsys, *argv, "--json")
    assert Path(json.loads(out)["saved_images"]["postcard"]).name == "Kvaløy kirke_明信片_2.jpg"

    _, out, _ = run_cli(capsys, *argv, "--json", "--no-save-image")
    assert json.loads(out)["saved_images"] == {}
    assert len(list((home / "images").iterdir())) == 4

    _, out, _ = run_cli(capsys, *argv)
    assert "截圖已存：" in out and "Kvaløy kirke_明信片_3.jpg" in out


def test_run_reports_unreachable_llm_as_json_error(home, fake_engine, capsys):
    fake_engine["llm"] = None
    code, out, _ = run_cli(
        capsys, "run", "--image", str(FIXTURES / "postcard-kaldfjord.jpg"), "--json"
    )
    assert code == 2
    assert "error" in json.loads(out)


def test_run_json_error_carries_status_body_and_base_url(home, fake_engine, capsys):
    fake_engine["llm"] = lambda request: httpx.Response(502, text="Bad Gateway (proxy)")
    code, out, _ = run_cli(
        capsys, "run", "--image", str(FIXTURES / "postcard-kaldfjord.jpg"), "--json"
    )
    assert code == 2
    data = json.loads(out)
    assert "HTTP 502" in data["error"] and "base_url=http://127.0.0.1:8080/v1" in data["error"]
    assert data["vision"]["status_code"] == 502
    assert data["vision"]["body"] == "Bad Gateway (proxy)"
    assert data["vision"]["base_url"] == "http://127.0.0.1:8080/v1"
    assert data["vision"]["attempts"] == 4


def test_run_warns_when_one_read_fails(home, fake_engine, capsys):
    good = fake_engine["llm"]

    def flaky(request: httpx.Request) -> httpx.Response:
        if b"Transcribe the caption card" in request.content:
            return httpx.Response(503, text="Loading model")
        return good(request)

    fake_engine["llm"] = flaky
    code, out, _ = run_cli(
        capsys, "run", "--image", str(FIXTURES / "postcard-kaldfjord.jpg"), "--json"
    )
    assert code == 0
    data = json.loads(out)
    assert len(data["ocr"]["reads"]) == 1
    warning = next(w for w in data["warnings"] if "HTTP 503" in w)
    assert "Loading model" in warning and "base_url=http://127.0.0.1:8080/v1" in warning


def test_feedback_correct_then_manual_replaces_row(home, fake_engine, capsys):
    _, out, _ = run_cli(
        capsys, "run", "--image", str(FIXTURES / "postcard-kaldfjord.jpg"), "--json"
    )
    run_id = json.loads(out)["run_id"]
    assert run_cli(capsys, "feedback", "--run-id", run_id, "--correct")[0] == 0
    examples = home / "examples.jsonl"
    rows = [json.loads(x) for x in examples.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["name"] == "Kvaløy kirke" and rows[0]["source"] == "correct"

    code, _, _ = run_cli(
        capsys,
        "feedback",
        "--run-id",
        run_id,
        "--lat",
        "69.68",
        "--lon",
        "18.74",
        "--name",
        "Kvaløy kirke (manual)",
    )
    assert code == 0
    rows = [json.loads(x) for x in examples.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    assert rows[0]["lat"] == 69.68 and rows[0]["source"] == "manual"


def test_feedback_unknown_run(home, capsys):
    code, _, err = run_cli(capsys, "feedback", "--run-id", "nope", "--correct")
    assert code == 2
    assert "找不到" in err


def test_eval_reports_hit_rate_and_errors(home, fake_engine, tmp_path, capsys):
    d = tmp_path / "fx"
    d.mkdir()
    shutil.copy(FIXTURES / "kaldfjord-ocr.json", d)
    for name in ("postcard-kaldfjord.jpg", "postcard-kaldfjord.json", "map-kaldfjord.jpg"):
        shutil.copy(FIXTURES / name, d)
    (d / "missing.json").write_text('{"name": "x", "lat": 1, "lon": 2}', encoding="utf-8")

    code, out, _ = run_cli(capsys, "eval", "--dir", str(d), "--json")
    assert code == 0
    report = json.loads(out)
    assert report["total"] == 3
    assert report["hits"] == 2
    assert report["hits_10km"] == 2
    assert "hit_rate_10km" in report
    rows = {r["file"]: r for r in report["rows"]}
    assert rows["kaldfjord-ocr.json"]["hit"] is True
    assert rows["kaldfjord-ocr.json"]["source"] == "ocr-fixture"
    assert rows["kaldfjord-ocr.json"]["top3"]
    assert rows["postcard-kaldfjord.json"]["hit"] is True
    assert rows["missing.json"]["reason"] == "沒有同名圖片，也沒有 ocr 欄位"

    code, out, _ = run_cli(capsys, "eval", "--dir", str(d))
    assert "命中率（1 km）：2/3" in out
    assert "前 3 名：" in out


def test_eval_marks_vision_failures(home, fake_engine, tmp_path, capsys):
    fake_engine["llm"] = None
    d = tmp_path / "fx"
    d.mkdir()
    for name in ("postcard-kaldfjord.jpg", "postcard-kaldfjord.json", "map-kaldfjord.jpg"):
        shutil.copy(FIXTURES / name, d)
    code, out, _ = run_cli(capsys, "eval", "--dir", str(d), "--json")
    row = json.loads(out)["rows"][0]
    assert row["hit"] is False
    assert row["reason"].startswith("讀圖失敗")


def test_shipped_fixtures_are_well_formed():
    for path in FIXTURES.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert {"name", "lat", "lon"} <= set(data), path.name
        has_image = any(path.with_suffix(e).is_file() for e in (".jpg", ".png", ".jpeg", ".webp"))
        assert has_image or "ocr" in data, path.name
        if data.get("map"):
            assert (FIXTURES / data["map"]).is_file()
