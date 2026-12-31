"""Photos taken on the same day in earlier years."""

import sqlite3
from collections.abc import Sequence
from datetime import date
from typing import Any


def find(snapshot: sqlite3.Connection, areas: Sequence[str], today: date) -> list[dict[str, Any]]:
    """One photo for each year, the latest year first. Favorites are preferred, then images."""
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT CAST(substr(taken_at, 1, 4) AS INTEGER) AS year, id, row_number() OVER (
            PARTITION BY substr(taken_at, 1, 4)
            ORDER BY id IN (SELECT photo FROM log.edit WHERE field = 'favorite' AND value = 1)
                DESC, media, taken_at, id) AS place
        FROM visible
        WHERE area IN ({marks}) AND color IS NOT NULL
            AND substr(taken_at, 6, 5) = ? AND taken_at < ?
            -- Copying files often sets their date, which says nothing about the photo.
            AND taken_source != 'file'""",  # noqa: S608
        (*areas, today.isoformat()[5:], f"{today.year}"),
    )
    found = [{"year": row["year"], "photo": row["id"]} for row in rows if row["place"] == 1]
    return sorted(found, key=lambda entry: -entry["year"])
