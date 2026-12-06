from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from . import doctor as doctor_mod
from .config import ConfigError, Settings, load_settings
from .evaluate import (
    evaluate_dir,
    load_previous_report,
    report_dict,
    report_text,
    save_report,
)
from .examples import upsert_example
from .landmarks import Landmark, upsert_landmark
from .pipeline import Engine, load_run, output_json, run_record_path, write_run_record
from .screenshots import rename_screenshots
from .text import country_code
from .vision import VisionError


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8")


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bloom-coords",
        description="從 Pikmin Bloom 明信片截圖找出地點名稱和座標",
    )
    sub = p.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--data-dir",
        default=None,
        help="資料夾（截圖、回報、紀錄、快取）；沒給時用 BLOOM_DATA_DIR 或 config.local.toml",
    )

    run = sub.add_parser("run", parents=[common], help="讀圖、查座標、評分、存截圖")
    run.add_argument("--image", required=True, type=Path, help="明信片截圖")
    run.add_argument("--map", type=Path, default=None, help="地圖截圖（選填）")
    run.add_argument("--json", action="store_true", help="把結果以 JSON 印到標準輸出")
    run.add_argument("--no-terrain", action="store_true", help="不查 Overpass 地形")
    run.add_argument(
        "--no-save-image", action="store_true", help="不要把截圖複製到資料夾的 images/"
    )

    fb = sub.add_parser("feedback", parents=[common], help="把正確答案寫進 examples.jsonl")
    fb.add_argument("--run-id", required=True)
    group = fb.add_mutually_exclusive_group(required=True)
    group.add_argument("--correct", action="store_true", help="主答案是對的")
    group.add_argument("--lat", type=float, help="正確緯度")
    fb.add_argument("--lon", type=float, help="正確經度（搭配 --lat）")
    fb.add_argument("--name", default=None, help="正確名稱（選填）")
    fb.add_argument("--json", action="store_true", help="把結果以 JSON 印到標準輸出")

    ev = sub.add_parser("eval", parents=[common], help="跑整個測試資料夾，輸出命中率")
    ev.add_argument("--dir", required=True, type=Path)
    ev.add_argument("--json", action="store_true", help="以 JSON 輸出報表")
    ev.add_argument("--no-terrain", action="store_true", help="不查 Overpass 地形")
    ev.add_argument("--save-runs", action="store_true", help="有圖片的項目也存 run 紀錄")
    ev.add_argument(
        "--baseline",
        type=Path,
        default=None,
        help="上一版 eval JSON，用來比較命中率（預設讀資料夾裡的 eval/latest.json）",
    )
    ev.add_argument(
        "--save-report",
        action="store_true",
        help="把這次報表存到資料夾的 eval/latest.json（並留一份帶時間戳的副本）",
    )

    dr = sub.add_parser("doctor", help="檢查視覺模型連線：有沒有走代理、耗時、HTTP 狀態碼")
    dr.add_argument(
        "--image", type=Path, default=None, help="用這張明信片測試（預設用內建的文字測試圖）"
    )
    dr.add_argument("--json", action="store_true", help="以 JSON 輸出")
    return p


def _settings(args) -> Settings:
    settings = load_settings(data_dir=args.data_dir)
    settings.ensure_data_dir()
    if getattr(args, "no_terrain", False):
        settings.terrain.enabled = False
    return settings


def _print_human(result) -> None:
    ocr = result.ocr
    print(f"run_id：{result.run_id}")
    print(
        f"讀到的名稱：{' / '.join(ocr.name_variants) or '-'}"
        f"（兩次{'一致' if ocr.names_agree else '不一致'}，把握度 {ocr.read_confidence:.2f}）"
    )
    if result.best is None:
        print("沒有找到任何候選。")
    else:
        b = result.best
        where = f"{b.name}（{b.country or '-'}）{b.lat:.5f}, {b.lon:.5f}"
        print(f"主答案：{where}  信心 {b.confidence:.2f}")
        print(f"  {b.maps_url}")
        for r in b.reasons:
            print(f"  - {r}")
        for i, alt in enumerate(result.alternatives, 1):
            print(
                f"備選 {i}：{alt.name}（{alt.country or '-'}）{alt.lat:.5f}, {alt.lon:.5f}"
                f"  信心 {alt.confidence:.2f}"
            )
    if result.uncertain:
        print(f"⚠ 不確定：{result.uncertain_reason}")
    for path in result.saved_images.values():
        print(f"截圖已存：{path}")
    for w in result.warnings:
        print(f"⚠ {w}")


