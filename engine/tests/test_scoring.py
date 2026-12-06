import pytest

from bloom_coords.evaluate import _ocr_from_fixture
from bloom_coords.models import Candidate, VisionRead
from bloom_coords.pipeline import summarize_reads
from bloom_coords.scoring import (
    Example,
    ScoreContext,
    cluster_candidates,
    haversine_km,
    score_clusters,
)

from .conftest import load_fixture, make_engine, replay

KVALOY = (69.6806, 18.7442)


def kaldfjord_ocr(settings, drop_map=False, drop_country=False):
    data = load_fixture("kaldfjord-ocr.json")
    if drop_map:
        data["ocr"]["map"] = None
    if drop_country:
        for r in data["ocr"]["reads"]:
            r["country_guess"] = None
    return _ocr_from_fixture(data, settings.scoring.disagreement_penalty)


def test_recorded_kaldfjord_church_alone_puts_guernsey_first(settings):
    """The trap: the raw query's first hit is a house on Church Lane, Guernsey."""
    engine = make_engine(settings, replay("kaldfjord-ocr.json"))
    hits = engine.geocoder.nominatim("Kaldfjord Church")
    assert hits, "recorded response missing"
    assert hits[0].country_code == "gg"
    assert "Church Lane" in hits[0].display_name


def test_kaldfjord_pipeline_picks_kvaloy_kirke(settings):
    settings.terrain.enabled = False
    transport = replay("kaldfjord-ocr.json")
    engine = make_engine(settings, transport)
    located = engine.locate(kaldfjord_ocr(settings), run_id="t1")
    assert transport.missing == []
    best = located.result.best
    assert best is not None
    assert haversine_km(best.lat, best.lon, *KVALOY) < 0.1
    assert "Guernsey" not in (best.country or "")
    assert best.name == "Kvaløy kirke"
    assert best.lat == round(best.lat, 5) and best.lon == round(best.lon, 5)
    assert best.maps_url == f"https://www.google.com/maps?q={best.lat:.5f},{best.lon:.5f}"
    assert 0.6 <= best.confidence <= 1.0
    assert located.result.uncertain is False
    assert located.result.uncertain_reason is None
    assert len(located.result.alternatives) == 2
    assert all(a.confidence <= best.confidence for a in located.result.alternatives)
    assert any("類型相符" in r for r in best.reasons)
    # Guernsey is still among the candidates, just not on top.
    assert any(c.country_code == "gg" for c in located.candidates)


def test_kaldfjord_without_map_or_country_still_finds_kvaloy(settings):
    settings.terrain.enabled = False
    transport = replay("kaldfjord-ocr.json")
    engine = make_engine(settings, transport)
    located = engine.locate(kaldfjord_ocr(settings, drop_map=True, drop_country=True))
    assert transport.missing == []
    best = located.result.best
    assert best is not None
    assert haversine_km(best.lat, best.lon, *KVALOY) < 0.1


def test_terrain_check_uses_overpass_only_when_enabled(settings):
    settings.terrain.enabled = False
    transport = replay("kaldfjord-ocr.json")
    make_engine(settings, transport).locate(kaldfjord_ocr(settings))
    assert not any("overpass" in k for k in transport.seen)


def overpass_router(fallback, status=200):
    """Overpass stub in the shape of a real reply ({"elements": [{"type": "way", ...}]})."""
    import re

    import httpx

    calls = []

    class T(httpx.BaseTransport):
        def handle_request(self, request):
            if "overpass" not in request.url.host:
                return fallback.handle_request(request)
            body = request.content.decode()
            calls.append(body)
            if status != 200:
                return httpx.Response(status, text="Bad Gateway")
            m = re.search(r"around%3A\d+%2C([-\d.]+)%2C([-\d.]+)", body)
            lat = float(m.group(1))
            # Coastline near Kvaløya (69.6806, 18.7442); nothing near the inland test points.
            elements = [{"type": "way", "id": 169632206}] if 69.5 < lat < 69.9 else []
            return httpx.Response(200, json={"version": 0.6, "elements": elements})

    return T(), calls


def test_terrain_coastline_reason_when_enabled(settings):
    transport, calls = overpass_router(replay("kaldfjord-ocr.json"))
    engine = make_engine(settings, transport)
    located = engine.locate(kaldfjord_ocr(settings))
    assert calls, "Overpass should be queried for the top clusters"
    assert len(calls) <= settings.terrain.top_clusters
    best = located.result.best
    assert haversine_km(best.lat, best.lon, *KVALOY) < 0.1
    assert located.clusters[0].features["terrain"] == 1.0
    assert any("海岸線" in r for r in best.reasons)


def test_terrain_server_errors_do_not_break_the_run(settings):
    transport, calls = overpass_router(replay("kaldfjord-ocr.json"), status=502)
    engine = make_engine(settings, transport)
    located = engine.locate(kaldfjord_ocr(settings))
    assert calls
    assert located.result.best.name == "Kvaløy kirke"
    assert any("overpass" in e for e in located.errors)


def cand(
    name,
    lat,
    lon,
    key="amenity",
    value="place_of_worship",
    cc="no",
    query="q",
    provider="nominatim",
    display=None,
    rank=0,
):
    return Candidate(
        provider=provider,
        query=query,
        rank=rank,
        name=name,
        display_name=display or name,
        lat=lat,
        lon=lon,
        osm_key=key,
        osm_value=value,
        country_code=cc,
    )


