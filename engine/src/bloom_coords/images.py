"""Image loading, resizing and the postcard caption-box crop.

The caption detector is a port of src/lib/captionCrop.ts *after* the fix for
the Kaldfjord screenshot: photo sky is also blue/purple, but nearly every row
of it is textured, so runs with mostly "text" rows and almost no flat rows are
skipped, and the band is trimmed to the card instead of the page background.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps


@dataclass
class CaptionRow:
    y: int
    r: float
    g: float
    b: float
    contrast: float


@dataclass
class CaptionBand:
    y: int
    height: int


def load_image(path: Path | str) -> Image.Image:
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        return im.convert("RGB")


def resize_long_edge(img: Image.Image, max_long_edge: int) -> Image.Image:
    w, h = img.size
    long_edge = max(w, h)
    if long_edge <= max_long_edge:
        return img
    scale = max_long_edge / long_edge
    return img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)


def to_data_url(img: Image.Image, quality: int = 92) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def is_postcard_blue(r: float, g: float, b: float) -> bool:
    # Classic teal/blue caption
    if b > r + 18 and 110 < b < 220 and g < b + 8 and r < 180:
        return True
    # Night / event purple caption (Konvent Plasy / Kaldfjord card)
    return b > 90 and r > 35 and g + 25 < b and r < b + 10 and g < 90


def measure_row(img: Image.Image, y: int, x0: int, x1: int) -> CaptionRow:
    px = img.load()
    diff = 0.0
    steps = 0
    prev = -1.0
    rs = gs = bs = 0.0
    count = 0
    for x in range(x0, x1, 2):
        r, g, b = px[x, y][:3]
        lum = (r * 3 + g * 6 + b) / 10
        if prev >= 0:
            diff += abs(lum - prev)
            steps += 1
        prev = lum
        rs += r
        gs += g
        bs += b
        count += 1
    n = max(count, 1)
    return CaptionRow(y=y, r=rs / n, g=gs / n, b=bs / n, contrast=diff / max(steps, 1))


def caption_band_from_rows(rows: list[CaptionRow], image_height: int) -> CaptionBand | None:
    if len(rows) < 8 or image_height < 1:
        return None
    blue = [is_postcard_blue(r.r, r.g, r.b) for r in rows]

    runs: list[tuple[int, int]] = []
    i = 0
    while i < len(rows):
        if not blue[i]:
            i += 1
            continue
        last = i
        gap_px = 0
        j = i
        while j < len(rows):
            if blue[j]:
                last = j
                gap_px = 0
            else:
                gap_px += rows[j].y - rows[max(0, j - 1)].y
                if gap_px > 12:
                    break
            j += 1
        runs.append((i, last))
        i = last + 1

    best: tuple[float, int, int, int, list[int]] | None = None
    for start, end in runs:
        length = end - start + 1
        if length < 3:
            continue
        text = [k for k in range(start, end + 1) if rows[k].contrast > 4]
        flat = sum(1 for k in range(start, end + 1) if rows[k].contrast < 1)
        if len(text) < 2:
            continue
        text_ratio = len(text) / length
        flat_share = flat / length
        # Photo sky / water: almost every row is textured, almost none flat.
        if text_ratio > 0.5 and flat_share < 0.2:
            continue
        score = len(text) * 2 + flat_share * 20
        mid_y = (rows[start].y + rows[end].y) / 2
        if mid_y > image_height * 0.45:
            score += 8
        if best is None or (score, len(text)) > (best[0], best[1]):
            best = (score, len(text), start, end, text)
    if best is None:
        return None
    _, _, start, _end, text = best

    # Top: first flat row above the title (a flat row after it is a line gap).
    start_idx = start
    for k in range(start, text[0] + 1):
        if rows[k].contrast < 1:
            start_idx = k
            break
    # Bottom: last text row + ~1% of the height, not the page background below.
    pad_bot = max(8, round(image_height * 0.01))
    y0 = max(0, rows[start_idx].y)
    y1 = min(image_height, rows[text[-1]].y + pad_bot)
    if y1 - y0 < 40:
        return None
    return CaptionBand(y=y0, height=y1 - y0)


def find_caption_band(img: Image.Image) -> CaptionBand | None:
    w, h = img.size
    x0, x1 = int(w * 0.1), int(w * 0.9)
    rows = [measure_row(img, y, x0, x1) for y in range(int(h * 0.25), int(h * 0.98), 2)]
    return caption_band_from_rows(rows, h)


def crop_caption(img: Image.Image, min_width: int = 1000) -> Image.Image | None:
    band = find_caption_band(img)
    if band is None:
        return None
    w, h = img.size
    pad = max(6, round(h * 0.01))
    top = max(0, band.y - pad)
    bottom = min(h, band.y + band.height + pad)
    crop = img.crop((int(w * 0.04), top, int(w * 0.96), bottom))
    if crop.width < min_width:
        scale = min_width / crop.width
        crop = crop.resize((min_width, max(1, round(crop.height * scale))), Image.LANCZOS)
    return crop


def text_lines(img: Image.Image, y0: int, y1: int, min_height: int = 12) -> list[tuple[int, int]]:
    """Rows y0..y1 grouped into lines of white caption text (small gaps bridged)."""
    w, _ = img.size
    x0, x1 = int(w * 0.06), int(w * 0.94)
    gray = img.crop((x0, y0, x1, y1)).convert("L").point(lambda v: 255 if v > 200 else 0)
    width = x1 - x0
    min_pixels = max(3, round(width * 0.004))
    lines: list[tuple[int, int]] = []
    start: int | None = None
    last = y0
    gap_max = 4
    for i in range(y1 - y0):
        bright = gray.crop((0, i, width, i + 1)).histogram()[255]
        y = y0 + i
        if bright >= min_pixels:
            if start is None:
                start = y
            last = y
        elif start is not None and y - last > gap_max:
            if last - start + 1 >= min_height:
                lines.append((start, last))
            start = None
    if start is not None and last - start + 1 >= min_height:
        lines.append((start, last))
    return lines


def stroke_width(img: Image.Image, y0: int, y1: int) -> float:
    """Mean horizontal run length of white pixels in rows y0..y1 (bold text runs longer)."""
    w, _ = img.size
    gray = img.crop((int(w * 0.06), y0, int(w * 0.94), y1 + 1)).convert("L")
    px = gray.load()
    total = count = 0
    for y in range(gray.height):
        run = 0
        for x in range(gray.width):
            if px[x, y] > 200:
                run += 1
                continue
            if run >= 2:
                total += run
                count += 1
            run = 0
        if run >= 2:
            total += run
            count += 1
    return total / count if count else 0.0


def title_rows(img: Image.Image, lines: list[tuple[int, int]]) -> tuple[int, int] | None:
    """The bold title: the first text line plus wrapped lines in the same bold font.

    The distance line and the sentence below use a regular weight, roughly half the
    stroke width of the title, which tells them apart better than the line height.
    """
    if not lines:
        return None
    top, bottom = lines[0]
    bold = stroke_width(img, top, bottom)
    for a, b in lines[1:]:
        if a - bottom > (bottom - top) or stroke_width(img, a, b) < 0.75 * bold:
            break
        bottom = b
    return top, bottom


def crop_title(
    img: Image.Image, zoom: float = 2.0, max_long_edge: int = 2400
) -> Image.Image | None:
    """The caption card's title, enlarged `zoom` times."""
    band = find_caption_band(img)
    if band is None:
        return None
    w, h = img.size
    rows = title_rows(img, text_lines(img, band.y, min(h, band.y + band.height)))
    if rows is None:
        return None
    top, bottom = rows
    pad = max(4, round(min(bottom - top, 60) * 0.35))
    crop = img.crop((int(w * 0.04), max(0, top - pad), int(w * 0.96), min(h, bottom + pad)))
    crop = ImageOps.autocontrast(crop, cutoff=1)
    crop = crop.resize(
        (max(1, round(crop.width * zoom)), max(1, round(crop.height * zoom))), Image.LANCZOS
    )
    return resize_long_edge(crop, max_long_edge)


def crop_map_content(img: Image.Image) -> Image.Image:
    """Drop the status bar and the bottom tab bar of a Bloom map screenshot."""
    w, h = img.size
    top = int(h * 0.08)
    return img.crop((0, top, w, top + int(h * 0.78)))
