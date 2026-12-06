import json
import shutil

import httpx
import pytest

from bloom_coords import cli
from bloom_coords.pipeline import Engine

from .conftest import ENGINE_DIR, FIXTURES, Router, kaldfjord_llm, load_fixture, replay

KALDFJORD = load_fixture("kaldfjord-ocr.json")


@pytest.fixture
def home(tmp_path, monkeypatch):
    shutil.copy(ENGINE_DIR / "config.toml", tmp_path / "config.toml")
    monkeypatch.setenv("BLOOM_HOME", str(tmp_path))
    monkeypatch.setenv("BLOOM_TERRAIN", "0")
    return tmp_path


@pytest.fixture
def fake_engine(monkeypatch):
    """Patch the CLI's Engine to use a fake vision server + recorded geocoder replies."""
    state = {"llm": kaldfjord_llm(KALDFJORD["ocr"]["reads"], KALDFJORD["ocr"]["map"])}

    def factory(settings):
        router = Router(state["llm"], replay("kaldfjord-ocr.json"))
        return Engine(settings, client=httpx.Client(transport=router), sleep=lambda s: None)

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
    saved = home / "data" / "runs" / f"{data['run_id']}.json"
    assert saved.is_file()
    assert json.loads(saved.read_text(encoding="utf-8"))["best"] == best


def test_run_reports_unreachable_llm_as_json_error(home, fake_engine, capsys):
    fake_engine["llm"] = None
    code, out, _ = run_cli(
        capsys, "run", "--image", str(FIXTURES / "postcard-kaldfjord.jpg"), "--json"
    )
    assert code == 2
    assert "error" in json.loads(out)


def test_feedback_correct_then_manual_replaces_row(home, fake_engine, capsys):
    _, out, _ = run_cli(
        capsys, "run", "--image", str(FIXTURES / "postcard-kaldfjord.jpg"), "--json"
    )
    run_id = json.loads(out)["run_id"]
    assert run_cli(capsys, "feedback", "--run-id", run_id, "--correct")[0] == 0
    examples = home / "data" / "examples.jsonl"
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
    rows = {r["file"]: r for r in report["rows"]}
    assert rows["kaldfjord-ocr.json"]["hit"] is True
    assert rows["kaldfjord-ocr.json"]["source"] == "ocr-fixture"
    assert rows["postcard-kaldfjord.json"]["hit"] is True
    assert rows["missing.json"]["reason"] == "沒有同名圖片，也沒有 ocr 欄位"

    code, out, _ = run_cli(capsys, "eval", "--dir", str(d))
    assert "命中率：2/3" in out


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