def cmd_run(args) -> int:
    try:
        settings = _settings(args)
    except ConfigError as exc:
        return _fail(args.json, str(exc))
    for path in (args.image, args.map):
        if path is not None and not path.is_file():
            return _fail(args.json, f"找不到檔案：{path}")
    engine = Engine(settings)
    try:
        located = engine.run(args.image, args.map, save_images=not args.no_save_image)
    except VisionError as exc:
        return _fail(args.json, str(exc), vision=exc.details)
    finally:
        engine.close()
    if args.json:
        print(output_json(located.result))
    else:
        _print_human(located.result)
    return 0


def _reverse_name(settings: Settings, lat: float, lon: float, warnings: list[str]) -> str | None:
    engine = Engine(settings)
    try:
        place = engine.geocoder.reverse(lat, lon)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        warnings.append(f"反查地名失敗，保留原檔名（只去掉「未確定_」）：{exc}")
        return None
    finally:
        engine.close()
    if place is None or not place.name.strip():
        warnings.append("反查沒有找到地名，保留原檔名（只去掉「未確定_」）")
        return None
    return place.name.strip()


def cmd_feedback(args) -> int:
    try:
        settings = _settings(args)
        run = load_run(settings, args.run_id)
    except (ConfigError, FileNotFoundError) as exc:
        return _fail(args.json, str(exc))
    best = run.get("best") or {}
    ocr = run.get("ocr") or {}
    variants = ocr.get("name_variants") or []
    warnings: list[str] = []
    new_name: str | None = args.name
    if args.correct:
        if not best:
            return _fail(args.json, "這次 run 沒有主答案，請改用 --lat --lon")
        lat, lon = float(best["lat"]), float(best["lon"])
        name = args.name or best.get("name") or (variants[0] if variants else "")
        source = "correct"
    else:
        if args.lon is None:
            return _fail(args.json, "--lat 需要搭配 --lon")
        lat, lon = args.lat, args.lon
        if new_name is None:
            new_name = _reverse_name(settings, lat, lon, warnings)
        name = new_name or (variants[0] if variants else best.get("name", ""))
        source = "manual"

    outcome = rename_screenshots(run.get("saved_images") or {}, new_name)
    warnings.extend(outcome.warnings)
    if outcome.renamed:
        run["saved_images"] = outcome.saved_images
        try:
            write_run_record(run_record_path(settings, args.run_id), run)
        except OSError as exc:
            warnings.append(f"run 紀錄的圖片路徑更新失敗：{exc}")

    reads = ocr.get("reads") or []
    first_read = reads[0] if reads else {}
    name_en = first_read.get("name_en") or ""
    aliases = [
        a
        for a in [
            *(variants[1:] if len(variants) > 1 else []),
            name_en,
            *(
                c.get("name_original") or c.get("name_en")
                for r in reads
                for c in (r.get("candidates") or [])
            ),
        ]
        if a and a != name
    ]
    # Dedupe aliases while keeping order.
    seen_aliases: set[str] = set()
    uniq_aliases: list[str] = []
    for a in aliases:
        if a not in seen_aliases:
            seen_aliases.add(a)
            uniq_aliases.append(str(a))
    country = best.get("country")
    cc = country_code(str(country) if country else None) or ""
    locality = []
    for r in reads:
        locality.extend(r.get("locality_hints") or [])
    if ocr.get("map"):
        locality.extend((ocr["map"] or {}).get("locality_hints") or [])
    place_type = next(
        (
            r.get("place_type")
            for r in reads
            if r.get("place_type") and r.get("place_type") != "other"
        ),
        "",
    )
    row: dict[str, Any] = {
        "run_id": args.run_id,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "name": name,
        "name_raw": variants[0] if variants else "",
        "name_en": name_en,
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "country": country,
        "country_code": cc,
        "place_type": place_type or "",
        "locality_hints": list(dict.fromkeys(str(h) for h in locality if h)),
        "language": first_read.get("language_guess") or "",
        "source": source,
        "image": (run.get("input") or {}).get("image"),
        "saved_images": outcome.saved_images,
    }
    try:
        upsert_example(settings.examples_path, row)
    except OSError as exc:
        return _fail(args.json, f"寫入 {settings.examples_path} 失敗：{exc}")

    landmark = None
    if settings.learning.landmarks:
        try:
            landmark = upsert_landmark(
                settings.landmarks_path,
                Landmark(
                    name=str(name),
                    lat=lat,
                    lon=lon,
                    aliases=uniq_aliases,
                    name_raw=str(row["name_raw"]),
                    name_en=str(name_en or ""),
                    country=str(country or ""),
                    country_code=cc,
                    place_type=str(place_type or ""),
                    locality_hints=list(row["locality_hints"]),
                    run_ids=[args.run_id],
                    confirmations=1,
                    updated_at=row["created_at"],
                ),
            )
        except OSError as exc:
            warnings.append(f"寫入地標庫失敗：{exc}")

    if args.json:
        out = {
            "run_id": args.run_id,
            "example": row,
            "landmark": landmark.to_row() if landmark else None,
            "saved_images": outcome.saved_images,
            "renamed": outcome.renamed,
            "warnings": warnings,
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"已寫入 {settings.examples_path}：{name} {lat:.5f}, {lon:.5f}")
        if landmark is not None:
            print(f"已寫入地標庫 {settings.landmarks_path}：{landmark.name}")
        for r in outcome.renamed:
            print(f"已改檔名：{Path(r['from']).name} → {Path(r['to']).name}")
        for w in warnings:
            print(f"⚠ {w}")
    return 0


