"""Exact duplicates, other versions of a photo, and the trash.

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

MAX_GROUPS = 50
MAX_TRASH = 500

_EVENT_FOLDER = re.compile(r"(^|/)\d{8}_[^/]+/")
_DATED_FOLDER = re.compile(r"(^|/)\d{4}(-\d\d)?/")
_FROM_CAMERA = {".heic", ".heif", ".dng"}  # others with the same size are converted
_COPY_NAME = re.compile(r"\(\d+\)|kopie|copy", re.IGNORECASE)

# A fast preselection, because looking through a view takes longer
_REPEATED = """SELECT id FROM photo WHERE sha256 IN
    (SELECT sha256 FROM file GROUP BY sha256 HAVING count(*) > 1)"""


def find(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, Any]:
    """Groups of identical files, newest first. The copy worth keeping comes first."""
    marks = ", ".join("?" * len(areas))
    repeated = f"""SELECT area, sha256, max(taken_at) AS latest FROM visible
        WHERE area IN ({marks}) AND id IN ({_REPEATED}) GROUP BY area, sha256 HAVING count(*) > 1"""  # noqa: S608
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
            AND visible.id IN ({_REPEATED})
        JOIN photo ON photo.id = visible.id
        ORDER BY shown.latest DESC, shown.sha256, shown.area""",  # noqa: S608
        areas,
    )
    groups = [
        [_describe(row) for row in sorted(copies, key=_preference)]
        for _, copies in groupby(rows, key=lambda row: (row["area"], row["sha256"]))
    ]
    return {"total": total, "groups": groups}


def versions(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, Any]:
    """Groups of the same picture in different files, newest first. The best one comes first."""
    marks = ", ".join("?" * len(areas))
    candidates = f"""SELECT version.original || ' ' || visible.area AS original, visible.*
        FROM version
        JOIN visible ON visible.id = version.photo
        WHERE visible.area IN ({marks}) AND visible.id IN (SELECT photo FROM version)
            AND visible.id NOT IN
                (SELECT photo FROM log.edit WHERE field = 'distinct' AND value = 1)"""  # noqa: S608
    repeated = f"""SELECT original, max(taken_at) AS latest FROM ({candidates})
        GROUP BY original HAVING count(DISTINCT sha256) > 1"""  # noqa: S608
    total = snapshot.execute(
        f"SELECT count(*) FROM ({repeated})",  # noqa: S608
        areas,
    ).fetchone()[0]
    rows = snapshot.execute(
        f"""SELECT candidate.id, candidate.taken_at, photo.path, shown.original,
            file.width, file.height, file.size, file.camera,
            candidate.id IN (SELECT photo FROM log.edit WHERE field = 'favorite' AND value = 1)
                AS favorite
        FROM (SELECT * FROM ({repeated}) ORDER BY latest DESC, original LIMIT {MAX_GROUPS})
            AS shown
        JOIN ({candidates}) AS candidate ON candidate.original = shown.original
        JOIN photo ON photo.id = candidate.id
        JOIN file ON file.area = photo.area AND file.path = photo.path
        ORDER BY shown.latest DESC, shown.original""",  # noqa: S608
        (*areas, *areas),
    )
    groups = [
        [
            {
                **_describe(row),
                "width": row["width"],
                "height": row["height"],
                "size": row["size"],
                "favorite": bool(row["favorite"]),
            }
            for row in sorted(members, key=_quality)
        ]
        for _, members in groupby(rows, key=lambda row: row["original"])
    ]
    return {"total": total, "groups": groups}


def trash(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, Any]:
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT dated.id, dated.taken_at, photo.path, count(*) OVER () AS total,
            (SELECT made_at FROM log.change WHERE change.photo = dated.id AND field = 'trash'
                ORDER BY number DESC LIMIT 1) AS trashed_at
        FROM dated JOIN photo ON photo.id = dated.id
        WHERE dated.area IN ({marks})
            AND dated.id IN (SELECT photo FROM log.edit WHERE field = 'trash' AND value = 1)
        ORDER BY dated.taken_at DESC, dated.id LIMIT {MAX_TRASH}""",  # noqa: S608
        areas,
    ).fetchall()
    return {
        "total": rows[0]["total"] if rows else 0,
        "photos": [{**_describe(row), "trashedAt": row["trashed_at"]} for row in rows],
    }


def has_visible_copy(snapshot: sqlite3.Connection, photo: sqlite3.Row) -> bool:
    """Whether another copy or version would remain."""
    row = snapshot.execute(
        """SELECT 1 FROM visible WHERE area = ? AND sha256 = ? AND id != ?
        UNION ALL
        SELECT 1 FROM version JOIN visible ON visible.id = version.photo
        WHERE visible.area = ?
            AND version.original = (SELECT original FROM version WHERE photo = ?)
            AND visible.id != ?
        LIMIT 1""",
        (
            *(photo["shown_in"], photo["sha256"], photo["id"]),
            *(photo["shown_in"], photo["id"], photo["id"]),
        ),
    ).fetchone()
    return row is not None


def _quality(row: sqlite3.Row) -> tuple[Any, ...]:
    """Most pixels first, then the file of the camera, then the one that lost less detail."""
    raw = PurePosixPath(row["path"]).suffix.lower() in _FROM_CAMERA
    return (
        -row["width"] * row["height"],
        not raw,
        not row["camera"],
        -row["size"],
        *_preference(row),
    )


def _preference(row: sqlite3.Row) -> tuple[bool, bool, bool, bool, int, str]:
    """Favorites first, then sorted folders, then names unlike a copy, then short paths."""
    path = str(row["path"])
    return (
        not row["favorite"],
        not _EVENT_FOLDER.search(path),
        not _DATED_FOLDER.search(path),
        _COPY_NAME.search(PurePosixPath(path).name) is not None,
        len(path),
        path,
    )


def _describe(row: sqlite3.Row) -> dict[str, str]:
    path = PurePosixPath(row["path"])
    folder = "" if path.parent == PurePosixPath() else str(path.parent)
    return {"id": row["id"], "takenAt": row["taken_at"], "folder": folder, "name": path.name}
