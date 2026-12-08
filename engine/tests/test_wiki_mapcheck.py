"""Wikidata search, Wikipedia geosearch, country filter, map-label Overpass check."""

import httpx
import pytest

from bloom_coords.geocode import Geocoder
from bloom_coords.mapcheck import MapChecker, _match
from bloom_coords.models import VisionRead
from bloom_coords.pipeline import merge_context, summarize_reads
from bloom_coords.wiki import WikiClient

from .conftest import make_engine


class Tape(httpx.BaseTransport):
    def __init__(self, routes: dict[str, object]) -> None:
        self.routes = routes
        self.seen: list[str] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        key = f"{request.method} {request.url}"
        self.seen.append(key)
        # Match by substring so query-param order does not matter.
        for pattern, payload in self.routes.items():
            if pattern in key:
                if isinstance(payload, httpx.Response):
                    return payload
                return httpx.Response(200, json=payload)
        return httpx.Response(404, json={"error": key})


def test_wikidata_prefers_landmark_with_coordinates(settings):
    routes = {
        "wbsearchentities": {
            "search": [
                {"id": "Q1", "label": "Kaldfjord"},
                {"id": "Q2", "label": "Kvaløy kirke"},
            ]
        },
        "wbgetentities": {
            "entities": {
                "Q1": {
                    "labels": {"en": {"value": "Kaldfjord"}},
                    "claims": {
                        "P31": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {
                                        "value": {"id": "Q532"},
                                        "type": "wikibase-entityid",
                                    },
                                }
                            }
                        ],
                        "P625": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {
                                        "value": {
                                            "latitude": 69.68,
                                            "longitude": 18.74,
                                        },
                                        "type": "globecoordinate",
                                    },
                                }
                            }
                        ],
                        "P17": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {
                                        "value": {"id": "Q20"},
                                        "type": "wikibase-entityid",
                                    },
                                }
                            }
                        ],
                    },
                },
                "Q2": {
                    "labels": {
                        "en": {"value": "Kvaløy Church"},
                        "nb": {"value": "Kvaløy kirke"},
                    },
                    "aliases": {"nb": [{"value": "Kvaløy kyrkje"}]},
                    "claims": {
                        "P31": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {
                                        "value": {"id": "Q16970"},
                                        "type": "wikibase-entityid",
                                    },
                                }
                            }
                        ],
                        "P625": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {
                                        "value": {
                                            "latitude": 69.6806,
                                            "longitude": 18.7442,
                                        },
                                        "type": "globecoordinate",
                                    },
                                }
                            }
                        ],
                        "P17": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {
                                        "value": {"id": "Q20"},
                                        "type": "wikibase-entityid",
                                    },
                                }
                            }
                        ],
                    },
                },
                "Q20": {
                    "claims": {
                        "P297": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {"value": "NO", "type": "string"},
                                }
                            }
                        ]
                    }
                },
            }
        },
    }
    tape = Tape(routes)
    client = httpx.Client(transport=tape)
    from bloom_coords.cache import HttpCache

    wiki = WikiClient(settings.wiki, client, HttpCache(None), settings.geocode.user_agent)
    hits = wiki.search("Kvaløy kirke", language="nb")
    assert hits[0].name == "Kvaløy kirke"
    assert hits[0].osm_value == "Q2"
    assert hits[0].country_code == "no"
    assert abs(hits[0].lat - 69.6806) < 1e-6


def test_nominatim_and_photon_send_country_codes(settings):
    settings.geocode.country_filter = True
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if "nominatim" in str(request.url):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={"features": []})

    from bloom_coords.cache import HttpCache

    geo = Geocoder(
        settings.geocode,
        httpx.Client(transport=httpx.MockTransport(handler)),
        HttpCache(None),
        sleep=lambda _s: None,
    )
    geo.search("Kaldfjord Church", country_code="no")
    assert any("countrycodes=no" in u for u in seen)
    assert any("countrycode=no" in u for u in seen)


