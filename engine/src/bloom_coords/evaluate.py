"""Run the engine over a fixtures folder and report the hit rate."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from .models import VisionRead
from .pipeline import Engine, Located, summarize_reads
from .scoring import haversine_km
from .storage import atomic_write_text
from .text import norm_key
from .vision import VisionError

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
HIT_KM = 1.0
HIT_NEAR_KM = 10.0


@dataclass
class TopHit:
    rank: int
    name: str
    lat: float
    lon: float
    confidence: float
    distance_km: float | None


@dataclass
class EvalRow:
    file: str
    expected_name: str
    hit: bool
    hit_10km: bool
    distance_km: float | None
    predicted_name: str | None
    lat: float | None
    lon: float | None
    confidence: float | None
    uncertain: bool | None
    source: str
    reason: str | None
    top3: list[TopHit] = field(default_factory=list)


def _find_image(json_path: Path, data: dict[str, Any]) -> Path | None:
    if data.get("image"):
        p = json_path.parent / str(data["image"])
        return p if p.is_file() else None
    for ext in IMAGE_EXTS:
        p = json_path.with_suffix(ext)
        if p.is_file():
            return p
    return None


def _ocr_from_fixture(data: dict[str, Any], penalty: float, single_factor: float = 0.9):
    ocr = data["ocr"]
    reads = [VisionRead.model_validate(r) for r in ocr.get("reads", [])]
    map_read = VisionRead.model_validate(ocr["map"]) if ocr.get("map") else None
    return summarize_reads(
        reads, map_read, penalty, source="fixture", single_read_name_factor=single_factor
    )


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


def _top3(located: Located, truth: tuple[float, float]) -> list[TopHit]:
    out: list[TopHit] = []
    for i, place in enumerate(
        [located.result.best, *located.result.alternatives][:3] if located.result.best else []
    ):
        if place is None:
            continue
        out.append(
            TopHit(
                rank=i + 1,
                name=place.name,
                lat=place.lat,
                lon=place.lon,
                confidence=place.confidence,
                distance_km=round(haversine_km(place.lat, place.lon, *truth), 3),
            )
        )
    return out


def evaluate_dir(
    engine: Engine,
    directory: Path,
    save_runs: bool = False,
    leave_one_out: bool = True,
) -> list[EvalRow]:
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
        exclude = str(data.get("run_id") or "") if leave_one_out else None
        try:
            if data.get("ocr"):
                ocr = _ocr_from_fixture(
                    data,
                    engine.settings.scoring.disagreement_penalty,
                    engine.settings.scoring.single_read_name_factor,
                )
                located = engine.locate(
                    ocr,
                    inputs={"image": None, "fixture": json_path.name},
                    exclude_run_id=exclude or None,
                )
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
        hit_10 = dist is not None and dist <= HIT_NEAR_KM
        rows.append(
            EvalRow(
                file=json_path.name,
                expected_name=expected,
                hit=hit,
                hit_10km=hit_10,
                distance_km=round(dist, 3) if dist is not None else None,
                predicted_name=best.name if best else None,
                lat=best.lat if best else None,
                lon=best.lon if best else None,
                confidence=best.confidence if best else None,
                uncertain=located.result.uncertain,
                source=source,
                reason=None if hit else _miss_reason(located, truth, expected),
                top3=_top3(located, truth),
            )
        )
    return rows


def _error_row(path: Path, expected: str, reason: str) -> EvalRow:
    return EvalRow(
        file=path.name,
        expected_name=expected,
        hit=False,
        hit_10km=False,
        distance_km=None,
        predicted_name=None,
        lat=None,
        lon=None,
        confidence=None,
        uncertain=None,
        source="error",
        reason=reason,
    )


def report_dict(rows: list[EvalRow], previous: dict[str, Any] | None = None) -> dict[str, Any]:
    hits = sum(1 for r in rows if r.hit)
    hits_10 = sum(1 for r in rows if r.hit_10km)
    report: dict[str, Any] = {
        "total": len(rows),
        "hits": hits,
        "hits_10km": hits_10,
        "hit_rate": round(hits / len(rows), 4) if rows else 0.0,
        "hit_rate_10km": round(hits_10 / len(rows), 4) if rows else 0.0,
        "hit_km": HIT_KM,
        "hit_10km": HIT_NEAR_KM,
        "rows": [{**asdict(r), "top3": [asdict(t) for t in r.top3]} for r in rows],
    }
    if previous:
        report["comparison"] = _compare(report, previous)
    return report


def _compare(current: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    prev_rows = {r["file"]: r for r in previous.get("rows") or []}
    gained: list[str] = []
    lost: list[str] = []
    for row in current["rows"]:
        old = prev_rows.get(row["file"])
        if old is None:
            continue
        if row["hit"] and not old.get("hit"):
            gained.append(row["file"])
        elif not row["hit"] and old.get("hit"):
            lost.append(row["file"])
    return {
        "previous_hit_rate": previous.get("hit_rate"),
        "previous_hits": previous.get("hits"),
        "previous_total": previous.get("total"),
        "delta_hits": current["hits"] - int(previous.get("hits") or 0),
        "gained": gained,
        "lost": lost,
    }


def report_text(rows: list[EvalRow], previous: dict[str, Any] | None = None) -> str:
    rep = report_dict(rows, previous)
    lines = [
        f"命中標準：主答案離正確座標 {HIT_KM:g} 公里內（另報 {HIT_NEAR_KM:g} 公里內）",
        "",
    ]
    for r in rows:
        mark = "✔" if r.hit else ("～" if r.hit_10km else "✘")
        dist = f"{r.distance_km:.2f} km" if r.distance_km is not None else "-"
        pred = r.predicted_name or "-"
        conf = f"{r.confidence:.2f}" if r.confidence is not None else "-"
        lines.append(
            f"{mark} {r.file}  正解：{r.expected_name}  主答案：{pred}  距離：{dist}  信心：{conf}"
        )
        if r.top3:
            tops = "； ".join(
                f"{t.rank}. {t.name} ({t.distance_km if t.distance_km is not None else '-'} km, "
                f"{t.confidence:.2f})"
                for t in r.top3
            )
            lines.append(f"    前 3 名：{tops}")
        if r.reason:
            lines.append(f"    原因：{r.reason}")
    lines.append("")
    lines.append(
        f"命中率（{HIT_KM:g} km）：{rep['hits']}/{rep['total']} = {rep['hit_rate'] * 100:.1f}%"
    )
    lines.append(
        f"命中率（{HIT_NEAR_KM:g} km）：{rep['hits_10km']}/{rep['total']} = "
        f"{rep['hit_rate_10km'] * 100:.1f}%"
    )
    if "comparison" in rep:
        cmp = rep["comparison"]
        prev = cmp.get("previous_hit_rate")
        prev_s = f"{prev * 100:.1f}%" if isinstance(prev, (int, float)) else "-"
        lines.append(
            f"與上一版比較：{prev_s} → {rep['hit_rate'] * 100:.1f}% "
            f"（Δ hits {cmp['delta_hits']:+d}）"
        )
        if cmp["gained"]:
            lines.append("  新命中：" + ", ".join(cmp["gained"]))
        if cmp["lost"]:
            lines.append("  新失手：" + ", ".join(cmp["lost"]))
    return "\n".join(lines)


def load_previous_report(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def save_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
