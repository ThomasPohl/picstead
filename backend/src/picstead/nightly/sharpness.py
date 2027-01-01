"""Measures how sharp a photo is, so that the app can suggest blurry ones for sorting out.

Fine detail disappears first when a picture is blurred. So the measure compares detail of
about one pixel with detail of about five. A photo with a soft background is fine as long
as some parts are sharp.
"""

import io
import logging
import sqlite3
import time

from PIL import Image, ImageChops, ImageFilter

from picstead.database import transaction
from picstead.nightly.progress import progress
from picstead.previews import PreviewStore

log = logging.getLogger(__name__)

_BATCH = 50
# New photos should not wait for this. The rest follows in the next nights.
_MOST_SECONDS = 20 * 60
_EDGE = 1008  # half of a preview, which the decoder produces directly
_BLOCKS = 8
_TEXTURE = 2.5  # average difference that makes a block worth looking at, of 255
_SHAPES = 6.0
# Nothing in the picture tells whether it is sharp, for example in a blue sky.
_UNKNOWN = 1.0


def measure_all(
    connection: sqlite3.Connection, previews: PreviewStore, deadline: float | None
) -> None:
    end = time.monotonic() + _MOST_SECONDS
    if deadline is not None:
        end = min(end, deadline)
    wanted = """SELECT DISTINCT sha256 FROM file
        WHERE media = 'image' AND color IS NOT NULL AND sharpness IS NULL
            AND max(width, height) >= ?"""
    contents = [row["sha256"] for row in connection.execute(wanted, (_EDGE,))]
    progress.step("sharpness", len(contents))
    for start in range(0, len(contents), _BATCH):
        progress.done(start)
        if time.monotonic() >= end:
            log.info("Sharpness of %s photos is still unknown", len(contents) - start)
            return
        found = [
            (measure(preview), sha256)
            for sha256 in contents[start : start + _BATCH]
            if (preview := previews.preview(sha256))
        ]
        with transaction(connection):
            connection.executemany("UPDATE file SET sharpness = ? WHERE sha256 = ?", found)


def measure(preview: bytes) -> float:
    """From 0 (blurry) to 1. Photos in focus usually have more than 0.15."""
    with Image.open(io.BytesIO(preview)) as image:
        image.draft("L", (_EDGE, _EDGE))
        gray = image.convert("L")
    gray.thumbnail((_EDGE, _EDGE))
    fine, coarse = _detail(gray, 1), _detail(gray, 5)
    ratios = sorted(
        (small / large for small, large in zip(fine, coarse, strict=True) if large > _TEXTURE),
        reverse=True,
    )
    if len(ratios) >= 4:
        return round(ratios[2], 4)  # a few sharp spots could be dust or a date
    # Clear shapes without any texture: everything is far out of focus.
    shapes = sum(value > _SHAPES for value in _detail(gray, 25))
    return 0.0 if shapes >= _BLOCKS else _UNKNOWN


def _detail(gray: Image.Image, radius: int) -> list[float]:
    """Average difference to a blurred copy, for each block of the picture."""
    difference = ImageChops.difference(gray, gray.filter(ImageFilter.GaussianBlur(radius)))
    blocks = difference.convert("F").resize((_BLOCKS, _BLOCKS), Image.Resampling.BOX)
    return [float(blocks.getpixel((x, y))) for y in range(_BLOCKS) for x in range(_BLOCKS)]  # type: ignore[arg-type]
