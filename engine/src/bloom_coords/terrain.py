"""Optional terrain check against OSM via Overpass."""

from __future__ import annotations

import httpx

from .cache import HttpCache
from .config import TerrainConfig

# terrain kind -> words the vision model may use (English / 中文 / 日本語)
TERRAIN_WORDS: dict[str, tuple[str, ...]] = {
    "coastline": (
        "coast",
        "coastline",
        "sea",
        "ocean",
        "shore",
        "beach",
        "fjord",
        "bay",
        "海岸",
        "海",
        "峽灣",
        "峡湾",
        "フィヨルド",
        "海岸線",
        "湾",
    ),
    "lake": ("lake", "pond", "reservoir", "湖", "池"),
    "mountain": ("mountain", "mountains", "hill", "hills", "peak", "山", "山區", "山地"),
    "river": ("river", "stream", "河", "川", "溪"),
}

# kind -> Overpass selector (radius in metres is filled in)
_SELECTORS: dict[str, str] = {
    "coastline": 'way["natural"="coastline"](around:{r},{lat},{lon});',
    "lake": 'nwr["natural"="water"](around:{r},{lat},{lon});',
    "mountain": 'node["natural"="peak"](around:{r},{lat},{lon});',
    "river": 'way["waterway"="river"](around:{r},{lat},{lon});',
}


def terrain_kinds(terrain: list[str]) -> list[str]:
    blob = " ".join(terrain).lower()
    kinds: list[str] = []
    for kind, words in TERRAIN_WORDS.items():
        if any(w in blob for w in words):
            kinds.append(kind)
    return kinds


class TerrainChecker:
    def __init__(
        self,
        config: TerrainConfig,
        client: httpx.Client,
        cache: HttpCache,
        user_agent: str = "bloom-coords/0.1 (personal use)",
    ) -> None:
        self.config = config
        self.client = client
        self.cache = cache
        self.user_agent = user_agent
        self.errors: list[str] = []

    def has_feature(self, kind: str, lat: float, lon: float) -> bool | None:
        selector = _SELECTORS.get(kind)
        if not selector:
            return None
        radius = self.config.radius_m * (2 if kind == "mountain" else 1)
        query = (
            "[out:json][timeout:25];("
            + selector.format(r=radius, lat=f"{lat:.4f}", lon=f"{lon:.4f}")
            + ");out ids 1;"
        )
        key = HttpCache.make_key(self.config.overpass_url, body=query)
        data = self.cache.get(key)
        if data is None:
            try:
                # overpass-api.de answers 406 to requests without a User-Agent.
                res = self.client.post(
                    self.config.overpass_url,
                    data={"data": query},
                    headers={"User-Agent": self.user_agent},
                    timeout=self.config.timeout_s,
                )
                res.raise_for_status()
                data = res.json()
            except (httpx.HTTPError, ValueError) as exc:
                self.errors.append(f"overpass({kind}): {exc}")
                return None
            self.cache.put(key, data)
        return bool(data.get("elements"))

    def score(self, kinds: list[str], lat: float, lon: float) -> tuple[float | None, list[str]]:
        checked = 0
        found: list[str] = []
        for kind in kinds:
            ok = self.has_feature(kind, lat, lon)
            if ok is None:
                continue
            checked += 1
            if ok:
                found.append(kind)
        if not checked:
            return None, []
        return len(found) / checked, found
