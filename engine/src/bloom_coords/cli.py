from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from .config import load_settings
from .evaluate import evaluate_dir, report_dict, report_text
from .examples import upsert_example
from .pipeline import Engine, load_run, output_json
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

    run = sub.add_parser("run", help="讀圖、查座標、評分")
    run.add_argument("--image", required=True, type=Path, help="明信片截圖")
    run.add_argument("--map", type=Path, default=None, help="地圖截圖（選填）")
    run.add_argument("--json", action="store_true", help="把結果以 JSON 印到標準輸出")
    run.add_argument("--no-terrain", action="store_true", help="不查 Overpass 地形")

    fb = sub.add_parser("feedback", help="把正確答案寫進 data/examples.jsonl")
    fb.add_argument("--run-id", required=True)
    group = fb.add_mutually_exclusive_group(required=True)
    group.add_argument("--correct", action="store_true", help="主答案是對的")
    group.add_argument("--lat", type=float, help="正確緯度")
    fb.add_argument("--lon", type=float, help="正確經度（搭配 --lat）")
    fb.add_argument("--name", default=None, help="正確名稱（選填）")

    ev = sub.add_parser("eval", help="跑整個測試資料夾，輸出命中率")
    ev.add_argument("--dir", required=True, type=Path)
    ev.add_argument("--json", action="store_true", help="以 JSON 輸出報表")
    ev.add_argument("--no-terrain", action="store_true", help="不查 Overpass 地形")
    ev.add_argument("--save-runs", action="store_true", help="有圖片的項目也存 run 紀錄")
    return p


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


def cmd_run(args) -> int:
    settings = load_settings()
    if args.no_terrain:
        settings.terrain.enabled = False
    for path in (args.image, args.map):
        if path is not None and not path.is_file():
            return _fail(args.json, f"找不到檔案：{path}")
    engine = Engine(settings)
    try:
        located = engine.run(args.image, args.map)
    except VisionError as exc:
        return _fail(args.json, str(exc))
    finally:
        engine.close()
    if args.json:
        print(output_json(located.result))
    else:
        _print_human(located.result)
    return 0


def cmd_feedback(args) -> int:
    settings = load_settings()
    try:
        run = load_run(settings, args.run_id)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    best = run.get("best") or {}
    ocr = run.get("ocr") or {}
    variants = ocr.get("name_variants") or []
    if args.correct:
        if not best:
            print("這次 run 沒有主答案，請改用 --lat --lon", file=sys.stderr)
            return 2
        lat, lon = float(best["lat"]), float(best["lon"])
        name = args.name or best.get("name") or (variants[0] if variants else "")
        source = "correct"
    else:
        if args.lon is None:
            print("--lat 需要搭配 --lon", file=sys.stderr)
            return 2
        lat, lon = args.lat, args.lon
        name = args.name or (variants[0] if variants else best.get("name", ""))
        source = "manual"
    row = {
        "run_id": args.run_id,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "name": name,
        "name_raw": variants[0] if variants else "",
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "country": best.get("country"),
        "source": source,
        "image": (run.get("input") or {}).get("image"),
    }
    upsert_example(settings.examples_path, row)
    print(f"已寫入 {settings.examples_path}：{name} {lat:.5f}, {lon:.5f}")
    return 0


def cmd_eval(args) -> int:
    settings = load_settings()
    if args.no_terrain:
        settings.terrain.enabled = False
    if not args.dir.is_dir():
        print(f"找不到資料夾：{args.dir}", file=sys.stderr)
        return 2
    engine = Engine(settings)
    try:
        rows = evaluate_dir(engine, args.dir, save_runs=args.save_runs)
    finally:
        engine.close()
    if args.json:
        print(json.dumps(report_dict(rows), ensure_ascii=False, indent=2))
    else:
        print(report_text(rows))
    return 0


def _fail(as_json: bool, message: str) -> int:
    if as_json:
        print(json.dumps({"error": message}, ensure_ascii=False))
    else:
        print(f"錯誤：{message}", file=sys.stderr)
    return 2


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    args = _parser().parse_args(argv)
    handlers = {"run": cmd_run, "feedback": cmd_feedback, "eval": cmd_eval}
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
