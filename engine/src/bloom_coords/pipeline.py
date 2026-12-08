"""End-to-end: screenshots -> vision reads -> queries -> geocode -> ranked places."""

from __future__ import annotations

import json
import secrets
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from . import vision as vision_mod
from .cache import HttpCache
from .config import Settings
from .examples import load_example_rows, load_examples, select_fewshot
from .geocode import Geocoder
from .images import (
    crop_caption,
    crop_map_content,
    crop_title,
    load_image,
    resize_long_edge,
    to_data_url,
)
from .landmarks import landmark_candidate, load_landmarks, match_landmarks
from .mapcheck import MapChecker
from .models import Candidate, OcrSummary, Place, RunResult, VisionRead
from .queries import build_queries
from .scoring import (
    Anchor,
    Cluster,
    ScoreContext,
    anchors_from_candidates,
    cluster_candidates,
    display_country,
    reasons_for,
    score_clusters,
)
from .screenshots import save_screenshots
from .storage import atomic_write_text
from .terrain import TerrainChecker, terrain_kinds
from .text import clean_hint, clean_name, country_code, exonym_hints, has_cjk, norm_key
from .wiki import WikiClient


def maps_url(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps?q={lat:.5f},{lon:.5f}"


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)


def _non_ascii(s: str) -> int:
    return sum(1 for ch in s if ord(ch) > 127)


def summarize_reads(
    reads: list[VisionRead],
    map_read: VisionRead | None,
    disagreement_penalty: float,
    source: str = "llm",
    single_read_name_factor: float = 0.9,
) -> OcrSummary:
    named = [r for r in reads if r.name_raw]
    # Prefer names that showed up in more than one pass; keep every distinct form.
    key_counts: Counter[str] = Counter()
    by_key: dict[str, list[str]] = {}
    for r in named:
        for form in r.name_forms():
            cleaned = clean_name(form)
            if not cleaned:
                continue
            key = norm_key(cleaned) or cleaned
            key_counts[key] += 1
            by_key.setdefault(key, [])
            if cleaned not in by_key[key]:
                by_key[key].append(cleaned)
    keys = {norm_key(r.name_raw) for r in named}
    agree = len(named) >= 2 and len(keys) == 1
    if agree:
        best = max(named, key=lambda r: (_non_ascii(r.name_raw), r.confidence))
        variants = [clean_name(best.name_raw)]
        for r in named:
            for form in r.name_forms()[1:]:
                cleaned = clean_name(form)
                if cleaned and cleaned not in variants:
                    variants.append(cleaned)
    else:
        variants = []
        seen: set[str] = set()
        ordered = sorted(
            by_key.items(),
            key=lambda kv: (-key_counts[kv[0]], -max(len(x) for x in kv[1])),
        )
        for _key, forms in ordered:
            for form in forms:
                k = norm_key(form) or form
                if k not in seen:
                    seen.add(k)
                    variants.append(form)
        # Fall back to the old path if candidates were empty.
        if not variants:
            for r in sorted(named, key=lambda r: -r.confidence):
                k = norm_key(r.name_raw)
                if k not in seen:
                    seen.add(k)
                    variants.append(clean_name(r.name_raw))
    conf = sum(r.confidence for r in named) / len(named) if named else 0.0
    if not agree:
        conf *= disagreement_penalty
    if len(named) == 1:
        conf *= single_read_name_factor
    return OcrSummary(
        reads=reads,
        map=map_read,
        names_agree=agree,
        name_variants=variants,
        read_confidence=round(conf, 3),
        source=source,
    )


@dataclass
class ReadContext:
    place_type: str | None
    locality_hints: list[str]
    map_labels: list[str]
    road_names: list[str]
    place_names: list[str]
    water_names: list[str]
    terrain: list[str]
    country_guess: str | None
    country_confidence: float | None
    language_guess: str | None
    query_names: list[str]
    consensus_names: list[str]


