"""Replay recorded geocoder answers for hand-transcribed reads of every sample postcard."""

import json

import pytest

from bloom_coords.evaluate import _ocr_from_fixture
from bloom_coords.http_record import ReplayTransport
from bloom_coords.scoring import haversine_km

from .conftest import FIXTURES, make_engine

CASES = sorted((FIXTURES / "ocr-cases").glob("*-ocr.json"))


@pytest.mark.parametrize("path", CASES, ids=lambda p: p.stem)
def test_sample_postcard_lands_within_one_km(settings, path):
    # Keep the recorded Nominatim/Photon/Overpass fixtures working: new providers
    # and countrycodes would miss the tape.
    settings.terrain.enabled = False
    settings.geocode.country_filter = False
    settings.wiki.wikidata = False
    settings.wiki.geosearch = False
    settings.mapcheck.enabled = False
    settings.learning.landmarks = False
    data = json.loads(path.read_text(encoding="utf-8"))
    transport = ReplayTransport.from_file(path.parent / "http" / path.name)
    engine = make_engine(settings, transport)
    located = engine.locate(_ocr_from_fixture(data, settings.scoring.disagreement_penalty))
    assert transport.missing == []
    best = located.result.best
    assert best is not None
    assert haversine_km(best.lat, best.lon, data["lat"], data["lon"]) <= 1.0, best


def test_regression_cases_exist():
    assert len(CASES) == 5
