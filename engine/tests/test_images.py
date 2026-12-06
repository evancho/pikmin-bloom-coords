from PIL import Image

from bloom_coords.images import (
    CaptionRow,
    caption_band_from_rows,
    crop_caption,
    crop_map_content,
    find_caption_band,
    load_image,
    resize_long_edge,
)

from .conftest import FIXTURES


def test_purple_caption_beats_textured_sky_rows():
    rows: list[CaptionRow] = []
    # Photo sky: blue-ish and textured on almost every row -> must be skipped.
    rows += [CaptionRow(y, 76, 109, 157, 8) for y in range(708, 1024, 2)]
    rows += [CaptionRow(y, 200, 200, 205, 3) for y in range(1024, 1450, 2)]
    for y in range(1450, 1670, 2):
        text = 1470 <= y < 1510 or 1540 <= y < 1580 or 1610 <= y < 1640
        rows.append(CaptionRow(y, 53, 37, 113, 12 if text else 0.2))
    # Purple page background below the card must not be included.
    rows += [CaptionRow(y, 40, 30, 90, 0.1) for y in range(1670, 1940, 2)]
    band = caption_band_from_rows(rows, 2000)
    assert band is not None
    assert 1440 <= band.y < 1480
    assert 1620 < band.y + band.height < 1700


def test_multiline_caption_with_many_text_rows_is_kept():
    rows: list[CaptionRow] = []
    rows += [CaptionRow(y, 50, 91, 120, 3) for y in range(850, 910, 2)]
    rows += [CaptionRow(y, 15, 60, 95, 4.4) for y in range(910, 1108, 2)]
    for y in range(1108, 1594, 2):
        cycle = ((y - 1108) // 2) % 10
        rows.append(CaptionRow(y, 53, 40, 113, 12 if cycle < 6 else 0.2))
    band = caption_band_from_rows(rows, 1626)
    assert band is not None
    assert 1100 <= band.y < 1200
    assert band.y + band.height > 1500


def test_real_kaldfjord_postcard_crops_the_purple_card_not_the_sky():
    img = load_image(FIXTURES / "postcard-kaldfjord.jpg")
    band = find_caption_band(img)
    assert band is not None
    # Sky in this screenshot is y≈708–1023; the purple caption card is y≈1450–1670.
    assert 1440 <= band.y <= 1480
    assert 1620 <= band.y + band.height <= 1700
    crop = crop_caption(img)
    assert crop is not None and crop.width >= 1000


def test_every_sample_postcard_has_a_caption_band_in_the_lower_half():
    for path in sorted(FIXTURES.glob("postcard-*.jpg")):
        img = load_image(path)
        band = find_caption_band(img)
        assert band is not None, path.name
        assert band.y > img.height * 0.45, path.name


def test_resize_long_edge_and_map_crop():
    img = Image.new("RGB", (1206, 2622), "white")
    small = resize_long_edge(img, 1600)
    assert max(small.size) == 1600
    assert small.size[0] == round(1206 * 1600 / 2622)
    assert resize_long_edge(small, 1600) is small
    cropped = crop_map_content(img)
    assert cropped.size == (1206, int(2622 * 0.78))
