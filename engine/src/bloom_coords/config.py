from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class Weights(BaseModel):
    name: float = 0.25
    type: float = 0.10
    country: float = 0.10
    locality: float = 0.20
    map: float = 0.15
    terrain: float = 0.05
    agreement: float = 0.15
    map_names: float = 0.15
    examples: float = 0.10
    landmark: float = 0.35


class ScoringConfig(BaseModel):
    cluster_radius_km: float = 2.0
    disagreement_penalty: float = 0.6
    margin_full: float = 0.10
    uncertain_threshold: float = 0.6
    map_decay_km: float = 10.0
    example_same_place_km: float = 2.0
    example_same_region_km: float = 50.0
    single_read_name_factor: float = 0.9


class LearningConfig(BaseModel):
    landmarks: bool = True
    landmark_min_similarity: float = 85.0
    landmark_radius_km: float = 1.0
    fewshot: int = 4


class WikiConfig(BaseModel):
    wikidata: bool = True
    wikidata_url: str = "https://www.wikidata.org/w/api.php"
    wikipedia_url: str = "https://{lang}.wikipedia.org/w/api.php"
    geosearch: bool = True
    geosearch_radius_m: int = 2000
    geosearch_top_clusters: int = 3
    max_names: int = 2
    results_per_query: int = 5
    min_interval_s: float = 0.5
    timeout_s: float = 20.0


class MapCheckConfig(BaseModel):
    enabled: bool = True
    radius_m: int = 2000
    top_clusters: int = 5
    max_labels: int = 12
    timeout_s: float = 60.0


class GeocodeConfig(BaseModel):
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    photon_url: str = "https://photon.komoot.io"
    user_agent: str = "bloom-coords/0.1 (personal use)"
    nominatim_min_interval_s: float = 1.0
    max_queries: int = 12
    results_per_query: int = 5
    map_anchor_labels: int = 3
    country_filter: bool = True
    country_filter_min_confidence: float = 0.6
    cache_days: float = 30
    cache_busy_timeout_s: float = 5.0
    cache_retries: int = 3
    timeout_s: float = 20.0


class TerrainConfig(BaseModel):
    enabled: bool = True
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    radius_m: int = 2000
    top_clusters: int = 3
    timeout_s: float = 30.0


class VisionConfig(BaseModel):
    base_url: str = "http://127.0.0.1:8080/v1"
    model: str = ""
    api_key: str = Field(default="", repr=False)
    max_long_edge: int = 1600
    timeout_s: float = 180.0
    retries: int = 3
    retry_backoff_s: float = 1.0
    temperature: float = 0.0
    double_read: bool = True
    second_temperature: float = 0.7
    caption_crop_second_pass: bool = True
    title_zoom_pass: bool = True
    title_zoom: float = 2.0
    zoom_max_long_edge: int = 2400
    json_mode: bool = True


class ConfigError(Exception):
    pass


class DataDirError(ConfigError):
    pass


LOCAL_CONFIG_NAME = "config.local.toml"

MISSING_DATA_DIR = (
    "還沒設定資料夾（存放截圖、回報、執行紀錄和快取的地方，必須在 repo 外面）。\n"
    "請用以下任一種方式指定：\n"
    '  1. 命令列參數：--data-dir "D:\\某個資料夾\\bloom-coords"\n'
    '  2. 環境變數：setx BLOOM_DATA_DIR "D:\\某個資料夾\\bloom-coords"（之後新開的視窗生效）\n'
    "  3. 設定檔：把 engine/config.local.example.toml 複製成 engine/config.local.toml，"
    "填入 data_dir"
)


class Settings(BaseModel):
    home: Path
    data_dir: Path | None = None
    data_dir_source: str | None = None
    weights: Weights = Weights()
    scoring: ScoringConfig = ScoringConfig()
    geocode: GeocodeConfig = GeocodeConfig()
    terrain: TerrainConfig = TerrainConfig()
    vision: VisionConfig = VisionConfig()
    learning: LearningConfig = LearningConfig()
    wiki: WikiConfig = WikiConfig()
    mapcheck: MapCheckConfig = MapCheckConfig()

    def require_data_dir(self) -> Path:
        if self.data_dir is None:
            raise DataDirError(MISSING_DATA_DIR)
        return self.data_dir

    def ensure_data_dir(self) -> Path:
        path = self.require_data_dir()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DataDirError(
                f"無法建立資料夾 {path}（來自 {self.data_dir_source}）：{exc}"
            ) from exc
        return path

    @property
    def runs_dir(self) -> Path:
        return self.require_data_dir() / "runs"

    @property
    def images_dir(self) -> Path:
        return self.require_data_dir() / "images"

    @property
    def examples_path(self) -> Path:
        return self.require_data_dir() / "examples.jsonl"

    @property
    def cache_path(self) -> Path:
        return self.require_data_dir() / "cache.sqlite"

    @property
    def landmarks_path(self) -> Path:
        return self.require_data_dir() / "landmarks.jsonl"

    @property
    def eval_dir(self) -> Path:
        return self.require_data_dir() / "eval"


