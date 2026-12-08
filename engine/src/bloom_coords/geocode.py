"""Nominatim + Photon lookups with a 1 req/s Nominatim limit and SQLite cache."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Any

import httpx

from .cache import HttpCache
from .config import GeocodeConfig
from .models import Candidate


class RateLimiter:
    def __init__(
        self,
        min_interval_s: float,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.min_interval_s = min_interval_s
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is not None:
            remaining = self._last + self.min_interval_s - self._clock()
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._clock()


REVERSE_POI_MAX_M = 50.0

_POI_ADDRESS_KEYS = (
    "amenity",
    "tourism",
    "historic",
    "leisure",
    "shop",
    "building",
    "man_made",
    "natural",
)
_LOCALITY_KEYS = ("hamlet", "village", "suburb", "town", "city", "municipality", "county")


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(a))


def _address_label(address: dict[str, str], display: str) -> str:
    for key in _POI_ADDRESS_KEYS:
        if address.get(key):
            return address[key]
    locality = next((address[k] for k in _LOCALITY_KEYS if address.get(k)), "")
    road = address.get("road", "")
    if road:
        return f"{road}, {locality}" if locality else road
    if locality:
        return locality
    parts = [p.strip() for p in display.split(",")]
    return next((p for p in parts if p and not any(ch.isdigit() for ch in p)), "")


def _photon_display(props: dict[str, Any]) -> str:
    keys = ("name", "street", "locality", "district", "city", "county", "state", "country")
    parts: list[str] = []
    for k in keys:
        v = props.get(k)
        if v and v not in parts:
            parts.append(str(v))
    return ", ".join(parts)


class Geocoder:
    def __init__(
        self,
        config: GeocodeConfig,
        client: httpx.Client,
        cache: HttpCache,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.client = client
        self.cache = cache
        self.limiter = RateLimiter(config.nominatim_min_interval_s, sleep=sleep)
        self.errors: list[str] = []
        self.network_requests = 0

    def _get_json(self, url: str, params: dict[str, Any], rate_limited: bool) -> Any:
        key = HttpCache.make_key(url, params)
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        if rate_limited:
            self.limiter.wait()
        self.network_requests += 1
        res = self.client.get(
            url,
            params=params,
            headers={"User-Agent": self.config.user_agent, "Accept": "application/json"},
            timeout=self.config.timeout_s,
        )
        res.raise_for_status()
        data = res.json()
        self.cache.put(key, data)
        return data

    def nominatim(self, query: str, country_codes: str | None = None) -> list[Candidate]:
        url = self.config.nominatim_url.rstrip("/") + "/search"
        params: dict[str, Any] = {
            "q": query,
            "format": "jsonv2",
            "limit": self.config.results_per_query,
            "addressdetails": 1,
        }
        if country_codes:
            params["countrycodes"] = country_codes
        data = self._get_json(url, params, rate_limited=True) or []
        out: list[Candidate] = []
        for i, row in enumerate(data[: self.config.results_per_query]):
            address = {k: str(v) for k, v in (row.get("address") or {}).items()}
            out.append(
                Candidate(
                    provider="nominatim",
                    query=query,
                    rank=i,
                    name=str(row.get("name") or ""),
                    display_name=str(row.get("display_name") or ""),
                    lat=float(row["lat"]),
                    lon=float(row["lon"]),
                    osm_key=str(row.get("category") or row.get("class") or ""),
                    osm_value=str(row.get("type") or ""),
                    country_code=str(address.get("country_code") or "").lower(),
                    country=str(address.get("country") or ""),
                    address=address,
                )
            )
        return out

    def photon(self, query: str, country_codes: str | None = None) -> list[Candidate]:
        url = self.config.photon_url.rstrip("/") + "/api/"
        params: dict[str, Any] = {"q": query, "limit": self.config.results_per_query}
        # Photon takes a single ISO code (or comma-separated); empty means world-wide.
        if country_codes:
            params["countrycode"] = country_codes.split(",")[0]
        data = self._get_json(url, params, rate_limited=False) or {}
        out: list[Candidate] = []
        for i, feat in enumerate((data.get("features") or [])[: self.config.results_per_query]):
            props = feat.get("properties") or {}
            lon, lat = feat["geometry"]["coordinates"][:2]
            address = {
                k: str(props[k])
                for k in ("street", "locality", "district", "city", "county", "state", "country")
                if props.get(k)
            }
            out.append(
                Candidate(
                    provider="photon",
                    query=query,
                    rank=i,
                    name=str(props.get("name") or ""),
                    display_name=_photon_display(props),
                    lat=float(lat),
                    lon=float(lon),
                    osm_key=str(props.get("osm_key") or ""),
                    osm_value=str(props.get("osm_value") or ""),
                    country_code=str(props.get("countrycode") or "").lower(),
                    country=str(props.get("country") or ""),
                    address=address,
                )
            )
        return out

    def _reverse_json(self, lat: float, lon: float, layer: str | None) -> dict[str, Any] | None:
        url = self.config.nominatim_url.rstrip("/") + "/reverse"
        params: dict[str, Any] = {
            "lat": f"{lat:.6f}",
            "lon": f"{lon:.6f}",
            "format": "jsonv2",
            "zoom": 18,
            "addressdetails": 1,
        }
        if layer:
            params["layer"] = layer
        data = self._get_json(url, params, rate_limited=True)
        if not isinstance(data, dict) or data.get("error") or "lat" not in data:
            return None
        return data

    def reverse(self, lat: float, lon: float) -> Candidate | None:
        """Name for a coordinate, in the local language.

        A named POI right at the point wins (a plain reverse lookup tends to return the
        nearest house number instead of the church next to it); otherwise the address
        is turned into "road, village" rather than a bare house number.
        """
        data: dict[str, Any] | None = None
        try:
            poi = self._reverse_json(lat, lon, "poi")
        except httpx.HTTPError:
            poi = None
        if poi and str(poi.get("name") or "").strip():
            dist_m = _distance_m(lat, lon, float(poi["lat"]), float(poi["lon"]))
            if dist_m <= REVERSE_POI_MAX_M:
                data = poi
        if data is None:
            data = self._reverse_json(lat, lon, None)
        if data is None:
            return None
        address = {k: str(v) for k, v in (data.get("address") or {}).items()}
        display = str(data.get("display_name") or "")
        return Candidate(
            provider="nominatim",
            query=f"reverse:{lat},{lon}",
            rank=0,
            name=str(data.get("name") or "").strip() or _address_label(address, display),
            display_name=display,
            lat=float(data["lat"]),
            lon=float(data["lon"]),
            osm_key=str(data.get("category") or ""),
            osm_value=str(data.get("type") or ""),
            country_code=str(address.get("country_code") or "").lower(),
            country=str(address.get("country") or ""),
            address=address,
        )

    def search(self, query: str, country_code: str | None = None) -> list[Candidate]:
        codes = country_code.lower() if country_code and self.config.country_filter else None
        hits: list[Candidate] = []
        for name, provider in (("nominatim", self.nominatim), ("photon", self.photon)):
            try:
                hits.extend(provider(query, country_codes=codes))
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                self.errors.append(f"{name}({query}): {exc}")
        return hits