def test_mapcheck_scores_matching_labels(settings):
    overpass = {
        "elements": [
            {"type": "way", "tags": {"highway": "residential", "name": "Church Lane"}},
            {"type": "node", "tags": {"place": "village", "name": "Kaldfjord"}},
            {"type": "way", "tags": {"natural": "coastline", "name": "Kaldfjorden"}},
        ]
    }
    tape = Tape({"overpass": overpass})
    from bloom_coords.cache import HttpCache

    checker = MapChecker(
        settings.mapcheck,
        httpx.Client(transport=tape),
        HttpCache(None),
        settings.terrain.overpass_url,
        settings.geocode.user_agent,
    )
    score, hits = checker.score(
        69.68,
        18.74,
        road_names=["Church Lane"],
        place_names=["Kaldfjord"],
        water_names=["Kaldfjorden"],
    )
    assert score == pytest.approx(1.0)
    assert len(hits) == 3
    assert _match("Kaldfjord", ["Kaldfjord", "Tromsø"]) == "Kaldfjord"


def test_merge_context_keeps_map_buckets_and_consensus():
    a = VisionRead(
        name_raw="Kaldfjord Church",
        candidates=[
            {"name_original": "Kaldfjord Church", "confidence": 0.9},
            {"name_original": "Kvaløy kirke", "name_en": "Kvaløy Church", "confidence": 0.7},
        ],
        country_guess="Norway",
        country_confidence=0.9,
        place_type="church",
        confidence=0.9,
        source="full",
    )
    b = VisionRead(
        name_raw="Kaldfjord Church",
        country_guess="Norway",
        confidence=0.8,
        source="title-zoom",
    )
    m = VisionRead(
        name_raw="Kaldfjord",
        road_names=["Church Lane"],
        place_names=["Kaldfjord"],
        water_names=["Kaldfjorden"],
        terrain=["fjord", "coastline"],
        confidence=0.7,
        source="map",
    )
    ocr = summarize_reads([a, b], m, 0.6)
    ctx = merge_context(ocr)
    assert "Kvaløy kirke" in ctx.query_names
    assert "Kaldfjord Church" in ctx.consensus_names
    assert ctx.road_names == ["Church Lane"]
    assert ctx.water_names == ["Kaldfjorden"]
    assert ctx.country_guess == "no"
    assert ctx.country_confidence == pytest.approx(0.9)


def test_locate_uses_wikidata_when_enabled(settings):
    settings.terrain.enabled = False
    settings.learning.landmarks = False
    settings.mapcheck.enabled = False
    settings.wiki.geosearch = False
    settings.wiki.wikidata = True
    settings.geocode.country_filter = False

    wiki_payload = {
        "wbsearchentities": {"search": [{"id": "Q2", "label": "Kvaløy kirke"}]},
        "wbgetentities": {
            "entities": {
                "Q2": {
                    "labels": {"en": {"value": "Kvaløy Church"}},
                    "claims": {
                        "P31": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {
                                        "value": {"id": "Q16970"},
                                        "type": "wikibase-entityid",
                                    },
                                }
                            }
                        ],
                        "P625": [
                            {
                                "mainsnak": {
                                    "snaktype": "value",
                                    "datavalue": {
                                        "value": {
                                            "latitude": 69.6806,
                                            "longitude": 18.7442,
                                        },
                                        "type": "globecoordinate",
                                    },
                                }
                            }
                        ],
                    },
                }
            }
        },
    }

    class Combo(httpx.BaseTransport):
        def __init__(self):
            from bloom_coords.http_record import ReplayTransport

            from .conftest import HTTP_FIXTURES

            self.replay = ReplayTransport.from_file(HTTP_FIXTURES / "kaldfjord-ocr.json")
            self.wiki = Tape(wiki_payload)

        def handle_request(self, request: httpx.Request) -> httpx.Response:
            if "wikidata.org" in str(request.url):
                return self.wiki.handle_request(request)
            return self.replay.handle_request(request)

    engine = make_engine(settings, Combo(), keep_new_providers=True)
    ocr = summarize_reads(
        [
            VisionRead(
                name_raw="Kaldfjord Church",
                locality_hints=["Kvaløya"],
                country_guess="Norway",
                place_type="church",
                confidence=0.9,
            ),
            VisionRead(
                name_raw="Kaldfjord Church",
                locality_hints=["Kvaløya"],
                country_guess="Norway",
                place_type="church",
                confidence=0.85,
            ),
        ],
        None,
        0.6,
    )
    located = engine.locate(ocr)
    assert any(c.provider == "wikidata" for c in located.candidates)
    assert located.result.best is not None
