"""The list of albums. Their photos come from the search."""

import sqlite3
from collections.abc import Sequence
from typing import Any

from picstead.library import UNDATED


def find(
    snapshot: sqlite3.Connection, areas: Sequence[str], album: str | None = None
) -> list[dict[str, Any]]:
    """Albums with visible photos, the latest first and those without a date last.

    The cover is a favorite if there is one, otherwise the first image.
    """
    marks = ", ".join("?" * len(areas))
    only = "AND album.id = ?" if album else ""
    rows = snapshot.execute(
        f"""SELECT * FROM (
            SELECT album.*, visible.id AS cover,
                count(*) OVER whole AS photos,
                coalesce(album.date, min(nullif(visible.taken_at, '{UNDATED}')) OVER whole)
                    AS started,
                row_number() OVER (
                    PARTITION BY album.id
                    ORDER BY visible.color IS NULL,
                        visible.id IN (SELECT photo FROM log.edit
                            WHERE field = 'favorite' AND value = 1) DESC,
                        visible.media, visible.taken_at, visible.id) AS place
            FROM visible JOIN album ON album.id = visible.album
            WHERE visible.area IN ({marks}) {only}
            WINDOW whole AS (PARTITION BY album.id))
        WHERE place = 1 ORDER BY started IS NULL, started DESC, name, id""",  # noqa: S608
        (*areas, *([album] if album else [])),
    )
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "area": row["area"],
            "folder": row["folder"],
            "date": row["started"] and row["started"][:10],
            "photos": row["photos"],
            "cover": row["cover"],
        }
        for row in rows
    ]
