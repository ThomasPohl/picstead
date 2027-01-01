"""Answers of the timeline: months, the photos of a year, and packs of tiles.

A pack holds up to 100 tiles of one month, so the app needs one request instead
of a hundred. Its version is a hash of its content. The app may therefore keep a
pack forever, and a new night only invalidates the months that changed.
"""

import hashlib
import sqlite3
import struct
from collections import Counter
from collections.abc import Sequence
from itertools import groupby
from typing import Any

from picstead.library import NEWEST_FIRST
from picstead.previews import PreviewStore
from picstead.service.stacks import Stacks

PACK_SIZE = 100


def compact(photos: Sequence[sqlite3.Row], stacks: Stacks | None = None) -> list[list[Any]]:
    """The form in which the app receives photos. Must match `Photo` in api.ts."""
    return [
        [
            row["id"],
            row["taken_at"],
            row["color"],
            int(row["media"] == "video"),
            row["width"],
            row["height"],
            row["place_name"],
            row["duration"],
            stacks.size(row["id"]) if stacks else 0,
            int(row["live"] is not None),
            row["estimated"],
        ]
        for row in photos
    ]


def months(
    snapshot: sqlite3.Connection, stacks: Stacks, areas: Sequence[str]
) -> tuple[list[tuple[str, int]], Counter[tuple[str, str]]]:
    """Entries of the timeline by month, and all photos by area and kind"""
    rows = snapshot.execute(
        f"""SELECT area, media, substr(taken_at, 1, 7) AS month, count(*) AS photos FROM visible
        WHERE area IN ({_marks(areas)}) GROUP BY area, media, month""",  # noqa: S608
        areas,
    )
    counts: Counter[str] = Counter()
    kinds: Counter[tuple[str, str]] = Counter()
    for row in rows:
        counts[row["month"]] += row["photos"]
        kinds[row["area"], row["media"]] += row["photos"]
    for (area, month), hidden in stacks.months.items():
        if area in areas:
            counts[month] -= hidden
    return [
        (month, counts[month]) for month in sorted(counts, reverse=True) if counts[month]
    ], kinds


def year(
    snapshot: sqlite3.Connection, stacks: Stacks, areas: Sequence[str], value: str
) -> dict[str, Any]:
    """Photos as compact rows, newest first.

    [id, time, color, is video, width, height, place, duration in seconds, size of stack,
    is Live Photo, is place a guess]
    """
    photos = _photos(snapshot, stacks, areas, value)
    return {
        "photos": compact(photos, stacks),
        "packs": {
            month: [_version(pack) for pack in _batches(list(rows))]
            for month, rows in groupby(photos, key=lambda row: str(row["taken_at"])[:7])
        },
    }


def pack(
    snapshot: sqlite3.Connection,
    previews: PreviewStore,
    stacks: Stacks,
    areas: Sequence[str],
    month: str,
    number: int,
    version: str,
) -> bytes | None:
    """Tiles in the order of the year, each after its length. None if outdated.

    Without the check, a new snapshot could put a tile next to the wrong photo.
    """
    batches = _batches(_photos(snapshot, stacks, areas, month))
    if number >= len(batches) or _version(batches[number]) != version:
        return None
    return _pack(previews, batches[number])


def tiles(
    snapshot: sqlite3.Connection, previews: PreviewStore, areas: Sequence[str], ids: Sequence[str]
) -> bytes:
    """A pack with any photos, for search results. Unknown and foreign ones stay empty."""
    rows = snapshot.execute(
        f"""SELECT id, sha256, color FROM dated
        WHERE id IN ({_marks(ids)}) AND area IN ({_marks(areas)})""",  # noqa: S608
        (*ids, *areas),
    )
    found = {row["id"]: row for row in rows}
    return _pack(previews, [found.get(photo) for photo in ids])


def _pack(previews: PreviewStore, photos: Sequence[sqlite3.Row | None]) -> bytes:
    tiles = (previews.tile(row["sha256"]) if row and row["color"] else b"" for row in photos)
    return b"".join(struct.pack(">I", len(tile)) + tile for tile in tiles)


def content_of(snapshot: sqlite3.Connection, areas: Sequence[str], photo: str) -> str | None:
    """Fingerprint of a photo with previews. None if it is unknown or in a foreign area."""
    row = snapshot.execute(
        f"""SELECT sha256 FROM dated
        WHERE id = ? AND color IS NOT NULL AND area IN ({_marks(areas)})""",  # noqa: S608
        (photo, *areas),
    ).fetchone()
    return str(row["sha256"]) if row else None


def _photos(
    snapshot: sqlite3.Connection, stacks: Stacks, areas: Sequence[str], period: str
) -> list[sqlite3.Row]:
    """Without those that lie below the cover of a stack."""
    # "~" sorts after every character of a date, so this finds all times in the period.
    between = (period, f"{period}~")
    rows = snapshot.execute(
        # The inner query is only a fast preselection, because the view itself has no index.
        f"""SELECT timeline.*, place.name AS place_name
        FROM visible AS timeline LEFT JOIN place ON place.id = timeline.place
        WHERE area IN ({_marks(areas)}) AND taken_at BETWEEN ? AND ?
            AND timeline.id IN (SELECT id FROM main.timeline
                WHERE area IN ({_marks(areas)}) AND taken_at BETWEEN ? AND ?
                UNION ALL SELECT photo FROM log.taken WHERE value BETWEEN ? AND ?
                UNION ALL SELECT photo FROM log.photo_area)
        ORDER BY {NEWEST_FIRST}""",  # noqa: S608
        (*areas, *between, *areas, *between, *between),
    )
    return [row for row in rows if row["id"] not in stacks.hidden]


def _batches(photos: list[sqlite3.Row]) -> list[list[sqlite3.Row]]:
    return [photos[start : start + PACK_SIZE] for start in range(0, len(photos), PACK_SIZE)]


def _version(photos: list[sqlite3.Row]) -> str:
    digest = hashlib.sha256()
    for row in photos:
        digest.update(f"{row['id']} {row['sha256']} {row['color']}\n".encode())
    return digest.hexdigest()[:20]


def _marks(values: Sequence[str]) -> str:
    return ", ".join("?" * len(values))
