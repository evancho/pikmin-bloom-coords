from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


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


class VisionRead(BaseModel):
    """What the vision model must return (and nothing else)."""

    model_config = ConfigDict(extra="ignore")

    name_raw: str = ""
    place_type: str | None = None
    locality_hints: list[str] = Field(default_factory=list)
    country_guess: str | None = None
    language_guess: str | None = None
    map_labels: list[str] = Field(default_factory=list)
    terrain: list[str] = Field(default_factory=list)
    confidence: float = 0.5

    @field_validator("name_raw", mode="before")
    @classmethod
    def _name(cls, v: Any) -> str:
        return "" if v is None else str(v).strip()

    @field_validator("place_type", "country_guess", "language_guess", mode="before")
    @classmethod
    def _optional_text(cls, v: Any) -> str | None:
        if v is None:
            return None
        t = str(v).strip()
        return t or None

    @field_validator("locality_hints", "map_labels", "terrain", mode="before")
    @classmethod
    def _lists(cls, v: Any) -> list[str]:
        return _as_list(v)

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence(cls, v: Any) -> float:
        if v is None or v == "":
            return 0.5
        x = float(v)
        if x > 1.0:
            x = x / 100.0
        return max(0.0, min(1.0, x))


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
