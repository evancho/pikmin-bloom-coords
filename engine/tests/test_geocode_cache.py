import json
import time

import httpx

from bloom_coords.cache import HttpCache
from bloom_coords.geocode import Geocoder, RateLimiter

NOMINATIM_ROWS = [
    {
        "name": f"Place {i}",
        "display_name": f"Place {i}, Norge",
        "lat": str(69 + i / 100),
        "lon": "18.7",
        "category": "amenity",
        "type": "place_of_worship",
        "address": {"country": "Norge", "country_code": "no"},
    }
    for i in range(8)
]
PHOTON = {
    "features": [
        {
            "geometry": {"coordinates": [18.7441840, 69.6805870]},
            "properties": {
                "name": "Kvaløy kirke",
                "osm_key": "amenity",
                "osm_value": "place_of_worship",
                "countrycode": "NO",
                "country": "Norge",
                "city": "Tromsø",
            },
        }
    ]
}


def make(settings, tmp_path, sleeps):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if "nominatim" in request.url.host:
            return httpx.Response(200, json=NOMINATIM_ROWS)
        return httpx.Response(200, json=PHOTON)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    cache = HttpCache(tmp_path / "cache.sqlite", ttl_days=30)
    return Geocoder(settings.geocode, client, cache, sleep=sleeps.append), calls


def test_user_agent_limit_and_parsing(settings, tmp_path):
    geo, calls = make(settings, tmp_path, [])
    hits = geo.search("Kaldfjord kirke")
    nominatim = [h for h in hits if h.provider == "nominatim"]
    photon = [h for h in hits if h.provider == "photon"]
    assert len(nominatim) == 5
    assert photon[0].name == "Kvaløy kirke"
    assert photon[0].country_code == "no"
    assert photon[0].lat == 69.6805870 and photon[0].lon == 18.7441840
    for req in calls:
        assert req.headers["User-Agent"] == "bloom-coords/0.1 (personal use)"
    nom_req = next(r for r in calls if "nominatim" in r.url.host)
    assert nom_req.url.params["limit"] == "5"
    assert nom_req.url.params["format"] == "jsonv2"


def test_cache_avoids_second_request(settings, tmp_path):
    geo, calls = make(settings, tmp_path, [])
    geo.search("Kaldfjord kirke")
    first = len(calls)
    geo.search("Kaldfjord kirke")
    assert len(calls) == first
    assert geo.network_requests == first


def test_nominatim_is_rate_limited(settings, tmp_path):
    sleeps: list[float] = []
    geo, _ = make(settings, tmp_path, sleeps)
    geo.search("one")
    geo.search("two")
    geo.search("three")
    assert len(sleeps) == 2
    assert all(0 < s <= 1.0 for s in sleeps)


def test_rate_limiter_with_fake_clock():
    now = [100.0]
    slept: list[float] = []

    def sleep(s: float) -> None:
        slept.append(s)
        now[0] += s

    rl = RateLimiter(1.0, sleep=sleep, clock=lambda: now[0])
    rl.wait()
    now[0] += 0.3
    rl.wait()
    assert len(slept) == 1 and abs(slept[0] - 0.7) < 1e-9


def test_cache_ttl(tmp_path, monkeypatch):
    cache = HttpCache(tmp_path / "c.sqlite", ttl_days=30)
    key = HttpCache.make_key("https://x", {"q": "a"})
    cache.put(key, {"ok": 1})
    assert cache.get(key) == {"ok": 1}
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 31 * 86400)
    assert cache.get(key) is None
    assert cache.purge_expired() == 1


def test_http_errors_are_collected_not_raised(settings, tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, content=json.dumps({}))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    geo = Geocoder(settings.geocode, client, HttpCache(None), sleep=lambda s: None)
    assert geo.search("x") == []
    assert len(geo.errors) == 2
