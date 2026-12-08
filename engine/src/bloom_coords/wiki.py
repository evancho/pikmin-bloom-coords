"""Free Wikidata + Wikipedia lookups (no API key).

Wikidata: `wbsearchentities` then `wbgetentities` for coordinates (P625) and
country (P17 → ISO 3166-1 alpha-2 via P297). Landmark-like instance-of (P31)
types are preferred over bare settlements.

Wikipedia: `list=geosearch` around a candidate; a page whose title looks like
the postcard name is soft confirmation (used by scoring, not as a new candidate).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

from .cache import HttpCache
from .config import WikiConfig
from .geocode import RateLimiter
from .models import Candidate
from .text import COUNTRIES, has_cjk, language_code, norm_key

# Wikidata Q-ids that are towns/admin areas rather than landmarks. Prefer others.
_SETTLEMENT = {
    "Q515",  # city
    "Q3957",  # town
    "Q532",  # village
    "Q486972",  # human settlement
    "Q1549591",  # big city
    "Q7930989",  # city/town
    "Q15284",  # municipality
    "Q56061",  # administrative territorial entity
    "Q123705",  # neighborhood
}

# Landmark-ish P31 values (church, shrine, park, bridge, lake, island, museum, ...)
_LANDMARK = {
    "Q16970",  # church building
    "Q32815",  # mosque
    "Q44539",  # temple
    "Q697295",  # shrine
    "Q22698",  # park
    "Q12280",  # bridge
    "Q23397",  # lake
    "Q23442",  # island
    "Q33506",  # museum
    "Q23413",  # castle
    "Q570116",  # tourist attraction
    "Q41176",  # building
    "Q8502",  # mountain
    "Q40080",  # beach
    "Q55488",  # railway station
    "Q928830",  # metro station
    "Q483452",  # restaurant
    "Q11707",  # restaurant (alt)
    "Q4989906",  # monument
    "Q839954",  # archaeological site
}


def _label(entity: dict[str, Any], langs: list[str]) -> str:
    labels = entity.get("labels") or {}
    for lang in langs:
        if lang in labels and labels[lang].get("value"):
            return str(labels[lang]["value"])
    if labels:
        return str(next(iter(labels.values())).get("value") or "")
    return ""


def _aliases(entity: dict[str, Any], langs: list[str]) -> list[str]:
    out: list[str] = []
    aliases = entity.get("aliases") or {}
    for lang in langs:
        for row in aliases.get(lang) or []:
            v = str(row.get("value") or "")
            if v and v not in out:
                out.append(v)
    return out


def _claim_ids(entity: dict[str, Any], prop: str) -> list[str]:
    out: list[str] = []
    for claim in (entity.get("claims") or {}).get(prop) or []:
        snak = claim.get("mainsnak") or {}
        if snak.get("snaktype") != "value":
            continue
        value = (snak.get("datavalue") or {}).get("value") or {}
        if isinstance(value, dict) and value.get("id"):
            out.append(str(value["id"]))
    return out


def _coord(entity: dict[str, Any]) -> tuple[float, float] | None:
    for claim in (entity.get("claims") or {}).get("P625") or []:
        snak = claim.get("mainsnak") or {}
        if snak.get("snaktype") != "value":
            continue
        value = (snak.get("datavalue") or {}).get("value") or {}
        if "latitude" in value and "longitude" in value:
            return float(value["latitude"]), float(value["longitude"])
    return None


def _wiki_score(entity: dict[str, Any]) -> float:
    kinds = set(_claim_ids(entity, "P31"))
    if kinds & _LANDMARK:
        return 1.0
    if kinds & _SETTLEMENT:
        return 0.35
    if kinds:
        return 0.6
    return 0.5


class WikiClient:
    def __init__(
        self,
        config: WikiConfig,
        client: httpx.Client,
        cache: HttpCache,
        user_agent: str,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.client = client
        self.cache = cache
        self.user_agent = user_agent
        self.limiter = RateLimiter(config.min_interval_s, sleep=sleep)
        self.errors: list[str] = []
        self._iso_cache: dict[str, str] = {}

    def _get(self, url: str, params: dict[str, Any]) -> Any:
        key = HttpCache.make_key(url, params)
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        self.limiter.wait()
        res = self.client.get(
            url,
            params=params,
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
            timeout=self.config.timeout_s,
        )
        res.raise_for_status()
        data = res.json()
        self.cache.put(key, data)
        return data

    def _country_code(self, country_qid: str | None) -> str:
        if not country_qid:
            return ""
        if country_qid in self._iso_cache:
            return self._iso_cache[country_qid]
        # Known countries from our table first (Q20 = Norway etc. via P297 lookup).
        try:
            data = self._get(
                self.config.wikidata_url,
                {
                    "action": "wbgetentities",
                    "ids": country_qid,
                    "props": "claims",
                    "format": "json",
                },
            )
            entity = (data.get("entities") or {}).get(country_qid) or {}
            for claim in (entity.get("claims") or {}).get("P297") or []:
                snak = claim.get("mainsnak") or {}
                value = (snak.get("datavalue") or {}).get("value")
                if isinstance(value, str) and len(value) == 2:
                    code = value.lower()
                    self._iso_cache[country_qid] = code
                    return code
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self.errors.append(f"wikidata(country {country_qid}): {exc}")
        self._iso_cache[country_qid] = ""
        return ""

    def search(self, query: str, language: str | None = None) -> list[Candidate]:
        if not self.config.wikidata or not query.strip():
            return []
        lang = language_code(language) or "en"
        # Wikidata labels for Norwegian are under "nb", not ISO 639-1 "no".
        wd_lang = {"no": "nb", "iw": "he"}.get(lang, lang)
        try:
            found = self._get(
                self.config.wikidata_url,
                {
                    "action": "wbsearchentities",
                    "search": query,
                    "language": wd_lang,
                    "uselang": wd_lang,
                    "type": "item",
                    "limit": self.config.results_per_query,
                    "format": "json",
                },
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self.errors.append(f"wikidata(search {query}): {exc}")
            return []
        ids = [str(row["id"]) for row in found.get("search") or [] if row.get("id")]
        if not ids:
            return []
        try:
            entities = self._get(
                self.config.wikidata_url,
                {
                    "action": "wbgetentities",
                    "ids": "|".join(ids),
                    "props": "claims|labels|descriptions|aliases",
                    "languages": f"{wd_lang}|en",
                    "format": "json",
                },
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self.errors.append(f"wikidata(entities {query}): {exc}")
            return []
        langs = [wd_lang, "en"]
        ranked: list[tuple[float, Candidate]] = []
        for i, qid in enumerate(ids):
            entity = (entities.get("entities") or {}).get(qid) or {}
            if entity.get("missing") is not None:
                continue
            coords = _coord(entity)
            if coords is None:
                continue
            lat, lon = coords
            name = _label(entity, langs)
            aliases = _aliases(entity, langs)
            country_qid = next(iter(_claim_ids(entity, "P17")), None)
            cc = self._country_code(country_qid)
            country = ""
            if cc and cc in COUNTRIES:
                aliases_list = COUNTRIES[cc][1]
                english = next(
                    (a for a in aliases_list if a.isascii() and a.isalpha()),
                    aliases_list[0] if aliases_list else cc,
                )
                country = english.title() if english.islower() else english
            score = _wiki_score(entity)
            display = ", ".join(x for x in (name, country) if x) or name
            ranked.append(
                (
                    score,
                    Candidate(
                        provider="wikidata",
                        query=query,
                        rank=i,
                        name=name,
                        display_name=display,
                        lat=lat,
                        lon=lon,
                        osm_key="wikidata",
                        osm_value=qid,
                        country_code=cc,
                        country=country,
                        address={
                            "aliases": " ".join(aliases),
                            "qid": qid,
                            "landmark_score": f"{score:.2f}",
                        },
                    ),
                )
            )
        ranked.sort(key=lambda t: (-t[0], t[1].rank))
        return [c for _, c in ranked]

    def wikipedia_url(self, language: str | None) -> str:
        lang = language_code(language) or "en"
        return self.config.wikipedia_url.format(lang=lang)

    def geosearch(
        self, lat: float, lon: float, language: str | None = None
    ) -> list[dict[str, Any]]:
        if not self.config.geosearch:
            return []
        url = self.wikipedia_url(language)
        try:
            data = self._get(
                url,
                {
                    "action": "query",
                    "list": "geosearch",
                    "gscoord": f"{lat:.5f}|{lon:.5f}",
                    "gsradius": self.config.geosearch_radius_m,
                    "gslimit": 20,
                    "format": "json",
                },
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self.errors.append(f"wikipedia(geosearch {lat},{lon}): {exc}")
            return []
        return list((data.get("query") or {}).get("geosearch") or [])

    def title_match(
        self, lat: float, lon: float, names: list[str], language: str | None = None
    ) -> tuple[float, str]:
        """0..1: best fuzzy match of a nearby Wikipedia page title to one of `names`."""
        pages = self.geosearch(lat, lon, language)
        if not pages or not names:
            return 0.0, ""
        from rapidfuzz import fuzz

        best = 0.0
        note = ""
        for page in pages:
            title = str(page.get("title") or "")
            if not title:
                continue
            for name in names:
                if has_cjk(name) or has_cjk(title):
                    a, b = name.replace(" ", ""), title.replace(" ", "")
                    score = fuzz.ratio(a, b) / 100.0
                    if a and b and (a in b or b in a):
                        score = max(score, 0.9)
                else:
                    score = fuzz.token_set_ratio(norm_key(name), norm_key(title)) / 100.0
                if score > best:
                    best = score
                    note = f"{title}|{page.get('dist', 0)}"
        return (best if best >= 0.7 else 0.0), note
