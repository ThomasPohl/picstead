"""Adds what an export said about photos, see takeout.py, to what the photos say themselves.

It belongs to the content of a file, so it also counts for photos that were there before the
import, and after files have moved.
"""

import sqlite3
from collections.abc import Sequence

from picstead.database import transaction

SOURCE = "export"


def apply(connection: sqlite3.Connection, order: Sequence[str]) -> None:
    """`order` says which source of a date counts most."""
    with transaction(connection):
        connection.execute(
            """INSERT OR REPLACE INTO claim (area, path, field, source, value)
            SELECT area, path, 'taken_at', ?, told.taken_at FROM file JOIN told USING (area, sha256)
            WHERE told.taken_at IS NOT NULL""",
            (SOURCE,),
        )
        later = order[order.index(SOURCE) + 1 :]
        marks = ", ".join("?" * len(later))
        connection.execute(
            f"""UPDATE file SET taken_source = ?, taken_at =
                (SELECT value FROM claim WHERE claim.area = file.area AND claim.path = file.path
                    AND field = 'taken_at' AND source = ?)
            WHERE (taken_source IS NULL OR taken_source IN ({marks}))
                AND EXISTS (SELECT 1 FROM told WHERE told.area = file.area
                    AND told.sha256 = file.sha256 AND told.taken_at IS NOT NULL)""",  # noqa: S608
            (SOURCE, SOURCE, *later),
        )
        rows = connection.execute(
            """SELECT area, path, told.latitude, told.longitude
            FROM file JOIN told USING (area, sha256)
            WHERE file.latitude IS NULL AND told.latitude IS NOT NULL"""
        ).fetchall()
        for area, path, latitude, longitude in rows:
            connection.execute(
                "UPDATE file SET latitude = ?, longitude = ?, place = NULL"
                " WHERE area = ? AND path = ?",
                (latitude, longitude, area, path),
            )
            connection.execute(
                """INSERT OR REPLACE INTO claim (area, path, field, source, value)
                VALUES (?, ?, 'position', ?, ?)""",
                (area, path, SOURCE, f"{latitude:.6f},{longitude:.6f}"),
            )
