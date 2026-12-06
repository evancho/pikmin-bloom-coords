"""Caption title crop + 2x zoom for the extra vision pass."""

from pathlib import Path

from bloom_coords.images import crop_title, find_caption_band, load_image, text_lines, title_rows

from .conftest import FIXTURES

EXPECTED = {
    "postcard-bielice.jpg": (2200, 300),  # wrapped two-line Polish title
    "postcard-nishihama.jpg": (2000, 100),  # ニシハマ only
    "postcard-kaldfjord.jpg": (2000, 150),
    "postcard-table-for-giants.jpg": (2000, 120),
}


def test_title_crop_on_sample_postcards():
    for name, (min_w, min_h) in EXPECTED.items():
        img = load_image(FIXTURES / name)
        band = find_caption_band(img)
        assert band is not None, name
        lines = text_lines(img, band.y, band.y + band.height)
        assert lines, name
        rows = title_rows(img, lines)
        assert rows is not None, name
        crop = crop_title(img, zoom=2.0)
        assert crop is not None, name
        assert crop.width >= min_w and crop.height >= min_h, (name, crop.size)


def test_all_fixture_postcards_have_a_title_crop():
    for path in sorted(Path(FIXTURES).glob("postcard-*.jpg")):
        assert crop_title(load_image(path)) is not None, path.name
