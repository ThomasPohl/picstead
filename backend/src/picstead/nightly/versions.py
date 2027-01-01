"""Finds photos that exist in several versions, for example a smaller copy from a messenger.

Two photos count as versions of one if hardly any part of the picture differs. Shots of a
series are not versions: the camera or somebody in the picture has moved a little. Cropped
or edited copies are not found.
"""

import io
import logging
import sqlite3
import time
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
from typing import Any

from PIL import Image, ImageChops, ImageStat

from picstead.database import transaction
from picstead.nightly.progress import progress
from picstead.previews import PreviewStore

log = logging.getLogger(__name__)

_BATCH = 200
# New photos should not wait for this. The rest follows in the next nights.
_MOST_SECONDS = 10 * 60
MAX_BITS = 4  # of the 64 bits from stacks.py
# With four differing bits, at least two of these six parts are equal.
PARTS = ((0, 11), (11, 11), (22, 11), (33, 11), (44, 10), (54, 10))
# Many photos with the same bits are mostly dark or empty ones.
_MOST_ALIKE = 2000
_MAX_SHAPE = 0.015  # relative difference of width / height
_EDGE = 80  # the tile is compared in this size
_BLOCKS = 10
# Tried with about 120 free sample photos. Average difference in the block that differs most,
# of 255: copies with 800 pixels and strong compression nearly always have less than 2.5,
# photos moved by 0.3 % nearly always more than 3.5.
_MAX_DIFFERENCE = 3.0
# Pictures with less contrast look the same without being the same.
_MIN_CONTRAST = 10.0


def find_all(
    connection: sqlite3.Connection, previews: PreviewStore, deadline: float | None
) -> None:
    end = time.monotonic() + _MOST_SECONDS
    if deadline is not None:
        end = min(end, deadline)
    # The best version leads, so every other one is compared with it.
    rows = connection.execute(
        """SELECT photo.id, area, file.sha256, look, width, height,
            CASE taken_source WHEN 'exif' THEN taken_at END AS taken_at
        FROM photo JOIN file USING (area, path)
        WHERE missing_since IS NULL AND media = 'image' AND look IS NOT NULL
            AND width > 0 AND height > 0
        ORDER BY width * height DESC, size DESC, photo.id"""
    ).fetchall()
    contents: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        contents[row["area"], row["sha256"]].append(row)
    photos = [copies[0] for copies in contents.values()]
    pairs = sorted(_candidates(photos))
    _compare(
        connection,
        previews,
        {_key(photos[first], photos[second]) for first, second in pairs},
        end,
    )
    same = {
        (row["first"], row["second"])
        for row in connection.execute("SELECT first, second FROM comparison WHERE same = 1")
    }
    leaders: dict[int, int] = {}
    for first, second in pairs:
        if first in leaders or second in leaders:
            continue
        if _key(photos[first], photos[second]) in same:
            leaders[second] = first
    found = [
        (copy["id"], photos[leader]["id"])
        for member, leader in [*leaders.items(), *((one, one) for one in set(leaders.values()))]
        for copy in contents[photos[member]["area"], photos[member]["sha256"]]
    ]
    with transaction(connection):
        connection.execute("DELETE FROM version")
        connection.executemany("INSERT INTO version (photo, original) VALUES (?, ?)", found)
    log.info("%s photos are smaller or converted versions of others", len(leaders))


def _candidates(photos: list[sqlite3.Row]) -> set[tuple[int, int]]:
    """Pairs that are worth comparing, as positions in the list."""
    looks = [int(photo["look"], 16) for photo in photos]
    found: set[tuple[int, int]] = set()
    for parts in combinations(PARTS, 2):
        mask = sum(((1 << size) - 1) << start for start, size in parts)
        alike: dict[tuple[str, int], list[int]] = defaultdict(list)
        for position, photo in enumerate(photos):
            alike[photo["area"], looks[position] & mask].append(position)
        for group in alike.values():
            if len(group) > _MOST_ALIKE:
                continue
            for first, second in combinations(group, 2):
                if (looks[first] ^ looks[second]).bit_count() <= MAX_BITS and may_match(
                    photos[first], photos[second]
                ):
                    found.add((first, second))
    return found


def may_match(first: Any, second: Any) -> bool:
    """Two rows or dictionaries with taken_at, width and height"""
    if first["taken_at"] and second["taken_at"] and first["taken_at"] != second["taken_at"]:
        return False
    one, other = (photo["width"] / photo["height"] for photo in (first, second))
    return bool(abs(one / other - 1) <= _MAX_SHAPE)


def _key(first: sqlite3.Row, second: sqlite3.Row) -> tuple[str, str]:
    one, other = sorted((first["sha256"], second["sha256"]))
    return one, other


def _compare(
    connection: sqlite3.Connection,
    previews: PreviewStore,
    pairs: set[tuple[str, str]],
    end: float,
) -> None:
    """Results are kept, so that a night only has to look at new photos."""
    known = {
        (row["first"], row["second"])
        for row in connection.execute("SELECT first, second FROM comparison")
    }
    with transaction(connection):
        connection.executemany(
            "DELETE FROM comparison WHERE first = ? AND second = ?", known - pairs
        )

    @lru_cache(maxsize=1000)
    def picture(sha256: str) -> Image.Image | None:
        tile = previews.tile(sha256)
        return shrink(tile) if tile else None

    waiting = sorted(pairs - known)
    progress.step("versions", len(waiting))
    for start in range(0, len(waiting), _BATCH):
        progress.done(start)
        if time.monotonic() >= end:
            log.info("%s pairs of similar photos are not compared yet", len(waiting) - start)
            return
        results = [
            (first, second, same_shrunk(one, other))
            for first, second in waiting[start : start + _BATCH]
            if (one := picture(first)) and (other := picture(second))
        ]
        with transaction(connection):
            connection.executemany("INSERT INTO comparison VALUES (?, ?, ?)", results)


def same_picture(first: bytes, second: bytes) -> bool:
    """Compares two tiles."""
    return same_shrunk(shrink(first), shrink(second))


def shrink(tile: bytes) -> Image.Image:
    with Image.open(io.BytesIO(tile)) as image:
        return image.convert("L").resize((_EDGE, _EDGE), Image.Resampling.BOX)


def same_shrunk(first: Image.Image, second: Image.Image) -> bool:
    if min(ImageStat.Stat(image).stddev[0] for image in (first, second)) < _MIN_CONTRAST:
        return False
    difference = ImageChops.difference(first, second).convert("F")
    blocks = difference.resize((_BLOCKS, _BLOCKS), Image.Resampling.BOX)
    return float(blocks.getextrema()[1]) <= _MAX_DIFFERENCE  # type: ignore[arg-type]
