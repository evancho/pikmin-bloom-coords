"""Local landmark library (landmarks.jsonl in the data folder), filled by `feedback`.

Every confirmed or corrected answer becomes an entry with its name, aliases (what the
vision model read, the English name, ...), country and coordinates. `run` looks the read
names up here first; a hit is added as a candidate and gets a large bonus.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from .models import Candidate
from .scoring import haversine_km
from .storage import atomic_write_text
from .text import clean_name, has_cjk, norm_key

MERGE_KM = 0.3


@dataclass
class Landmark:
    name: str
    lat: float
    lon: float
    aliases: list[str] = field(default_factory=list)
    name_raw: str = ""
    name_en: str = ""
    country: str = ""
    country_code: str = ""
    place_type: str = ""
    locality_hints: list[str] = field(default_factory=list)
    run_ids: list[str] = field(default_factory=list)
    confirmations: int = 1
    updated_at: str = ""
    source: str = "landmarks"

    def forms(self) -> list[str]:
        out: list[str] = []
        for n in [self.name, self.name_raw, self.name_en, *self.aliases]:
            n = clean_name(n or "")
            if n and n not in out:
                out.append(n)
        return out

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Landmark:
        return cls(
            name=str(row.get("name") or ""),
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            aliases=[str(a) for a in row.get("aliases") or [] if a],
            name_raw=str(row.get("name_raw") or ""),
            name_en=str(row.get("name_en") or ""),
            country=str(row.get("country") or ""),
            country_code=str(row.get("country_code") or "").lower(),
            place_type=str(row.get("place_type") or ""),
            locality_hints=[str(h) for h in row.get("locality_hints") or [] if h],
            run_ids=[str(r) for r in row.get("run_ids") or [] if r],
            confirmations=int(row.get("confirmations") or 1),
            updated_at=str(row.get("updated_at") or ""),
        )

    def to_row(self) -> dict[str, Any]:
        row = asdict(self)
        row.pop("source")
        return row


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def load_landmarks(
    landmarks_path: Path, examples_path: Path | None = None, exclude_run_id: str | None = None
) -> list[Landmark]:
    """landmarks.jsonl, plus examples.jsonl rows it does not cover yet (older feedback).

    `exclude_run_id` leaves out what a run itself taught (for a fair eval of that run).
    """
    out: list[Landmark] = []
    for row in _read_jsonl(landmarks_path):
        try:
            lm = Landmark.from_row(row)
        except (KeyError, TypeError, ValueError):
            continue
        if exclude_run_id and exclude_run_id in lm.run_ids:
            lm.run_ids = [r for r in lm.run_ids if r != exclude_run_id]
            if not lm.run_ids:
                continue
        out.append(lm)
    if examples_path is None:
        return out
    for row in _read_jsonl(examples_path):
        run_id = str(row.get("run_id") or "")
        if exclude_run_id and run_id == exclude_run_id:
            continue
        try:
            lat, lon = float(row["lat"]), float(row["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if any(run_id and run_id in lm.run_ids for lm in out):
            continue
        if any(haversine_km(lat, lon, lm.lat, lm.lon) <= MERGE_KM for lm in out):
            continue
        name = str(row.get("name") or "")
        if not name:
            continue
        out.append(
            Landmark(
                name=name,
                lat=lat,
                lon=lon,
                name_raw=str(row.get("name_raw") or ""),
                country=str(row.get("country") or ""),
                country_code=str(row.get("country_code") or "").lower(),
                place_type=str(row.get("place_type") or ""),
                locality_hints=[str(h) for h in row.get("locality_hints") or [] if h],
                run_ids=[run_id] if run_id else [],
                source="examples",
            )
        )
    return out


def upsert_landmark(path: Path, entry: Landmark) -> Landmark:
    """Merge into an entry within 300 m (or one that already holds this run), else append.

    A run that is corrected later moves to the new place: it is removed from its old
    entry, and an entry left with no run at all is dropped.
    """
    entries: list[Landmark] = []
    for row in _read_jsonl(path):
        try:
            entries.append(Landmark.from_row(row))
        except (KeyError, TypeError, ValueError):
            continue
    new_runs = set(entry.run_ids)
    target: Landmark | None = None
    for lm in entries:
        if haversine_km(lm.lat, lm.lon, entry.lat, entry.lon) <= MERGE_KM:
            target = lm
            break
    kept: list[Landmark] = []
    for lm in entries:
        if lm is not target and new_runs & set(lm.run_ids):
            lm.run_ids = [r for r in lm.run_ids if r not in new_runs]
            if not lm.run_ids:
                continue
        kept.append(lm)
    entry.updated_at = entry.updated_at or datetime.now(UTC).isoformat(timespec="seconds")
    if target is None:
        kept.append(entry)
        result = entry
    else:
        already = new_runs <= set(target.run_ids)
        if entry.name:
            if target.name and target.name != entry.name and target.name not in target.aliases:
                target.aliases.append(target.name)
            target.name = entry.name
        for alias in [*entry.aliases, entry.name_raw, entry.name_en]:
            if alias and alias != target.name and alias not in target.aliases:
                target.aliases.append(alias)
        target.name_raw = target.name_raw or entry.name_raw
        target.name_en = target.name_en or entry.name_en
        target.country = entry.country or target.country
        target.country_code = entry.country_code or target.country_code
        target.place_type = entry.place_type or target.place_type
        for h in entry.locality_hints:
            if h not in target.locality_hints:
                target.locality_hints.append(h)
        target.run_ids.extend(r for r in entry.run_ids if r not in target.run_ids)
        if not already:
            target.confirmations += 1
        target.updated_at = entry.updated_at
        result = target
    atomic_write_text(
        path, "".join(json.dumps(lm.to_row(), ensure_ascii=False) + "\n" for lm in kept)
    )
    return result


def name_similarity(a: str, b: str) -> float:
    """0..100, tolerant of word order, accents and spacing in CJK names."""
    from .text import kana_kanji_variants

    forms_a = {a, *kana_kanji_variants(a)}
    forms_b = {b, *kana_kanji_variants(b)}
    best = 0.0
    for x in forms_a:
        for y in forms_b:
            if has_cjk(x) or has_cjk(y):
                xx, yy = x.replace(" ", ""), y.replace(" ", "")
                if not xx or not yy:
                    continue
                score = float(max(fuzz.ratio(xx, yy), fuzz.partial_ratio(xx, yy)))
                if min(len(xx), len(yy)) >= 2 and (xx in yy or yy in xx):
                    score = max(score, 90.0)
            else:
                xx, yy = norm_key(x), norm_key(y)
                if not xx or not yy:
                    continue
                score = float(max(fuzz.ratio(xx, yy), fuzz.token_sort_ratio(xx, yy)))
            best = max(best, score)
    return best


def match_landmarks(
    landmarks: list[Landmark],
    names: list[str],
    country_code: str | None,
    min_similarity: float,
) -> list[tuple[Landmark, float]]:
    """Library entries whose name or alias looks like one of `names`, best first."""
    hits: list[tuple[Landmark, float]] = []
    for lm in landmarks:
        if country_code and lm.country_code and lm.country_code != country_code:
            continue
        best = max((name_similarity(n, f) for n in names if n for f in lm.forms()), default=0.0)
        if best >= min_similarity:
            hits.append((lm, best / 100.0))
    hits.sort(key=lambda t: -t[1])
    return hits


def landmark_candidate(lm: Landmark) -> Candidate:
    where = ", ".join(x for x in (*lm.locality_hints[:2], lm.country) if x)
    return Candidate(
        provider="landmarks",
        query=lm.name,
        rank=0,
        name=lm.name,
        display_name=f"{lm.name}, {where}" if where else lm.name,
        lat=lm.lat,
        lon=lm.lon,
        osm_key="landmark",
        osm_value=lm.place_type,
        country_code=lm.country_code,
        country=lm.country,
        address={"locality": " ".join(lm.locality_hints), "aliases": " ".join(lm.aliases)},
    )
