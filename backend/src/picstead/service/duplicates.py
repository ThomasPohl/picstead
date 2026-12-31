"""Exact duplicates and the trash.

The trash is only a mark in the change log. The service hides marked photos, the files
stay where they are. Copies are only compared within an area: whoever tidies up a shared
area must not depend on photos that others cannot see.
"""

import re
import sqlite3
from collections.abc import Sequence
from itertools import groupby
from pathlib import PurePosixPath
from typing import Any

from picstead.text import folder_text

MAX_GROUPS = 50
MAX_TRASH = 100

_COPY_NAME = re.compile(r"\(\d+\)|kopie|copy", re.IGNORECASE)


def find(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, Any]:
    """Groups of identical files, newest first. The copy worth keeping comes first."""
    marks = ", ".join("?" * len(areas))
    repeated = f"""SELECT area, sha256, max(taken_at) AS latest FROM visible
        WHERE area IN ({marks}) GROUP BY area, sha256 HAVING count(*) > 1"""  # noqa: S608
    total = snapshot.execute(
        f"SELECT count(*) FROM ({repeated})",  # noqa: S608
        areas,
    ).fetchone()[0]
    rows = snapshot.execute(
        f"""SELECT visible.id, visible.area, visible.sha256, visible.taken_at, photo.path,
            visible.id IN (SELECT photo FROM log.edit WHERE field = 'favorite' AND value = 1)
                AS favorite
        FROM (SELECT * FROM ({repeated}) ORDER BY latest DESC, sha256 LIMIT {MAX_GROUPS}) AS shown
        JOIN visible ON visible.area = shown.area AND visible.sha256 = shown.sha256
        JOIN photo ON photo.id = visible.id
        ORDER BY shown.latest DESC, shown.sha256, shown.area""",  # noqa: S608
        areas,
    )
    groups = [
        [_describe(row) for row in sorted(copies, key=_preference)]
        for _, copies in groupby(rows, key=lambda row: (row["area"], row["sha256"]))
    ]
    return {"total": total, "groups": groups}


def trash(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, Any]:
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT timeline.id, timeline.taken_at, photo.path, count(*) OVER () AS total
        FROM timeline JOIN photo ON photo.id = timeline.id
        WHERE timeline.area IN ({marks})
            AND timeline.id IN (SELECT photo FROM log.edit WHERE field = 'trash' AND value = 1)
        ORDER BY timeline.taken_at DESC, timeline.id LIMIT {MAX_TRASH}""",  # noqa: S608
        areas,
    ).fetchall()
    return {
        "total": rows[0]["total"] if rows else 0,
        "photos": [_describe(row) for row in rows],
    }


def has_visible_copy(snapshot: sqlite3.Connection, photo: sqlite3.Row) -> bool:
    """Whether another copy would remain. The last one must never end up in the trash."""
    row = snapshot.execute(
        "SELECT 1 FROM visible WHERE area = ? AND sha256 = ? AND id != ?",
        (photo["area"], photo["sha256"], photo["id"]),
    ).fetchone()
    return row is not None


def _preference(row: sqlite3.Row) -> tuple[bool, bool, bool, int, str]:
    """Favorites first, then event folders, then names that do not look like a copy, then short paths."""
    path = str(row["path"])
    name = PurePosixPath(path).name
    looks_copied = _COPY_NAME.search(name) is not None
    return not row["favorite"], not folder_text(path), looks_copied, len(path), path


def _describe(row: sqlite3.Row) -> dict[str, str]:
    path = PurePosixPath(row["path"])
    folder = "" if path.parent == PurePosixPath() else str(path.parent)
    return {"id": row["id"], "takenAt": row["taken_at"], "folder": folder, "name": path.name}
