import json

import pytest

from bloom_coords import cli
from bloom_coords.config import ConfigError, DataDirError, load_settings

from .conftest import ENGINE_DIR, FIXTURES


def _home(tmp_path, local: str | None = None):
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text(
        (ENGINE_DIR / "config.toml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    if local is not None:
        (home / "config.local.toml").write_text(local, encoding="utf-8")
    return home


def test_missing_data_dir_raises_with_setup_help(tmp_path):
    s = load_settings(home=_home(tmp_path))
    assert s.data_dir is None
    with pytest.raises(DataDirError) as err:
        s.ensure_data_dir()
    msg = str(err.value)
    for hint in ("--data-dir", "BLOOM_DATA_DIR", "config.local.toml"):
        assert hint in msg
    with pytest.raises(DataDirError):
        _ = s.runs_dir


def test_cli_without_data_dir_fails_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BLOOM_HOME", str(_home(tmp_path)))
    code = cli.main(["run", "--image", str(FIXTURES / "postcard-kaldfjord.jpg"), "--json"])
    assert code == 2
    assert "BLOOM_DATA_DIR" in json.loads(capsys.readouterr().out)["error"]
    assert not (ENGINE_DIR / "data").exists()

    for argv in (["feedback", "--run-id", "x", "--correct"], ["eval", "--dir", str(FIXTURES)]):
        assert cli.main(argv) == 2
        assert "BLOOM_DATA_DIR" in capsys.readouterr().err


def test_precedence_flag_then_env_then_local_file(tmp_path, monkeypatch):
    from_file = tmp_path / "從設定檔"
    from_env = tmp_path / "從 環境變數"
    from_flag = tmp_path / "從 命令列"
    home = _home(tmp_path, f"data_dir = '{from_file}'\n")

    s = load_settings(home=home)
    assert s.data_dir == from_file and s.data_dir_source.endswith("config.local.toml")

    monkeypatch.setenv("BLOOM_DATA_DIR", str(from_env))
    s = load_settings(home=home)
    assert s.data_dir == from_env and s.data_dir_source == "BLOOM_DATA_DIR"

    s = load_settings(home=home, data_dir=str(from_flag))
    assert s.data_dir == from_flag and s.data_dir_source == "--data-dir"


def test_env_value_with_quotes_and_blank_values(tmp_path, monkeypatch):
    target = tmp_path / "with space 中文"
    monkeypatch.setenv("BLOOM_DATA_DIR", f'"{target}"')
    assert load_settings(home=_home(tmp_path)).data_dir == target
    monkeypatch.setenv("BLOOM_DATA_DIR", "   ")
    assert load_settings(home=tmp_path / "home").data_dir is None


@pytest.mark.parametrize(
    "url",
    [
        "https://1drv.ms/f/c/0123456789abcdef/SomeShareToken",
        "https://onedrive.live.com/?id=ABC",
        "file:///D:/OneDrive/bloom-coords",
    ],
)
def test_share_links_are_refused_with_sync_path_hint(tmp_path, monkeypatch, url):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(DataDirError) as err:
        load_settings(home=_home(tmp_path), data_dir=url)
    assert "同步" in str(err.value)
    monkeypatch.setenv("BLOOM_DATA_DIR", url)
    with pytest.raises(DataDirError):
        load_settings(home=tmp_path / "home")
    assert not any(p.name.endswith(":") for p in tmp_path.iterdir())


def test_local_file_can_override_other_settings(tmp_path):
    home = _home(tmp_path, "data_dir = ''\n[vision]\nmodel = 'local-vl'\n")
    s = load_settings(home=home)
    assert s.data_dir is None
    assert s.vision.model == "local-vl"


def test_local_file_with_unescaped_backslashes_explains_quotes(tmp_path):
    home = _home(tmp_path, 'data_dir = "D:\\Some Folder\\bloom-coords"\n')
    with pytest.raises(ConfigError) as err:
        load_settings(home=home)
    assert "單引號" in str(err.value)


def test_data_dir_inside_repo_is_refused(tmp_path):
    with pytest.raises(DataDirError) as err:
        load_settings(home=_home(tmp_path), data_dir=str(ENGINE_DIR / "data"))
    assert "repo" in str(err.value)
    assert not (ENGINE_DIR / "data").exists()


def test_cjk_and_space_path_round_trip(tmp_path, monkeypatch, capsys):
    """run + feedback with a OneDrive-style folder name (CJK, spaces)."""
    import httpx

    from bloom_coords.pipeline import Engine

    from .conftest import Router, kaldfjord_llm, load_fixture, replay

    kald = load_fixture("kaldfjord-ocr.json")
    data = tmp_path / "OneDrive" / "Chi 圖片 資料夾" / "bloom-coords"

    def factory(settings):
        settings.geocode.country_filter = False
        settings.vision.double_read = False
        settings.vision.title_zoom_pass = False
        settings.wiki.wikidata = False
        settings.wiki.geosearch = False
        settings.mapcheck.enabled = False
        router = Router(
            kaldfjord_llm(kald["ocr"]["reads"], kald["ocr"]["map"]), replay("kaldfjord-ocr.json")
        )
        return Engine(
            settings,
            client=httpx.Client(transport=router),
            sleep=lambda s: None,
            llm_transport=router,
        )

    monkeypatch.setattr(cli, "Engine", factory)
    monkeypatch.setenv("BLOOM_TERRAIN", "0")
    code = cli.main(
        [
            "run",
            "--data-dir",
            str(data),
            "--image",
            str(FIXTURES / "postcard-kaldfjord.jpg"),
            "--json",
        ]
    )
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert (data / "runs" / f"{result['run_id']}.json").is_file()
    assert (data / "cache.sqlite").is_file()
    assert (data / "images" / "Kvaløy kirke_明信片.jpg").is_file()
    assert (
        cli.main(["feedback", "--data-dir", str(data), "--run-id", result["run_id"], "--correct"])
        == 0
    )
    row = json.loads((data / "examples.jsonl").read_text(encoding="utf-8"))
    assert row["name"] == "Kvaløy kirke"