def cmd_eval(args) -> int:
    try:
        settings = _settings(args)
    except ConfigError as exc:
        return _fail(args.json, str(exc))
    if not args.dir.is_dir():
        return _fail(args.json, f"找不到資料夾：{args.dir}")
    baseline_path = args.baseline
    if baseline_path is None and settings.data_dir is not None:
        baseline_path = settings.eval_dir / "latest.json"
    previous = load_previous_report(baseline_path) if baseline_path else None
    engine = Engine(settings)
    try:
        rows = evaluate_dir(engine, args.dir, save_runs=args.save_runs)
    finally:
        engine.close()
    report = report_dict(rows, previous)
    if args.save_report and settings.data_dir is not None:
        try:
            save_report(settings.eval_dir / "latest.json", report)
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
            save_report(settings.eval_dir / f"{stamp}.json", report)
        except OSError as exc:
            return _fail(args.json, f"寫入 eval 報表失敗：{exc}")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(report_text(rows, previous))
    return 0


def _print_doctor(report: dict[str, Any]) -> None:
    proxy = report["proxy"]
    system = proxy["system"]
    print(f"視覺模型：{report['base_url']}")
    print(
        "系統代理："
        + ("、".join(f"{k}={v}" for k, v in system.items() if k != "no") or "沒有")
        + (f"（NO_PROXY：{system['no']}）" if system.get("no") else "")
    )
    if proxy["default_httpx_proxy"]:
        print(f"預設 httpx 會把本機模型的請求送進代理：{proxy['default_httpx_proxy']}")
    else:
        print("預設 httpx 也不會走代理")
    conn = report["connection"]
    print(
        f"引擎連線：{'走代理' if proxy['engine_uses_proxy'] else '不走代理'}、不重用連線、"
        f"502/503/504 或斷線重試 {conn['retries']} 次（間隔 "
        + "、".join(f"{d:g}" for d in conn["retry_delays_s"])
        + " 秒）"
    )
    labels = {
        "compare_default_httpx": "對照：預設 httpx",
        "models": "引擎",
        "chat": "引擎",
    }
    for s in report["steps"]:
        status = f"HTTP {s['status_code']}" if s["status_code"] is not None else "連線失敗"
        tries = f"，試了 {s['attempts']} 次" if (s.get("attempts") or 1) > 1 else ""
        line = f"{'✓' if s['ok'] else '✗'} {labels[s['step']]} {s['method']} {s['url']}：{status}，"
        line += f"{s['elapsed_ms']} ms{tries}"
        if s.get("server"):
            line += f"，Server: {s['server']}"
        print(line)
        if s.get("models"):
            print(f"    模型：{', '.join(s['models'])}")
        if s.get("reply") is not None:
            mark = {True: "（正確）", False: f"（應該是 {doctor_mod.TEST_TEXT}）"}.get(
                s.get("matched"), ""
            )
            print(f"    讀到：{s['reply']}{mark}")
        if s.get("error"):
            print(f"    錯誤：{s['error']}")
        if s.get("body"):
            print(f"    回應：{s['body']}")
    print(f"結論：{report['conclusion']}")


def cmd_doctor(args) -> int:
    try:
        settings = load_settings()
    except ConfigError as exc:
        return _fail(args.json, str(exc))
    if args.image is not None and not args.image.is_file():
        return _fail(args.json, f"找不到檔案：{args.image}")
    report = doctor_mod.run_doctor(settings, image=args.image)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        _print_doctor(report)
    return 0 if report["ok"] else 1


def _fail(as_json: bool, message: str, vision: dict[str, Any] | None = None) -> int:
    if as_json:
        out: dict[str, Any] = {"error": message}
        if vision:
            out["vision"] = vision
        print(json.dumps(out, ensure_ascii=False))
    else:
        print(f"錯誤：{message}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    args = _parser().parse_args(argv)
    handlers = {"run": cmd_run, "feedback": cmd_feedback, "eval": cmd_eval, "doctor": cmd_doctor}
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