def _dedupe(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for it in items:
        k = norm_key(it) or it
        if it and k not in seen:
            seen.add(k)
            out.append(it)
    return out


def merge_context(ocr: OcrSummary) -> ReadContext:
    all_reads = [*ocr.reads, *([ocr.map] if ocr.map else [])]

    raw_hints = [clean_hint(h) for r in all_reads for h in r.locality_hints]
    for r in ocr.reads:
        if r.city_guess:
            raw_hints.append(clean_hint(r.city_guess))
    hints = _dedupe([x for h in raw_hints for x in (h, *exonym_hints(h))])
    labels = _dedupe(
        [clean_hint(h) for h in (ocr.map.map_labels if ocr.map else [])]
        + [clean_hint(h) for r in ocr.reads for h in r.map_labels]
    )
    road = _dedupe([clean_hint(h) for h in (ocr.map.road_names if ocr.map else [])])
    place = _dedupe(
        [clean_hint(h) for h in (ocr.map.place_names if ocr.map else [])]
        + [clean_hint(h) for h in (ocr.map.map_labels if ocr.map else []) if h not in road]
    )
    water = _dedupe([clean_hint(h) for h in (ocr.map.water_names if ocr.map else [])])
    terrain = list(ocr.map.terrain) if ocr.map else []
    countries = Counter(c for r in all_reads if (c := country_code(r.country_guess)))
    country = countries.most_common(1)[0][0] if countries else None
    country_conf = None
    if country:
        confs = [
            r.country_confidence
            for r in all_reads
            if country_code(r.country_guess) == country and r.country_confidence is not None
        ]
        country_conf = sum(confs) / len(confs) if confs else None
    language = next((r.language_guess for r in ocr.reads if r.language_guess), None)
    place_type = next(
        (r.place_type for r in ocr.reads if r.place_type and r.place_type.lower() != "other"),
        None,
    )
    query_names = _dedupe([*ocr.name_variants, *[f for r in ocr.reads for f in r.name_forms()]])
    # Names seen in ≥2 vision passes (full / crop / zoom / second temperature).
    counts: Counter[str] = Counter()
    for r in ocr.reads:
        for form in {norm_key(f) or f for f in r.name_forms() if f}:
            counts[form] += 1
    consensus = [n for n in query_names if counts.get(norm_key(n) or n, 0) >= 2]
    return ReadContext(
        place_type=place_type,
        locality_hints=hints,
        map_labels=labels,
        road_names=road,
        place_names=place,
        water_names=water,
        terrain=terrain,
        country_guess=country,
        country_confidence=country_conf,
        language_guess=language,
        query_names=query_names,
        consensus_names=consensus,
    )


@dataclass
class Located:
    result: RunResult
    clusters: list[Cluster]
    candidates: list[Candidate]
    errors: list[str] = field(default_factory=list)


class Engine:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        use_cache: bool = True,
        llm_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.sleep = sleep
        self.client = client or httpx.Client(follow_redirects=True)
        gc = settings.geocode
        self.cache = HttpCache(
            settings.cache_path if use_cache else None,
            gc.cache_days,
            busy_timeout_s=gc.cache_busy_timeout_s,
            retries=gc.cache_retries,
            sleep=sleep,
        )
        self.geocoder = Geocoder(settings.geocode, self.client, self.cache, sleep=sleep)
        self.vision = vision_mod.VisionClient(settings.vision, llm_transport, sleep=sleep)
        ua = settings.geocode.user_agent
        self.terrain = TerrainChecker(settings.terrain, self.client, self.cache, user_agent=ua)
        self.wiki = WikiClient(settings.wiki, self.client, self.cache, user_agent=ua, sleep=sleep)
        self.mapcheck = MapChecker(
            settings.mapcheck,
            self.client,
            self.cache,
            overpass_url=settings.terrain.overpass_url,
            user_agent=ua,
        )

    def close(self) -> None:
        self.cache.close()
        self.vision.close()

    # -- reading --------------------------------------------------------------

    def _fewshot_suffix(self, seed: VisionRead | None = None) -> str:
        learn = self.settings.learning
        if learn.fewshot <= 0 or self.settings.data_dir is None:
            return ""
        rows = load_example_rows(self.settings.examples_path)
        chosen = select_fewshot(rows, seed, learn.fewshot)
        return vision_mod.fewshot_block(chosen)

    def read_images(
        self, image: Path, map_image: Path | None = None
    ) -> tuple[OcrSummary, list[str]]:
        vc = self.settings.vision
        sc = self.settings.scoring
        errors: list[str] = []
        img = load_image(image)
        url_a = to_data_url(resize_long_edge(img, vc.max_long_edge))
        url_b = url_a
        if vc.caption_crop_second_pass:
            crop = crop_caption(img)
            if crop is not None:
                url_b = to_data_url(resize_long_edge(crop, vc.max_long_edge))
        shots = self._fewshot_suffix()
        passes: list[tuple[str, str, float | None, str]] = [
            (vision_mod.POSTCARD_PROMPT_A + shots, url_a, vc.temperature, "full"),
            (vision_mod.POSTCARD_PROMPT_B + shots, url_b, vc.temperature, "caption"),
        ]
        if vc.double_read:
            passes.append(
                (
                    vision_mod.POSTCARD_PROMPT_A + shots,
                    url_a,
                    vc.second_temperature,
                    "full-t2",
                )
            )
        if vc.title_zoom_pass:
            title = crop_title(img, zoom=vc.title_zoom, max_long_edge=vc.zoom_max_long_edge)
            if title is not None:
                passes.append(
                    (
                        vision_mod.TITLE_PROMPT + shots,
                        to_data_url(title),
                        vc.temperature,
                        "title-zoom",
                    )
                )
        reads: list[VisionRead] = []
        last_error: vision_mod.VisionError | None = None
        for prompt, url, temp, source in passes:
            try:
                reads.append(self.vision.read(prompt, url, temperature=temp, source=source))
            except vision_mod.VisionError as exc:
                errors.append(str(exc))
                last_error = exc
        if not reads:
            raise vision_mod.VisionError(
                "；".join(dict.fromkeys(errors)) or "讀圖失敗",
                last_error.details if last_error else None,
            )
        map_read: VisionRead | None = None
        if map_image is not None:
            m = crop_map_content(load_image(map_image))
            try:
                map_read = self.vision.read(
                    vision_mod.MAP_PROMPT,
                    to_data_url(resize_long_edge(m, vc.max_long_edge)),
                    require_name=False,
                    source="map",
                )
            except vision_mod.VisionError as exc:
                errors.append(f"地圖：{exc}")
        ocr = summarize_reads(
            reads,
            map_read,
            sc.disagreement_penalty,
            single_read_name_factor=sc.single_read_name_factor,
        )
        return ocr, errors

    # -- locating -------------------------------------------------------------

    def locate(
        self,
        ocr: OcrSummary,
        run_id: str | None = None,
        inputs: dict[str, str | None] | None = None,
        exclude_run_id: str | None = None,
    ) -> Located:
        s = self.settings
        ctx_in = merge_context(ocr)
        country_for_search = None
        if (
            s.geocode.country_filter
            and ctx_in.country_guess
            and (ctx_in.country_confidence or 1.0) >= s.geocode.country_filter_min_confidence
        ):
            country_for_search = ctx_in.country_guess

        plan = build_queries(
            ctx_in.query_names or ocr.name_variants,
            place_type=ctx_in.place_type,
            locality_hints=ctx_in.locality_hints,
            map_labels=ctx_in.map_labels,
            country_guess=ctx_in.country_guess,
            language_guess=ctx_in.language_guess,
            max_queries=s.geocode.max_queries,
        )
        candidates: list[Candidate] = []
        for q in plan.queries:
            candidates.extend(self.geocoder.search(q, country_code=country_for_search))

        # Wikidata for the top name variants (landmark-like hits preferred).
        wiki_names = (ctx_in.query_names or ocr.name_variants)[: s.wiki.max_names]
        for name in wiki_names:
            candidates.extend(self.wiki.search(name, language=ctx_in.language_guess))

        # Local landmark library.
        landmark_hits: dict[tuple[float, float], float] = {}
        if s.learning.landmarks and s.data_dir is not None:
            library = load_landmarks(
                s.landmarks_path, s.examples_path, exclude_run_id=exclude_run_id
            )
            matches = match_landmarks(
                library,
                ctx_in.query_names or ocr.name_variants,
                ctx_in.country_guess,
                s.learning.landmark_min_similarity,
            )
            for lm, score in matches:
                candidates.append(landmark_candidate(lm))
                landmark_hits[(round(lm.lat, 5), round(lm.lon, 5))] = score

        anchors = self._map_anchors(ctx_in, country_for_search)

        examples = (
            load_examples(s.examples_path, exclude_run_id=exclude_run_id)
            if s.data_dir is not None
            else []
        )
        ctx = ScoreContext(
            names=ocr.name_variants,
            stems=plan.stems,
            localized=plan.localized,
            type_key=plan.type_key,
            country_code=ctx_in.country_guess,
            locality_hints=ctx_in.locality_hints,
            anchors=anchors,
            terrain_kinds=terrain_kinds(ctx_in.terrain),
            examples=examples,
            landmark_hits=landmark_hits,
            road_names=ctx_in.road_names,
            place_names=ctx_in.place_names,
            water_names=ctx_in.water_names,
            consensus_names=ctx_in.consensus_names,
        )
        clusters = cluster_candidates(candidates, ctx, s)

        terrain_fn = None
        if s.terrain.enabled and ctx.terrain_kinds:

            def terrain_fn(lat: float, lon: float):
                return self.terrain.score(ctx.terrain_kinds, lat, lon)

        map_names_fn = None
        if s.mapcheck.enabled and (ctx.road_names or ctx.place_names or ctx.water_names):

            def map_names_fn(lat: float, lon: float):
                return self.mapcheck.score(
                    lat, lon, ctx.road_names, ctx.place_names, ctx.water_names
                )

        wiki_fn = None
        if s.wiki.geosearch:

            def wiki_fn(lat: float, lon: float):
                return self.wiki.title_match(
                    lat, lon, ocr.name_variants, language=ctx_in.language_guess
                )

        clusters = score_clusters(
            clusters,
            ctx,
            s,
            terrain_fn=terrain_fn,
            map_names_fn=map_names_fn,
            wiki_fn=wiki_fn,
        )
        result = self._build_result(
            run_id or new_run_id(), ocr, plan.queries, clusters, ctx, inputs or {}
        )
        result.warnings.extend(self.cache.errors)
        return Located(
            result=result,
            clusters=clusters,
            candidates=candidates,
            errors=[
                *self.geocoder.errors,
                *self.terrain.errors,
                *self.wiki.errors,
                *self.mapcheck.errors,
                *self.cache.errors,
            ],
        )

    def _map_anchors(self, ctx_in: ReadContext, country_code: str | None = None) -> list[Anchor]:
        """Locate map labels; "Bielice, Kożuchów" beats the many villages called Bielice."""
        anchors: list[Anchor] = []
        for label in ctx_in.map_labels[: self.settings.geocode.map_anchor_labels]:
            other_hints = [h for h in ctx_in.locality_hints if norm_key(h) != norm_key(label)]
            other_hints.sort(key=lambda h: has_cjk(h) != has_cjk(label))
            precise: list[Anchor] = []
            for hint in other_hints[:2]:
                hits = self.geocoder.search(f"{label}, {hint}", country_code=country_code)
                precise.extend(anchors_from_candidates(label, hits, ctx_in.country_guess))
            if precise:
                anchors.extend(precise)
            else:
                hits = self.geocoder.search(label, country_code=country_code)
                anchors.extend(anchors_from_candidates(label, hits, ctx_in.country_guess))
        return anchors

    def _place(self, cl: Cluster, conf: float, ctx: ScoreContext) -> Place:
        rep = cl.rep
        lat, lon = round(rep.lat, 5), round(rep.lon, 5)
        return Place(
            name=rep.name or rep.display_name.split(",")[0],
            country=display_country(rep),
            lat=lat,
            lon=lon,
            maps_url=maps_url(lat, lon),
            confidence=round(max(0.0, min(1.0, conf)), 3),
            reasons=reasons_for(cl, ctx, self.settings),
        )

    def _build_result(
        self,
        run_id: str,
        ocr: OcrSummary,
        queries: list[str],
        clusters: list[Cluster],
        ctx: ScoreContext,
        inputs: dict[str, str | None],
    ) -> RunResult:
        sc = self.settings.scoring
        created = datetime.now(UTC).isoformat(timespec="seconds")
        if not clusters:
            return RunResult(
                run_id=run_id,
                created_at=created,
                input=inputs,
                ocr=ocr,
                queries=queries,
                best=None,
                alternatives=[],
                uncertain=True,
                uncertain_reason="沒有任何查詢結果",
            )
        vision_factor = 0.6 + 0.4 * ocr.read_confidence
        top = clusters[0]
        second = clusters[1] if len(clusters) > 1 else None
        margin = top.total - (second.total if second else 0.0)
        margin_factor = 1.0 if margin >= sc.margin_full else 0.8 + 0.2 * margin / sc.margin_full
        best_conf = top.total * vision_factor * margin_factor
        best = self._place(top, best_conf, ctx)
        alternatives = [
            self._place(cl, min(cl.total * vision_factor, best.confidence), ctx)
            for cl in clusters[1:3]
        ]
        uncertain = best.confidence < sc.uncertain_threshold
        reason = None
        if uncertain:
            reasons: list[str] = []
            if not ocr.names_agree:
                if len(ocr.name_variants) >= 2:
                    reasons.append("兩次讀圖名稱不一致：" + " / ".join(ocr.name_variants))
                else:
                    reasons.append("只有一次讀圖成功")
            if ocr.read_confidence < 0.5:
                reasons.append(f"讀圖把握度低（{ocr.read_confidence:.2f}）")
            if second and margin < sc.margin_full:
                reasons.append(f"第一名與第二名分數接近（{top.total:.2f} / {second.total:.2f}）")
            if (top.features.get("name") or 0) < 0.5:
                reasons.append("名稱相似度偏低")
            if top.features.get("country") == 0.0:
                reasons.append("國家與讀圖猜測不符")
            if ctx.type_key and (top.features.get("type") or 0) < 1.0:
                reasons.append("OSM 類型與明信片類型不符")
            if len(top.sources) <= 1:
                reasons.append("只有單一來源／查詢字串找到這個位置")
            if not reasons:
                reasons.append(f"信心度 {best.confidence:.2f} 低於 {sc.uncertain_threshold}")
            reason = "；".join(reasons)
        return RunResult(
            run_id=run_id,
            created_at=created,
            input=inputs,
            ocr=ocr,
            queries=queries,
            best=best,
            alternatives=alternatives,
            uncertain=uncertain,
            uncertain_reason=reason,
        )

    # -- full run -------------------------------------------------------------

    def run(
        self,
        image: Path,
        map_image: Path | None = None,
        save: bool = True,
        save_images: bool | None = None,
    ) -> Located:
        """Read, locate, copy the screenshots into images/ and record the run.

        Storage problems (locked files in a synced folder, ...) end up in
        `result.warnings` instead of failing the run.
        """
        run_id = new_run_id()
        ocr, read_errors = self.read_images(image, map_image)
        inputs = {"image": str(image), "map": str(map_image) if map_image else None}
        located = self.locate(ocr, run_id=run_id, inputs=inputs)
        located.errors = [*read_errors, *located.errors]
        result = located.result
        result.warnings[:0] = list(dict.fromkeys(read_errors))
        if save if save_images is None else save_images:
            saved, warnings = save_screenshots(
                self.settings.images_dir,
                result,
                {"postcard": image, "map": map_image},
                sleep=self.sleep,
            )
            result.saved_images = saved
            result.warnings.extend(warnings)
        if save:
            try:
                self.save_run(located)
            except OSError as exc:
                result.warnings.append(f"run 紀錄寫入失敗：{exc}")
        return located

    def save_run(self, located: Located) -> Path:
        path = self.settings.runs_dir / f"{located.result.run_id}.json"
        record: dict[str, Any] = located.result.model_dump(mode="json")
        record["debug"] = {
            "errors": located.errors,
            "candidates": len(located.candidates),
            "clusters": [
                {
                    "name": cl.rep.name or cl.rep.display_name.split(",")[0],
                    "display_name": cl.rep.display_name,
                    "lat": cl.rep.lat,
                    "lon": cl.rep.lon,
                    "osm": f"{cl.rep.osm_key}={cl.rep.osm_value}",
                    "score": round(cl.score, 4),
                    "bonus": round(cl.bonus, 4),
                    "features": {
                        k: (round(v, 4) if v is not None else None) for k, v in cl.features.items()
                    },
                    "sources": sorted(f"{p}:{q}" for p, q in cl.sources),
                }
                for cl in located.clusters[:8]
            ],
        }
        write_run_record(path, record, sleep=self.sleep)
        return path


def run_record_path(settings: Settings, run_id: str) -> Path:
    return settings.runs_dir / f"{run_id}.json"


def write_run_record(
    path: Path, record: dict[str, Any], sleep: Callable[[float], None] = time.sleep
) -> None:
    atomic_write_text(path, json.dumps(record, ensure_ascii=False, indent=2), sleep=sleep)


def load_run(settings: Settings, run_id: str) -> dict[str, Any]:
    path = run_record_path(settings, run_id)
    if not path.is_file():
        raise FileNotFoundError(f"找不到 run 紀錄：{path}")
    return json.loads(path.read_text(encoding="utf-8"))


def output_json(result: RunResult) -> str:
    return json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2)
