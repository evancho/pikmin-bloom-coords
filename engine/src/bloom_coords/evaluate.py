"""Run the engine over a fixtures folder and report the hit rate."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from .models import VisionRead
from .pipeline import Engine, Located, summarize_reads
from .scoring import haversine_km
from .text import norm_key
from .vision import VisionError

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
HIT_KM = 1.0


@dataclass
class EvalRow:
    file: str
    expected_name: str
    hit: bool
    distance_km: float | None
    predicted_name: str | None
    lat: float | None
    lon: float | None
    confidence: float | None
    uncertain: bool | None
    source: str
    reason: str | None


def _find_image(json_path: Path, data: dict[str, Any]) -> Path | None:
    if data.get("image"):
        p = json_path.parent / str(data["image"])
        return p if p.is_file() else None
    for ext in IMAGE_EXTS:
        p = json_path.with_suffix(ext)
        if p.is_file():
            return p
    return None


def _ocr_from_fixture(data: dict[str, Any], penalty: float):
    ocr = data["ocr"]
    reads = [VisionRead.model_validate(r) for r in ocr.get("reads", [])]
    map_read = VisionRead.model_validate(ocr["map"]) if ocr.get("map") else None
    return summarize_reads(reads, map_read, penalty, source="fixture")


def _miss_reason(located: Located, truth: tuple[float, float], expected: str) -> str:
    result = located.result
    if result.best is None:
        return "沒有任何查詢結果"
    for i, cl in enumerate(located.clusters):
        if any(haversine_km(m.lat, m.lon, *truth) <= HIT_KM for m in cl.members):
            name = cl.rep.name or cl.rep.display_name.split(",")[0]
            return f"正解在第 {i + 1} 名（{name}），主答案排在它前面"
    read = result.ocr.name_variants[0] if result.ocr.name_variants else ""
    msg = "候選中沒有正解附近的地點（查詢字串沒找到它）"
    if expected and read and fuzz.ratio(norm_key(read), norm_key(expected)) < 60:
        msg += f"；讀圖名稱「{read}」與正解「{expected}」差異大"
    return msg


def evaluate_dir(engine: Engine, directory: Path, save_runs: bool = False) -> list[EvalRow]:
    rows: list[EvalRow] = []
    for json_path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            rows.append(_error_row(json_path, "", f"JSON 格式錯誤：{exc}"))
            continue
        if not isinstance(data, dict) or "lat" not in data or "lon" not in data:
            continue
        expected = str(data.get("name") or "")
        truth = (float(data["lat"]), float(data["lon"]))
        image = _find_image(json_path, data)
        map_image = json_path.parent / str(data["map"]) if data.get("map") else None
        try:
            if data.get("ocr"):
                ocr = _ocr_from_fixture(data, engine.settings.scoring.disagreement_penalty)
                located = engine.locate(ocr, inputs={"image": None, "fixture": json_path.name})
                source = "ocr-fixture"
            elif image is not None:
                located = engine.run(image, map_image, save=save_runs, save_images=False)
                source = "image"
            else:
                rows.append(_error_row(json_path, expected, "沒有同名圖片，也沒有 ocr 欄位"))
                continue
        except VisionError as exc:
            rows.append(_error_row(json_path, expected, f"讀圖失敗：{exc}"))
            continue
        best = located.result.best
        dist = haversine_km(best.lat, best.lon, *truth) if best else None
        hit = dist is not None and dist <= HIT_KM
        rows.append(
            EvalRow(
                file=json_path.name,
                expected_name=expected,
                hit=hit,
                distance_km=round(dist, 3) if dist is not None else None,
                predicted_name=best.name if best else None,
                lat=best.lat if best else None,
                lon=best.lon if best else None,
                confidence=best.confidence if best else None,
                uncertain=located.result.uncertain,
                source=source,
                reason=None if hit else _miss_reason(located, truth, expected),
            )
        )
    return rows


def _error_row(path: Path, expected: str, reason: str) -> EvalRow:
    return EvalRow(
        file=path.name,
        expected_name=expected,
        hit=False,
        distance_km=None,
        predicted_name=None,
        lat=None,
        lon=None,
        confidence=None,
        uncertain=None,
        source="error",
        reason=reason,
    )


def report_dict(rows: list[EvalRow]) -> dict[str, Any]:
    hits = sum(1 for r in rows if r.hit)
    return {
        "total": len(rows),
        "hits": hits,
        "hit_rate": round(hits / len(rows), 4) if rows else 0.0,
        "hit_km": HIT_KM,
        "rows": [asdict(r) for r in rows],
    }


def report_text(rows: list[EvalRow]) -> str:
    rep = report_dict(rows)
    lines = [f"命中標準：主答案離正確座標 {HIT_KM:g} 公里內", ""]
    for r in rows:
        mark = "✔" if r.hit else "✘"
        dist = f"{r.distance_km:.2f} km" if r.distance_km is not None else "-"
        pred = r.predicted_name or "-"
        conf = f"{r.confidence:.2f}" if r.confidence is not None else "-"
        lines.append(
            f"{mark} {r.file}  正解：{r.expected_name}  主答案：{pred}  距離：{dist}  信心：{conf}"
        )
        if r.reason:
            lines.append(f"    原因：{r.reason}")
    lines.append("")
    lines.append(f"命中率：{rep['hits']}/{rep['total']} = {rep['hit_rate'] * 100:.1f}%")
    return "\n".join(lines)
