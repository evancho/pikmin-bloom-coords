"""Cross-check map-screenshot labels against OSM names near a candidate.

One Overpass query lists named roads, places and water within `radius_m` of
the candidate; we then fuzzy-match the vision model's road_names / place_names /
water_names against that list. More hits → higher score.
"""

from __future__ import annotations

from typing import Any

import httpx
from rapidfuzz import fuzz

from .cache import HttpCache
from .config import MapCheckConfig
from .text import has_cjk, norm_key


def _query(lat: float, lon: float, radius_m: int) -> str:
    around = f"(around:{radius_m},{lat:.5f},{lon:.5f})"
    # Named roads / places / water only — keep the reply small and cacheable.
    return (
        f"[out:json][timeout:25];("
        f'way["highway"]["name"]{around};'
        f'node["place"]["name"]{around};'
        f'nwr["natural"~"water|coastline|bay|fjord"]["name"]{around};'
        f'way["waterway"]["name"]{around};'
        f'nwr["tourism"]["name"]{around};'
        f'nwr["amenity"]["name"]{around};'
        f'nwr["historic"]["name"]{around};'
        f'nwr["leisure"]["name"]{around};'
        f");out tags center;"
    )


def _bucket(tags: dict[str, str]) -> str:
    if tags.get("highway"):
        return "road"
    if tags.get("waterway") or tags.get("natural") in {
        "water",
        "coastline",
        "bay",
        "fjord",
        "strait",
    }:
        return "water"
    return "place"


def _match(needle: str, haystack: list[str], threshold: float = 85.0) -> str | None:
    if not needle.strip() or not haystack:
        return None
    if has_cjk(needle):
        compact = needle.replace(" ", "")
        for h in haystack:
            if compact and compact in h.replace(" ", ""):
                return h
            if fuzz.ratio(compact, h.replace(" ", "")) >= threshold:
                return h
        return None
    key = norm_key(needle)
    best = ""
    best_score = 0.0
    for h in haystack:
        score = float(max(fuzz.ratio(key, norm_key(h)), fuzz.token_set_ratio(key, norm_key(h))))
        if score > best_score:
            best_score = score
            best = h
    return best if best_score >= threshold else None


class MapChecker:
    def __init__(
        self,
        config: MapCheckConfig,
        client: httpx.Client,
        cache: HttpCache,
        overpass_url: str,
        user_agent: str,
    ) -> None:
        self.config = config
        self.client = client
        self.cache = cache
        self.overpass_url = overpass_url
        self.user_agent = user_agent
        self.errors: list[str] = []

    def nearby_names(self, lat: float, lon: float) -> dict[str, list[str]]:
        """Names around (lat, lon), keyed by road / place / water."""
        if not self.config.enabled:
            return {"road": [], "place": [], "water": []}
        query = _query(lat, lon, self.config.radius_m)
        key = HttpCache.make_key(self.overpass_url, body=query)
        data: Any = self.cache.get(key)
        if data is None:
            try:
                res = self.client.post(
                    self.overpass_url,
                    data={"data": query},
                    headers={"User-Agent": self.user_agent},
                    timeout=self.config.timeout_s,
                )
                res.raise_for_status()
                data = res.json()
            except (httpx.HTTPError, ValueError) as exc:
                self.errors.append(f"mapcheck({lat:.4f},{lon:.4f}): {exc}")
                return {"road": [], "place": [], "water": []}
            self.cache.put(key, data)
        buckets: dict[str, list[str]] = {"road": [], "place": [], "water": []}
        seen: set[tuple[str, str]] = set()
        for el in data.get("elements") or []:
            tags = el.get("tags") or {}
            name = str(tags.get("name") or "").strip()
            if not name:
                continue
            bucket = _bucket(tags)
            item = (bucket, name)
            if item in seen:
                continue
            seen.add(item)
            buckets[bucket].append(name)
        return buckets

    def score(
        self,
        lat: float,
        lon: float,
        road_names: list[str],
        place_names: list[str],
        water_names: list[str],
    ) -> tuple[float | None, list[str]]:
        labels = [
            *(("road", n) for n in road_names),
            *(("place", n) for n in place_names),
            *(("water", n) for n in water_names),
        ][: self.config.max_labels]
        if not labels:
            return None, []
        nearby = self.nearby_names(lat, lon)
        if not any(nearby.values()) and self.errors:
            return None, []
        hits: list[str] = []
        for bucket, name in labels:
            matched = _match(name, nearby.get(bucket) or [])
            if matched is None and bucket != "place":
                # A road label sometimes lands as a place name in OSM.
                matched = _match(name, nearby.get("place") or [])
            if matched is not None:
                hits.append(f"{name}→{matched}")
        return len(hits) / len(labels), hits