def ctx(**kw):
    base = dict(
        names=["Kaldfjord Church"],
        stems=["Kaldfjord"],
        localized=["Kaldfjord kirke"],
        type_key="church",
        country_code="no",
        locality_hints=["Kvaløya"],
    )
    base.update(kw)
    return ScoreContext(**base)


def test_single_query_church_lane_does_not_win(settings):
    """Even inside one result list, a street named Church Lane loses to the church."""
    lane = cand(
        "Church Lane",
        49.455,
        -2.536,
        key="highway",
        value="residential",
        cc="gg",
        display="Church Lane, St Peter Port, Guernsey",
        rank=0,
    )
    house = cand(
        "Kaldfjord",
        49.4813,
        -2.5196,
        key="building",
        value="house",
        cc="gg",
        display="Kaldfjord, Church Lane, Saint-Sampson, Guernsey",
        rank=1,
    )
    kirke = cand(
        "Kvaløy kirke",
        69.6806,
        18.7442,
        display="Kvaløy kirke, Fjordvegen, Kaldfjord, Tromsø, Troms, Norge",
        rank=2,
    )
    c = ctx()
    clusters = score_clusters(cluster_candidates([lane, house, kirke], c, settings), c, settings)
    assert clusters[0].rep.name == "Kvaløy kirke"


def test_candidates_within_two_km_form_one_cluster(settings):
    a = cand("Kvaløy kirke", 69.6806, 18.7442, query="Kaldfjord kirke")
    b = cand("Kvaløy kirke", 69.6810, 18.7450, provider="photon", query="Kaldfjord kirke")
    c_ = cand("Kaldfjord", 69.6850, 18.7300, key="place", value="village", query="Kaldfjord")
    far = cand("Kåfjord kirke", 69.9341, 23.0262, query="Kaldfjord kirke")
    c = ctx()
    clusters = score_clusters(cluster_candidates([a, b, c_, far], c, settings), c, settings)
    assert len(clusters) == 2
    top = clusters[0]
    assert top.rep.name == "Kvaløy kirke"
    assert len(top.members) == 3
    assert top.features["agreement"] == pytest.approx(0.5)


def test_examples_bonus_for_same_place(settings):
    a = cand("Somewhere kirke", 60.0, 10.0)
    b = cand("Somewhere kirke", 61.0, 11.0)
    c_plain = ctx(
        names=["Somewhere Church"],
        stems=["Somewhere"],
        localized=["Somewhere kirke"],
        locality_hints=[],
    )
    plain = score_clusters(cluster_candidates([a, b], c_plain, settings), c_plain, settings)
    assert plain[0].total == pytest.approx(plain[1].total)
    c_ex = ctx(
        names=["Somewhere Church"],
        stems=["Somewhere"],
        localized=["Somewhere kirke"],
        locality_hints=[],
        examples=[Example(name="Somewhere Church", lat=61.0, lon=11.0)],
    )
    ranked = score_clusters(cluster_candidates([a, b], c_ex, settings), c_ex, settings)
    assert ranked[0].rep.lat == 61.0
    assert ranked[0].bonus == pytest.approx(settings.weights.examples)
    assert "examples" in ranked[0].notes


def test_weights_come_from_config(settings, tmp_path):
    from bloom_coords.config import Weights, load_settings

    assert settings.weights == Weights(), "config.toml and the code defaults should agree"
    custom = tmp_path / "custom.toml"
    custom.write_text("[weights]\nname = 0.9\n", encoding="utf-8")
    loaded = load_settings(home=tmp_path, config_path=custom)
    assert loaded.weights.name == pytest.approx(0.9)
    assert loaded.weights.type == Weights().type

    a = cand("Kvaløy kirke", 69.6806, 18.7442)
    c = ctx()
    before = score_clusters(cluster_candidates([a], c, settings), c, settings)[0].score
    settings.weights.type = 0.0
    after = score_clusters(cluster_candidates([a], c, settings), c, settings)[0].score
    assert before != after


def test_disagreeing_reads_close_scores_are_uncertain(settings):
    settings.terrain.enabled = False

    class Fixed:
        def __init__(self, hits):
            self.hits = hits
            self.errors = []

        def search(self, q, country_code=None):
            return [h for h in self.hits]

    hits = [
        cand("Alpha kirke", 60.0, 10.0, display="Alpha kirke, Norge"),
        cand("Alpha kirke", 63.0, 10.0, display="Alpha kirke, Norge"),
    ]
    engine = make_engine(settings, replay("kaldfjord-ocr.json"))
    engine.geocoder = Fixed(hits)
    reads = [
        VisionRead(name_raw="Alpha Church", country_guess="Norway", confidence=0.6),
        VisionRead(name_raw="Alpa Chuch", country_guess="Norway", confidence=0.5),
    ]
    ocr = summarize_reads(reads, None, settings.scoring.disagreement_penalty)
    result = engine.locate(ocr).result
    assert result.uncertain is True
    assert "兩次讀圖名稱不一致" in (result.uncertain_reason or "")
    assert "分數接近" in (result.uncertain_reason or "")


def test_no_candidates_is_uncertain(settings):
    class Empty:
        errors: list = []

        def search(self, q, country_code=None):
            return []

    engine = make_engine(settings, replay("kaldfjord-ocr.json"))
    engine.geocoder = Empty()
    ocr = summarize_reads([VisionRead(name_raw="Nowhere", confidence=0.9)] * 2, None, 0.6)
    result = engine.locate(ocr).result
    assert result.best is None
    assert result.uncertain is True
    assert result.uncertain_reason == "沒有任何查詢結果"
