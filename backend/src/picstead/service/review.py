"""Photos that are worth a second look: screenshots and blurry ones.

These are only suggestions. Nothing happens to a photo until somebody decides. Favorites
and photos that somebody chose to keep are not suggested again.
"""

import sqlite3
from collections.abc import Sequence
from typing import Any, Literal

from picstead.library import UNDATED
from picstead.service import timeline

Kind = Literal["screenshots", "blurry"]
MAX_PHOTOS = 500

# Tried with about 100 free sample photos: in focus nearly all have more than 0.15, clearly
# out of focus nearly all less than 0.06. Shaken photos often lie in between.
_BLURRY = 0.06

# Phones name them so, or they are PNG files in the shape of a phone without a camera.
SCREENSHOTS = """(lower(photo.path) GLOB '*screenshot*'
        OR lower(photo.path) GLOB '*screen shot*' OR lower(photo.path) GLOB '*bildschirmfoto*'
        OR (lower(photo.path) GLOB '*.png' AND file.camera IS NULL
            AND min(file.width, file.height) >= 640
            AND max(file.width, file.height) * 1.0 / min(file.width, file.height)
                BETWEEN 1.7 AND 2.4))"""
_SQL: dict[Kind, str] = {
    "screenshots": SCREENSHOTS,
    "blurry": f"file.sharpness < {_BLURRY}",
}


def counts(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[Kind, int]:
    return {kind: _select(snapshot, areas, kind, "count(*)")[0][0] for kind in _SQL}


def find(snapshot: sqlite3.Connection, areas: Sequence[str], kind: Kind) -> dict[str, Any]:
    """The newest suggestions, in the same form as search results."""
    rows = _select(
        snapshot,
        areas,
        kind,
        "visible.*, NULL AS place_name",
        f"ORDER BY visible.taken_at DESC, photo.path LIMIT {MAX_PHOTOS}",
    )
    return {"total": counts(snapshot, areas)[kind], "photos": timeline.compact(rows)}


def gaps(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[dict[str, Any]]:
    """How complete the photos of each area are. The numbers are the same as in the search."""
    rows = snapshot.execute(
        f"""SELECT area AS id, count(*) AS total, sum(taken_at = ?) AS undated,
            sum(coalesce(place, 0) = 0) AS placeless, sum(estimated) AS guessed,
            sum(conflict) AS conflicts, count(*) - count(DISTINCT sha256) AS copies,
            sum(color IS NULL) AS unreadable
        FROM visible WHERE area IN ({", ".join("?" * len(areas))}) GROUP BY area""",  # noqa: S608
        (UNDATED, *areas),
    )
    found = {row["id"]: dict(row) for row in rows}
    return [found[area] for area in areas if area in found]


def _select(
    snapshot: sqlite3.Connection, areas: Sequence[str], kind: Kind, columns: str, end: str = ""
) -> list[sqlite3.Row]:
    marks = ", ".join("?" * len(areas))
    return snapshot.execute(
        f"""SELECT {columns} FROM visible JOIN photo ON photo.id = visible.id
        JOIN file ON file.area = photo.area AND file.path = photo.path
        WHERE visible.id IN
                -- Much faster than asking the view for every photo
                (SELECT photo.id FROM file CROSS JOIN photo USING (area, path) WHERE {_SQL[kind]})
            AND visible.area IN ({marks}) AND visible.color IS NOT NULL
            AND visible.media = 'image'
            AND visible.id NOT IN
                (SELECT photo FROM log.edit WHERE field IN ('favorite', 'keep') AND value = 1)
        {end}""",  # noqa: S608
        areas,
    ).fetchall()
