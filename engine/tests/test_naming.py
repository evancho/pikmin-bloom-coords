from datetime import datetime
from pathlib import Path

import pytest

from bloom_coords.models import OcrSummary, Place, RunResult, VisionRead
from bloom_coords.naming import (
    build_filename,
    image_label,
    image_prefix,
    sanitize_name,
    split_saved_name,
)
from bloom_coords.screenshots import save_screenshots

from .conftest import FIXTURES

NOW = datetime(2026, 12, 6, 21, 30, 5)


def make_result(
    best_name: str | None = "Kvaløy kirke",
    uncertain: bool = False,
    name_raw: str = "Kaldfjord Church",
) -> RunResult:
    reads = [VisionRead(name_raw=name_raw)] if name_raw else []
    best = (
        Place(
            name=best_name,
            country="Norge",
            lat=69.68059,
            lon=18.74418,
            maps_url="https://www.google.com/maps?q=69.68059,18.74418",
            confidence=0.4 if uncertain else 0.9,
            reasons=[],
        )
        if best_name is not None
        else None
    )
    return RunResult(
        run_id="20261206-213005-abcdef",
        created_at="2026-12-06T13:30:05+00:00",
        input={},
        ocr=OcrSummary(
            reads=reads,
            names_agree=False,
            name_variants=[name_raw] if name_raw else [],
            read_confidence=0.9,
        ),
        queries=[],
        best=best,
        alternatives=[],
        uncertain=uncertain or best is None,
        uncertain_reason=None,
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Kvaløy kirke", "Kvaløy kirke"),
        ("Årstad Kirke – Bergen", "Årstad Kirke – Bergen"),
        ("Église Saint-Étienne Müller", "Église Saint-Étienne Müller"),
        ("滝神社", "滝神社"),
        ("びっくりドンキー 東広島西条店", "びっくりドンキー 東広島西条店"),
        ('a\\b/c:d*e?f"g<h>i|j', "abcdefghij"),
        ("  ..Kvaløy kirke..  ", "Kvaløy kirke"),
        ("Tab\tand\nnewline", "Tab and newline"),
        ("CON", "CON_"),
        ("nul", "nul_"),
        ("COM1", "COM1_"),
        ("lpt9.church", "lpt9_.church"),
        ("Console", "Console"),
        ("???", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_sanitize_name(raw, expected):
    assert sanitize_name(raw) == expected


def test_sanitize_name_caps_length_at_80_and_strips_trailing_dots():
    long = "Ø" * 79 + ". extra words"
    s = sanitize_name(long)
    assert len(s) <= 80
    assert s == "Ø" * 79
    assert len(sanitize_name("教" * 200)) == 80


def test_build_filename_and_serial():
    assert build_filename("", "Kvaløy kirke", "postcard", ".png") == "Kvaløy kirke_明信片.png"
    assert build_filename("", "Kvaløy kirke", "map", ".jpg") == "Kvaløy kirke_地圖.jpg"
    assert build_filename("", "Kvaløy kirke", "postcard", ".png", 2) == "Kvaløy kirke_明信片_2.png"
    assert (
        build_filename("未確定_", "Kvaløy kirke", "postcard", ".png")
        == "未確定_Kvaløy kirke_明信片.png"
    )


def test_label_uses_best_name_then_name_raw_then_timestamp():
    assert image_label(make_result(), NOW) == ("Kvaløy kirke", True)
    no_place = make_result(best_name=None, name_raw="Kaldfjord Church")
    assert image_label(no_place, NOW) == ("Kaldfjord Church", True)
    unreadable_best = make_result(best_name="???", name_raw="Kaldfjord Church")
    assert image_label(unreadable_best, NOW) == ("Kaldfjord Church", True)
    nothing = make_result(best_name=None, name_raw="")
    assert image_label(nothing, NOW) == ("未辨識_20261206-213005", False)


def test_prefix_only_for_uncertain_recognized_results():
    assert image_prefix(make_result(uncertain=False), True) == ""
    assert image_prefix(make_result(uncertain=True), True) == "未確定_"
    assert image_prefix(make_result(best_name=None, name_raw=""), False) == ""


def test_split_saved_name():
    assert split_saved_name("未確定_Kvaløy kirke_明信片_2") == (True, "Kvaløy kirke")
    assert split_saved_name("Kvaløy kirke_地圖") == (False, "Kvaløy kirke")
    assert split_saved_name("a_b_明信片") == (False, "a_b")
    assert split_saved_name("something else") == (False, "something else")


def _save(data_dir: Path, result: RunResult, map_image: Path | None = None):
    return save_screenshots(
        data_dir / "images",
        result,
        {"postcard": FIXTURES / "postcard-kaldfjord.jpg", "map": map_image},
        sleep=lambda _s: None,
        now=NOW,
    )


def test_save_copies_bytes_keeps_extension_and_leaves_source_alone(data_dir):
    src = FIXTURES / "postcard-kaldfjord.jpg"
    before = (src.read_bytes(), src.stat().st_mtime_ns)
    saved, warnings = _save(data_dir, make_result(), FIXTURES / "map-kaldfjord.jpg")
    assert warnings == []
    postcard = Path(saved["postcard"])
    assert postcard.name == "Kvaløy kirke_明信片.jpg"
    assert Path(saved["map"]).name == "Kvaløy kirke_地圖.jpg"
    assert postcard.read_bytes() == before[0]
    assert (src.read_bytes(), src.stat().st_mtime_ns) == before
    assert not [p for p in postcard.parent.iterdir() if p.name.endswith(".tmp")]


def test_save_never_overwrites_and_numbers_duplicates(data_dir):
    names = [Path(_save(data_dir, make_result())[0]["postcard"]).name for _ in range(3)]
    assert names == [
        "Kvaløy kirke_明信片.jpg",
        "Kvaløy kirke_明信片_2.jpg",
        "Kvaløy kirke_明信片_3.jpg",
    ]


def test_save_uncertain_and_unrecognized_names(data_dir):
    saved, _ = _save(data_dir, make_result(uncertain=True))
    assert Path(saved["postcard"]).name == "未確定_Kvaløy kirke_明信片.jpg"
    saved, _ = _save(data_dir, make_result(best_name=None, name_raw="Kaldfjord Church"))
    assert Path(saved["postcard"]).name == "未確定_Kaldfjord Church_明信片.jpg"
    saved, _ = _save(data_dir, make_result(best_name=None, name_raw=""))
    assert Path(saved["postcard"]).name == "未辨識_20261206-213005_明信片.jpg"


def test_save_sanitizes_windows_unsafe_landmark(data_dir):
    saved, _ = _save(data_dir, make_result(best_name='Tromsø: "Domkirke"?'))
    assert Path(saved["postcard"]).name == "Tromsø Domkirke_明信片.jpg"


def test_save_failure_is_a_warning_not_an_exception(data_dir, monkeypatch):
    from bloom_coords import screenshots

    def locked(*_a, **_k):
        raise PermissionError(32, "The process cannot access the file")

    monkeypatch.setattr(screenshots, "copy_unique", locked)
    saved, warnings = _save(data_dir, make_result())
    assert saved == {}
    assert warnings and "明信片截圖存檔失敗" in warnings[0]
