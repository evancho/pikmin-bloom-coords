from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = re.split(r"[,，、;；\n]", value)
    elif isinstance(value, (list, tuple)):
        parts = [str(v) for v in value if v is not None]
    else:
        parts = [str(value)]
    out: list[str] = []
    for p in parts:
        t = p.strip()
        if t and t not in out:
            out.append(t)
    return out


def _confidence_value(v: Any, default: float | None) -> float | None:
    if v is None or v == "":
        return default
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x > 1.0:
        x = x / 100.0
    return max(0.0, min(1.0, x))


def _text(v: Any) -> str | None:
    if v is None:
        return None
    t = str(v).strip()
    return t or None


class NameCandidate(BaseModel):
    """One reading of the landmark: the printed name plus what the model makes of it."""

    model_config = ConfigDict(extra="ignore")

    name_original: str = ""
    name_en: str | None = None
    script: str | None = None
    language: str | None = None
    country: str | None = None
    city: str | None = None
    place_type: str | None = None
    confidence: float = 0.5
    country_confidence: float | None = None
    type_confidence: float | None = None

    @model_validator(mode="before")
    @classmethod
    def _accept_shortcuts(cls, v: Any) -> Any:
        if isinstance(v, str):
            return {"name_original": v}
        if isinstance(v, dict) and not v.get("name_original"):
            for key in ("name", "original", "name_local", "name_raw"):
                if v.get(key):
                    return {**v, "name_original": v[key]}
        return v

    @field_validator("name_original", mode="before")
    @classmethod
    def _name(cls, v: Any) -> str:
        return _text(v) or ""

    @field_validator(
        "name_en", "script", "language", "country", "city", "place_type", mode="before"
    )
    @classmethod
    def _optional_text(cls, v: Any) -> str | None:
        return _text(v)

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence(cls, v: Any) -> float:
        return _confidence_value(v, 0.5) or 0.0

    @field_validator("country_confidence", "type_confidence", mode="before")
    @classmethod
    def _optional_confidence(cls, v: Any) -> float | None:
        return _confidence_value(v, None)


class VisionRead(BaseModel):
    """What the vision model must return (and nothing else)."""

    model_config = ConfigDict(extra="ignore")

    name_raw: str = ""
    name_en: str | None = None
    script: str | None = None
    place_type: str | None = None
    locality_hints: list[str] = Field(default_factory=list)
    country_guess: str | None = None
    city_guess: str | None = None
    language_guess: str | None = None
    map_labels: list[str] = Field(default_factory=list)
    road_names: list[str] = Field(default_factory=list)
    place_names: list[str] = Field(default_factory=list)
    water_names: list[str] = Field(default_factory=list)
    terrain: list[str] = Field(default_factory=list)
    candidates: list[NameCandidate] = Field(default_factory=list)
    confidence: float = 0.5
    country_confidence: float | None = None
    type_confidence: float | None = None
    source: str | None = None

    @field_validator("name_raw", mode="before")
    @classmethod
    def _name(cls, v: Any) -> str:
        return "" if v is None else str(v).strip()

    @field_validator(
        "name_en",
        "script",
        "place_type",
        "country_guess",
        "city_guess",
        "language_guess",
        "source",
        mode="before",
    )
    @classmethod
    def _optional_text(cls, v: Any) -> str | None:
        return _text(v)

    @field_validator(
        "locality_hints",
        "map_labels",
        "road_names",
        "place_names",
        "water_names",
        "terrain",
        mode="before",
    )
    @classmethod
    def _lists(cls, v: Any) -> list[str]:
        return _as_list(v)

    @field_validator("candidates", mode="before")
    @classmethod
    def _candidates(cls, v: Any) -> Any:
        if v is None:
            return []
        if isinstance(v, (str, dict)):
            return [v]
        return v

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence(cls, v: Any) -> float:
        return _confidence_value(v, 0.5) or 0.0

    @field_validator("country_confidence", "type_confidence", mode="before")
    @classmethod
    def _optional_confidence(cls, v: Any) -> float | None:
        return _confidence_value(v, None)

    @model_validator(mode="after")
    def _fill_from_candidates(self) -> VisionRead:
        self.candidates = [c for c in self.candidates if c.name_original]
        top = self.candidates[0] if self.candidates else None
        if top is not None:
            if not self.name_raw:
                self.name_raw = top.name_original
            self.name_en = self.name_en or top.name_en
            self.script = self.script or top.script
            self.country_guess = self.country_guess or top.country
            self.city_guess = self.city_guess or top.city
            self.language_guess = self.language_guess or top.language
            self.place_type = self.place_type or top.place_type
            if self.country_confidence is None:
                self.country_confidence = top.country_confidence
            if self.type_confidence is None:
                self.type_confidence = top.type_confidence
        for label in [*self.place_names, *self.road_names, *self.water_names]:
            if label not in self.map_labels:
                self.map_labels.append(label)
        return self

    def name_forms(self) -> list[str]:
        """name_raw first, then the other candidates' original and English names."""
        out: list[str] = []
        for n in [
            self.name_raw,
            *(c.name_original for c in self.candidates),
            self.name_en or "",
            *(c.name_en or "" for c in self.candidates),
        ]:
            if n and n not in out:
                out.append(n)
        return out


class Place(BaseModel):
    name: str
    country: str | None
    lat: float
    lon: float
    maps_url: str
    confidence: float
    reasons: list[str]


class OcrSummary(BaseModel):
    reads: list[VisionRead]
    map: VisionRead | None = None
    names_agree: bool
    name_variants: list[str]
    read_confidence: float
    source: str = "llm"


class RunResult(BaseModel):
    run_id: str
    created_at: str
    input: dict[str, str | None]
    ocr: OcrSummary
    queries: list[str]
    best: Place | None
    alternatives: list[Place]
    uncertain: bool
    uncertain_reason: str | None
    saved_images: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


@dataclass
class Candidate:
    provider: str
    query: str
    rank: int
    name: str
    display_name: str
    lat: float
    lon: float
    osm_key: str = ""
    osm_value: str = ""
    country_code: str = ""
    country: str = ""
    address: dict[str, str] = field(default_factory=dict)

    @property
    def source_key(self) -> tuple[str, str]:
        return (self.provider, self.query)
