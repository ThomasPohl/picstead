"""Suggests the best photos of a year, for a book that the app makes on the device.

The year is divided into chapters: each longer trip and, for the rest, each month. Every
chapter gets some of the photos, the larger ones more. Favorites come first.
"""

import json
import math
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Sequence
from typing import Any

from picstead.service import highlights, timeline
from picstead.service.trips import Trip

FEWEST, MOST = 10, 200
# For each chosen photo, this many others to choose from
_ALTERNATIVES = 4
# A trip is worth more pages than an ordinary month.
_TRIP = 2


def suggest(
    source: highlights.Source, year: str, photos: int, below: Collection[str]
) -> list[dict[str, Any]]:
    """`below` are photos that lie in a stack below another one."""
    trips = {photo: trip for trip in source.trips for photo in trip.photos}
    chapters: defaultdict[Trip | str, list[sqlite3.Row]] = defaultdict(list)
    for row in highlights.good(source, f"year:{year}"):
        if row["favorite"] or row["id"] not in below:
            chapters[trips.get(row["id"]) or row["taken_at"][:7]].append(row)
    weights = {
        chapter: math.sqrt(len(rows) + 10 * sum(row["favorite"] for row in rows))
        * (_TRIP if isinstance(chapter, Trip) else 1)
        for chapter, rows in chapters.items()
    }
    found = []
    for chapter, rows in chapters.items():
        share = max(1, round(photos * weights[chapter] / sum(weights.values())))
        chosen = _best(rows, share)
        offered = {*chosen, *_best(rows, share * (1 + _ALTERNATIVES))}
        offered |= {row["id"] for row in rows if row["favorite"]}
        found.append(
            {
                **_describe(chapter),
                "photos": _load(source, [row["id"] for row in rows if row["id"] in offered]),
                "chosen": chosen,
            }
        )
    return found


def _best(rows: Sequence[sqlite3.Row], count: int) -> list[str]:
    """One photo from each part of the time, so that they do not all show the same moment"""
    count = min(count, len(rows))
    parts = (
        rows[part * len(rows) // count : (part + 1) * len(rows) // count] for part in range(count)
    )
    return [
        max(part, key=lambda row: (row["favorite"], row["sharpness"] or 0, row["id"]))["id"]
        for part in parts
    ]


def _describe(chapter: Trip | str) -> dict[str, Any]:
    if isinstance(chapter, Trip):
        return highlights.describe_trip(chapter)
    # A photo of which only the year is known belongs to no month.
    return {"month": chapter if len(chapter) == 7 and not chapter.endswith("-00") else None}


def _load(source: highlights.Source, photos: Sequence[str]) -> list[list[Any]]:
    rows = source.snapshot.execute(
        f"""SELECT visible.*, place.name AS place_name
        FROM visible LEFT JOIN place ON place.id = visible.place
        WHERE visible.id IN (SELECT value FROM json_each(?))
            AND area IN ({", ".join("?" * len(source.areas))})
        ORDER BY taken_at, visible.id""",  # noqa: S608
        (json.dumps(photos), *source.areas),
    ).fetchall()
    return timeline.compact(rows)
