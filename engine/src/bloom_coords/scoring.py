"""Score geocoder candidates, cluster them within 2 km, rank the clusters."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .config import Settings
from .models import Candidate
from .text import TYPE_OSM, has_cjk, norm_key


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


@dataclass
class Anchor:
    label: str
    lat: float
    lon: float
    name: str = ""


@dataclass
class Example:
    name: str
    lat: float
    lon: float
    name_raw: str = ""


@dataclass
class ScoreContext:
    names: list[str]
    stems: list[str]
    localized: list[str]
    type_key: str | None
    country_code: str | None
    locality_hints: list[str]
    anchors: list[Anchor] = field(default_factory=list)
    terrain_kinds: list[str] = field(default_factory=list)
    examples: list[Example] = field(default_factory=list)
    # Landmark library hits keyed by rounded coords → similarity 0..1
    landmark_hits: dict[tuple[float, float], float] = field(default_factory=dict)
    road_names: list[str] = field(default_factory=list)
    place_names: list[str] = field(default_factory=list)
    water_names: list[str] = field(default_factory=list)
    # Names that appeared in more than one vision pass (temperature / crop).
    consensus_names: list[str] = field(default_factory=list)


@dataclass
class Cluster:
    rep: Candidate
    members: list[Candidate]
    features: dict[str, float | None]
    score: float = 0.0
    bonus: float = 0.0
    notes: dict[str, str] = field(default_factory=dict)

    @property
    def sources(self) -> set[tuple[str, str]]:
        return {m.source_key for m in self.members}

    @property
    def total(self) -> float:
        return min(1.0, self.score + self.bonus)


_POI_KEYS = {"tourism", "historic", "amenity", "leisure", "natural", "man_made", "railway"}
_ANCHOR_KEYS = {"place", "natural", "waterway", "boundary", "highway", "landuse", "water"}


def _tokens(text: str) -> list[str]:
    return [t for t in norm_key(text).split() if t]


def _ngrams(tokens: list[str], n_max: int = 3) -> list[str]:
    out: list[str] = []
    for n in range(1, n_max + 1):
        for i in range(len(tokens) - n + 1):
            out.append(" ".join(tokens[i : i + n]))
    return out


def _head(c: Candidate) -> str:
    return c.name or c.display_name.split(",")[0]


def _rest_text(c: Candidate) -> str:
    return " ".join([c.display_name, *c.address.values()])


def _phrase_in(phrase: str, text: str, threshold: float = 88) -> float:
    """0..1: best fuzzy match of a phrase against word n-grams of text."""
    if not phrase.strip():
        return 0.0
    if has_cjk(phrase):
        return 1.0 if phrase.replace(" ", "") in text.replace(" ", "") else 0.0
    key = norm_key(phrase)
    if not key:
        return 0.0
    grams = _ngrams(_tokens(text), max(1, min(3, len(key.split()))))
    if not grams:
        return 0.0
    best = max(fuzz.ratio(key, g) for g in grams)
    return best / 100.0 if best >= threshold else best / 200.0


_GENERIC_ADMIN = {
    "rural", "local", "ward", "district", "municipality", "county", "province", "region",
    "prefecture", "city", "town", "village", "the", "and",
}  # fmt: skip


def _hint_match(hint: str, text: str) -> float:
    """Share of a locality hint's meaningful tokens found in the candidate's address."""
    if has_cjk(hint):
        compact = text.replace(" ", "")
        tokens = [t.replace("大字", "") for t in hint.split() if t]
        tokens = [t for t in tokens if len(t) >= 2]
        if not tokens:
            return 0.0
        return sum(1 for t in tokens if t in compact) / len(tokens)
    tokens = [t for t in norm_key(hint).split() if len(t) >= 3 and t not in _GENERIC_ADMIN]
    if not tokens:
        return 0.0
    text_tokens = _tokens(text)
    if not text_tokens:
        return 0.0
    found = sum(1 for t in tokens if max(fuzz.ratio(t, x) for x in text_tokens) >= 88)
    return found / len(tokens)


def name_feature(c: Candidate, ctx: ScoreContext) -> float:
    forms = [*ctx.names, *ctx.localized]
    heads = [h for h in {_head(c), c.display_name.split(",")[0]} if h]
    full = 0.0
    for f in forms:
        for h in heads:
            if has_cjk(f) or has_cjk(h):
                a, b = f.replace(" ", ""), h.replace(" ", "")
                sim = fuzz.ratio(a, b) / 100.0
                if a and b and (a in b or b in a):
                    sim = max(sim, 0.85)
            else:
                sim = fuzz.ratio(norm_key(f), norm_key(h)) / 100.0
            full = max(full, sim)
    stems = ctx.stems
    if not stems:
        return full
    stem_score = 0.0
    for s in stems:
        in_name = max(_phrase_in(s, h) for h in heads)
        in_rest = _phrase_in(s, _rest_text(c)) * 0.8
        stem_score = max(stem_score, in_name, in_rest)
    return 0.5 * full + 0.5 * stem_score


def type_score(c: Candidate, type_key: str | None) -> float:
    key, value = c.osm_key.lower(), c.osm_value.lower()
    if type_key:
        for k, v in TYPE_OSM.get(type_key, []):
            if key == k and (v is None or value == v):
                return 1.0
        if key in {"place", "boundary"}:
            return 0.3
        if key == "highway" or (key == "building" and value in {"house", "yes", "residential"}):
            return 0.0
        return 0.15
    if key in _POI_KEYS:
        return 0.7
    if key in {"place", "boundary"}:
        return 0.5
    if key in {"highway", "building"}:
        return 0.2
    return 0.4


def country_score(c: Candidate, cc: str | None) -> float | None:
    if not cc or not c.country_code:
        return None
    return 1.0 if c.country_code.lower() == cc else 0.0


def locality_score(c: Candidate, ctx: ScoreContext) -> tuple[float | None, list[str]]:
    hints = [
        h
        for h in ctx.locality_hints
        if not any(norm_key(h) and norm_key(h) in norm_key(n) for n in ctx.names)
    ]
    if not hints:
        return None, []
    text = _rest_text(c)
    scores = [(h, _hint_match(h, text)) for h in hints]
    matched = [h for h, s in scores if s >= 0.5]
    return sum(s for _, s in scores) / len(scores), matched


def _is_same_place(c: Candidate, a: Anchor) -> bool:
    # A homonym (e.g. the Kaldfjorden reservoir in southern Norway) found by the
    # map-label lookup must not count as map evidence for itself.
    return (
        haversine_km(c.lat, c.lon, a.lat, a.lon) < 0.2
        and fuzz.ratio(norm_key(_head(c)), norm_key(a.name or a.label)) >= 80
    )


def map_score(c: Candidate, ctx: ScoreContext, decay_km: float) -> tuple[float | None, str]:
    if not ctx.anchors:
        return None, ""
    usable = [a for a in ctx.anchors if not _is_same_place(c, a)]
    if not usable:
        return 0.0, ""
    best = min(usable, key=lambda a: haversine_km(c.lat, c.lon, a.lat, a.lon))
    d = haversine_km(c.lat, c.lon, best.lat, best.lon)
    return math.exp(-d / decay_km), f"{best.label}|{d:.1f}"


def example_bonus(
    c: Candidate, ctx: ScoreContext, same_place_km: float, region_km: float
) -> tuple[float, str]:
    best = 0.0
    note = ""
    for ex in ctx.examples:
        d = haversine_km(c.lat, c.lon, ex.lat, ex.lon)
        similar = any(
            fuzz.ratio(norm_key(n), norm_key(x)) >= 85
            for n in ctx.names
            for x in (ex.name, ex.name_raw)
            if x
        )
        if d <= same_place_km:
            value = 1.0 if similar else 0.8
        elif d <= region_km:
            value = 0.7 if similar else 0.4
        else:
            continue
        if value > best:
            best = value
            note = f"{ex.name}|{d:.1f}"
    return best, note


def weighted(features: dict[str, float | None], settings: Settings) -> float:
    w = settings.weights
    total = 0.0
    weight_sum = 0.0
    for key, value in features.items():
        if value is None:
            continue
        weight = getattr(w, key)
        total += weight * value
        weight_sum += weight
    return total / weight_sum if weight_sum else 0.0


def landmark_feature(c: Candidate, ctx: ScoreContext) -> tuple[float | None, str]:
    if not ctx.landmark_hits:
        return None, ""
    key = (round(c.lat, 5), round(c.lon, 5))
    # Also accept any hit within the cluster radius of a library entry's coords.
    best = ctx.landmark_hits.get(key)
    note = ""
    if best is None:
        for (lat, lon), score in ctx.landmark_hits.items():
            if haversine_km(c.lat, c.lon, lat, lon) <= 0.5:
                if best is None or score > best:
                    best = score
                    note = f"{lat},{lon}"
    else:
        note = f"{key[0]},{key[1]}"
    return best, note


def consensus_boost(c: Candidate, ctx: ScoreContext) -> float:
    """Small bump when the candidate name showed up in more than one vision pass."""
    if not ctx.consensus_names:
        return 0.0
    head = _head(c)
    for name in ctx.consensus_names:
        if has_cjk(name) or has_cjk(head):
            if name.replace(" ", "") and (
                name.replace(" ", "") in head.replace(" ", "")
                or head.replace(" ", "") in name.replace(" ", "")
            ):
                return 0.05
        elif fuzz.ratio(norm_key(name), norm_key(head)) >= 85:
            return 0.05
    return 0.0


def base_features(c: Candidate, ctx: ScoreContext, settings: Settings) -> dict[str, float | None]:
    loc, _ = locality_score(c, ctx)
    mp, _ = map_score(c, ctx, settings.scoring.map_decay_km)
    lm, _ = landmark_feature(c, ctx)
    return {
        "name": name_feature(c, ctx),
        "type": type_score(c, ctx.type_key),
        "country": country_score(c, ctx.country_code),
        "locality": loc,
        "map": mp,
        "landmark": lm,
        "map_names": None,
    }


def cluster_candidates(
    candidates: list[Candidate], ctx: ScoreContext, settings: Settings
) -> list[Cluster]:
    radius = settings.scoring.cluster_radius_km
    scored = [(weighted(base_features(c, ctx, settings), settings), c) for c in candidates]
    scored.sort(key=lambda t: (-t[0], t[1].rank))
    clusters: list[Cluster] = []
    for _, c in scored:
        for cl in clusters:
            if haversine_km(c.lat, c.lon, cl.rep.lat, cl.rep.lon) <= radius:
                cl.members.append(c)
                break
        else:
            clusters.append(Cluster(rep=c, members=[c], features={}))
    return clusters


def score_clusters(
    clusters: list[Cluster],
    ctx: ScoreContext,
    settings: Settings,
    terrain_fn=None,
    map_names_fn=None,
    wiki_fn=None,
) -> list[Cluster]:
    """Fill features/score for each cluster.

    Optional callables:
      terrain_fn(lat, lon) -> (score, found)
      map_names_fn(lat, lon) -> (score, hits)
      wiki_fn(lat, lon) -> (score, note)
    """
    sc = settings.scoring
    for cl in clusters:
        rep = cl.rep
        feats = base_features(rep, ctx, settings)
        _, matched = locality_score(rep, ctx)
        _, map_note = map_score(rep, ctx, sc.map_decay_km)
        lm_score, lm_note = landmark_feature(rep, ctx)
        n_sources = len(cl.sources)
        feats["agreement"] = min(1.0, (n_sources - 1) / 4)
        feats["terrain"] = None
        feats["map_names"] = None
        cl.features = feats
        cl.notes = {
            "locality": ", ".join(matched),
            "map": map_note,
            "sources": str(n_sources),
        }
        if lm_note:
            cl.notes["landmark"] = f"{lm_score:.2f}|{lm_note}"
        bonus, ex_note = example_bonus(
            rep, ctx, sc.example_same_place_km, sc.example_same_region_km
        )
        cl.bonus = settings.weights.examples * bonus + consensus_boost(rep, ctx)
        if ex_note:
            cl.notes["examples"] = ex_note
        cl.score = weighted(feats, settings)

    clusters.sort(key=lambda c: -c.total)

    def _apply_top(fn, key: str, top_n: int, note_key: str) -> None:
        if fn is None:
            return
        top = clusters[:top_n]
        for cl in clusters:
            if cl in top:
                value, detail = fn(cl.rep.lat, cl.rep.lon)
                cl.features[key] = value
                if isinstance(detail, list):
                    cl.notes[note_key] = ",".join(detail)
                elif detail:
                    cl.notes[note_key] = str(detail)
                if value is not None:
                    cl.notes[f"{note_key}_checked"] = "1"
            elif key == "terrain":
                cl.features[key] = 0.5
            cl.score = weighted(cl.features, settings)
        clusters.sort(key=lambda c: -c.total)

    if terrain_fn is not None and ctx.terrain_kinds:
        _apply_top(terrain_fn, "terrain", settings.terrain.top_clusters, "terrain")
    if map_names_fn is not None and (ctx.road_names or ctx.place_names or ctx.water_names):
        _apply_top(map_names_fn, "map_names", settings.mapcheck.top_clusters, "map_names")
    if wiki_fn is not None:
        top = clusters[: settings.wiki.geosearch_top_clusters]
        for cl in top:
            value, note = wiki_fn(cl.rep.lat, cl.rep.lon)
            if value:
                cl.bonus += 0.05 * value
                if note:
                    cl.notes["wiki"] = note
        clusters.sort(key=lambda c: -c.total)
    return clusters


def anchors_from_candidates(label: str, hits: list[Candidate], country: str | None) -> list[Anchor]:
    usable = [h for h in hits if h.osm_key.lower() in _ANCHOR_KEYS]
    if country:
        same = [h for h in usable if h.country_code == country]
        if same:
            usable = same
    key = norm_key(label)
    named = [h for h in usable if fuzz.ratio(norm_key(_head(h)), key) >= 80]
    return [Anchor(label=label, lat=h.lat, lon=h.lon, name=_head(h)) for h in (named or usable)]


TERRAIN_ZH = {"coastline": "海岸線", "lake": "湖泊", "mountain": "山峰", "river": "河流"}


def reasons_for(cl: Cluster, ctx: ScoreContext, settings: Settings) -> list[str]:
    f = cl.features
    rep = cl.rep
    out: list[str] = []
    out.append(f"名稱相似度 {f['name']:.2f}（{_head(rep)}）")
    osm = f"{rep.osm_key}={rep.osm_value}"
    if ctx.type_key:
        if (f.get("type") or 0) >= 1.0:
            out.append(f"類型相符：{osm}（預期 {ctx.type_key}）")
        else:
            out.append(f"類型不符：{osm}（預期 {ctx.type_key}）")
    else:
        out.append(f"OSM 類型：{osm}")
    if f.get("country") is not None:
        cc = rep.country_code.upper()
        if f["country"] == 1.0:
            out.append(f"國家相符：{cc}")
        else:
            out.append(f"國家不符：{cc}（讀圖猜 {str(ctx.country_code).upper()}）")
    if f.get("locality") is not None:
        if cl.notes.get("locality"):
            out.append(f"地址含明信片地區：{cl.notes['locality']}")
        else:
            out.append("地址不含明信片上的地區")
    if cl.notes.get("map"):
        label, dist = cl.notes["map"].split("|")
        out.append(f"離地圖地名「{label}」{dist} 公里")
    if f.get("terrain") is not None and cl.notes.get("terrain_checked"):
        found = [TERRAIN_ZH.get(k, k) for k in cl.notes.get("terrain", "").split(",") if k]
        radius_km = settings.terrain.radius_m / 1000
        if found:
            out.append(f"{radius_km:g} 公里內有{'、'.join(found)}（地形吻合）")
        else:
            out.append(f"{radius_km:g} 公里內沒找到地圖描述的地形")
    out.append(
        f"{cl.notes.get('sources', '1')} 個來源／查詢字串的結果落在 "
        f"{settings.scoring.cluster_radius_km:g} 公里內"
    )
    if cl.notes.get("examples"):
        name, dist = cl.notes["examples"].split("|")
        out.append(f"examples.jsonl 有相近的範例「{name}」（{dist} 公里）")
    if cl.notes.get("landmark"):
        score, _ = cl.notes["landmark"].split("|", 1)
        out.append(f"命中本機地標庫（相似度 {score}）")
    if f.get("map_names") is not None and cl.notes.get("map_names_checked"):
        hits = [h for h in cl.notes.get("map_names", "").split(",") if h]
        if hits:
            out.append(f"地圖標籤在附近找到 {len(hits)} 個：{'、'.join(hits[:3])}")
        else:
            out.append("地圖標籤在附近都沒找到")
    if cl.notes.get("wiki"):
        title, dist = cl.notes["wiki"].split("|", 1)
        out.append(f"附近 Wikipedia「{title}」相符（{dist} m）")
    return out


def display_country(c: Candidate) -> str | None:
    if c.country:
        return c.country
    m = re.search(r",\s*([^,]+)$", c.display_name)
    return m.group(1).strip() if m else (c.country_code.upper() or None)
