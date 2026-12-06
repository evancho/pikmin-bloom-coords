from __future__ import annotations

import os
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
    examples: float = 0.10


class ScoringConfig(BaseModel):
    cluster_radius_km: float = 2.0
    disagreement_penalty: float = 0.6
    margin_full: float = 0.10
    uncertain_threshold: float = 0.6
    map_decay_km: float = 10.0
    example_same_place_km: float = 2.0
    example_same_region_km: float = 50.0


class GeocodeConfig(BaseModel):
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    photon_url: str = "https://photon.komoot.io"
    user_agent: str = "bloom-coords/0.1 (personal use)"
    nominatim_min_interval_s: float = 1.0
    max_queries: int = 12
    results_per_query: int = 5
    map_anchor_labels: int = 3
    cache_days: float = 30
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
    temperature: float = 0.0
    caption_crop_second_pass: bool = True
    json_mode: bool = True


class Settings(BaseModel):
    home: Path
    weights: Weights = Weights()
    scoring: ScoringConfig = ScoringConfig()
    geocode: GeocodeConfig = GeocodeConfig()
    terrain: TerrainConfig = TerrainConfig()
    vision: VisionConfig = VisionConfig()

    @property
    def data_dir(self) -> Path:
        return self.home / "data"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def examples_path(self) -> Path:
        return self.data_dir / "examples.jsonl"

    @property
    def cache_path(self) -> Path:
        return self.data_dir / "cache.sqlite"


def default_home() -> Path:
    """BLOOM_HOME, else the engine/ folder of a source checkout, else the cwd."""
    env = os.environ.get("BLOOM_HOME")
    if env:
        return Path(env).expanduser().resolve()
    engine_root = Path(__file__).resolve().parents[2]
    if (engine_root / "pyproject.toml").is_file():
        return engine_root
    return Path.cwd()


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


def load_settings(home: Path | None = None, config_path: Path | None = None) -> Settings:
    home = home or default_home()
    raw: dict[str, Any] = {}
    path = config_path or (
        Path(os.environ["BLOOM_CONFIG"]) if os.environ.get("BLOOM_CONFIG") else home / "config.toml"
    )
    if path.is_file():
        with path.open("rb") as fh:
            raw = tomllib.load(fh)
    for env, (section, key) in _ENV_OVERRIDES:
        value = os.environ.get(env)
        if value is None or value == "":
            continue
        if key == "enabled":
            value = value.strip().lower() not in {"0", "false", "no", "off"}
        raw = _deep_merge(raw, {section: {key: value}})
    return Settings(home=home, **raw)