def _engine_root() -> Path | None:
    root = Path(__file__).resolve().parents[2]
    return root if (root / "pyproject.toml").is_file() else None


def default_home() -> Path:
    """BLOOM_HOME, else the engine/ folder of a source checkout, else the cwd."""
    env = os.environ.get("BLOOM_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return _engine_root() or Path.cwd()


def _protected_root() -> Path | None:
    """The git checkout holding this package; runtime data must never land inside it."""
    root = _engine_root()
    if root is None:
        return None
    return root.parent if (root.parent / ".git").exists() else root


_URL = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


def _clean_path(value: str | os.PathLike[str], base: Path, source: str) -> Path | None:
    text = os.path.expandvars(str(value)).strip().strip('"').strip("'").strip()
    if not text:
        return None
    if _URL.match(text):
        raise DataDirError(
            f"資料夾（來自 {source}）是網址：{text}\n"
            "分享連結（例如 1drv.ms）不能直接當資料夾用，請改用它在電腦上同步後的路徑，"
            "例如 OneDrive 資料夾裡對應的 D:\\...\\bloom-coords。\n"
            "還沒同步的話：在 OneDrive 網頁打開這個分享資料夾，按「新增捷徑到我的檔案」，"
            "電腦上的 OneDrive 資料夾就會出現它。"
        )
    path = Path(text).expanduser()
    return path if path.is_absolute() else (base / path).absolute()


def _check_outside_repo(path: Path, source: str) -> None:
    root = _protected_root()
    if root is None:
        return
    if path.resolve().is_relative_to(root.resolve()):
        raise DataDirError(
            f"資料夾 {path}（來自 {source}）在 repo 裡面；這是公開 repo，"
            "請改到 repo 外面的位置。\n\n" + MISSING_DATA_DIR
        )


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        hint = ""
        if path.name == LOCAL_CONFIG_NAME:
            hint = (
                "\nWindows 路徑請用單引號，例如 data_dir = 'D:\\資料夾\\bloom-coords'，"
                "或把 \\ 改成 /。"
            )
        raise ConfigError(f"設定檔格式錯誤：{path}：{exc}{hint}") from exc


def _deep_merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


_ENV_OVERRIDES: list[tuple[str, tuple[str, str]]] = [
    ("BLOOM_LLM_BASE_URL", ("vision", "base_url")),
    ("BLOOM_LLM_MODEL", ("vision", "model")),
    ("BLOOM_LLM_API_KEY", ("vision", "api_key")),
    ("BLOOM_LLM_TIMEOUT", ("vision", "timeout_s")),
    ("BLOOM_USER_AGENT", ("geocode", "user_agent")),
    ("BLOOM_NOMINATIM_URL", ("geocode", "nominatim_url")),
    ("BLOOM_PHOTON_URL", ("geocode", "photon_url")),
    ("BLOOM_OVERPASS_URL", ("terrain", "overpass_url")),
    ("BLOOM_TERRAIN", ("terrain", "enabled")),
]


def load_settings(
    home: Path | None = None,
    config_path: Path | None = None,
    data_dir: str | os.PathLike[str] | None = None,
) -> Settings:
    """Load config.toml, then config.local.toml, then BLOOM_* env vars.

    The data folder comes from `data_dir` (the --data-dir flag), else BLOOM_DATA_DIR,
    else `data_dir` in config.local.toml; with none of these it stays unset and any
    attempt to use it raises DataDirError instead of falling back into the repo.
    """
    home = home or default_home()
    raw: dict[str, Any] = {}
    path = config_path or (
        Path(os.environ["BLOOM_CONFIG"]) if os.environ.get("BLOOM_CONFIG") else home / "config.toml"
    )
    if path.is_file():
        raw = _read_toml(path)
    raw.pop("data_dir", None)
    local_path = home / LOCAL_CONFIG_NAME
    local: dict[str, Any] = _read_toml(local_path) if local_path.is_file() else {}
    local_data_dir = local.pop("data_dir", None)
    raw = _deep_merge(raw, local)

    resolved: Path | None = None
    source: str | None = None
    for value, src, base in (
        (data_dir, "--data-dir", Path.cwd()),
        (os.environ.get("BLOOM_DATA_DIR"), "BLOOM_DATA_DIR", Path.cwd()),
        (local_data_dir, str(local_path), home),
    ):
        if value is not None and (resolved := _clean_path(value, base, src)) is not None:
            source = src
            break
    if resolved is not None and source is not None:
        _check_outside_repo(resolved, source)

    for env, (section, key) in _ENV_OVERRIDES:
        value = os.environ.get(env)
        if value is None or value == "":
            continue
        if key == "enabled":
            value = value.strip().lower() not in {"0", "false", "no", "off"}
        raw = _deep_merge(raw, {section: {key: value}})
    return Settings(home=home, data_dir=resolved, data_dir_source=source, **raw)
