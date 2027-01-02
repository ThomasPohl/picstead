"""Albums: folders with a name, found by the nightly run, and those made by hand.

An album made by hand belongs to the area of its photos. Everybody who sees the area may
change it. The photos themselves stay where they are.
"""

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from picstead.database import transaction
from picstead.library import UNDATED

Action = Literal["create", "rename", "add", "remove", "delete", "restore"]

# All albums and their photos, for queries on a snapshot
_ALBUMS = """(SELECT id, area, folder, name, date, 0 AS own FROM main.album
    UNION ALL
    SELECT id, area, NULL, name, NULL, 1 FROM log.own_album WHERE deleted = 0)"""
_MEMBERS = """(SELECT album, id AS photo FROM main.timeline WHERE album IS NOT NULL
    UNION ALL
    SELECT album, photo FROM log.own_album_photo)"""


class AlbumError(Exception):
    """The change does not fit to the album."""


def find(
    snapshot: sqlite3.Connection, areas: Sequence[str], album: str | None = None
) -> list[dict[str, Any]]:
    """Albums with visible photos, the latest first and those without a date last.

    The cover is a favorite if there is one, otherwise the first image. Albums made by
    hand are listed even if they are empty.
    """
    marks = ", ".join("?" * len(areas))
    only = "AND album.id = ?" if album else ""
    rows = snapshot.execute(
        f"""SELECT * FROM (
            SELECT album.*, visible.id AS cover,
                count(visible.id) OVER whole AS photos,
                coalesce(album.date, min(nullif(visible.taken_at, '{UNDATED}')) OVER whole)
                    AS started,
                row_number() OVER (
                    PARTITION BY album.id
                    ORDER BY visible.color IS NULL,
                        visible.id IN (SELECT photo FROM log.edit
                            WHERE field = 'favorite' AND value = 1) DESC,
                        visible.media, visible.taken_at, visible.id) AS place
            FROM {_ALBUMS} AS album
            LEFT JOIN {_MEMBERS} AS member ON member.album = album.id
            LEFT JOIN visible ON visible.id = member.photo AND visible.area = album.area
            WHERE album.area IN ({marks}) {only}
            WINDOW whole AS (PARTITION BY album.id))
        WHERE place = 1 AND (own = 1 OR photos > 0)
        ORDER BY started IS NULL, started DESC, name, id""",  # noqa: S608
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
            "own": bool(row["own"]),
        }
        for row in rows
    ]


def images(snapshot: sqlite3.Connection, areas: Sequence[str], album: str) -> list[sqlite3.Row]:
    """The photos of an album for guests, without videos. Those without a date come last."""
    return snapshot.execute(
        f"""SELECT visible.sha256, visible.color, visible.width, visible.height,
            visible.taken_at, coalesce(rotation.value, 0) AS rotation,
            nullif(coalesce(photo_caption.text, caption.text), '') AS text
        FROM {_ALBUMS} AS album
        JOIN {_MEMBERS} AS member ON member.album = album.id
        JOIN visible ON visible.id = member.photo AND visible.area = album.area
        LEFT JOIN log.edit AS rotation ON rotation.photo = visible.id
            AND rotation.field = 'rotation'
        LEFT JOIN log.photo_caption ON photo_caption.photo = visible.id
        LEFT JOIN main.caption ON caption.sha256 = visible.sha256
        WHERE album.id = ? AND album.area IN ({", ".join("?" * len(areas))})
            AND visible.media = 'image' AND visible.color IS NOT NULL
        ORDER BY visible.taken_at = '{UNDATED}', visible.taken_at, visible.id""",  # noqa: S608
        (album, *areas),
    ).fetchall()


def of_photo(
    snapshot: sqlite3.Connection, areas: Sequence[str], photo: str
) -> list[dict[str, str]]:
    rows = snapshot.execute(
        f"""SELECT album.id, album.name FROM {_MEMBERS} AS member
        JOIN {_ALBUMS} AS album ON album.id = member.album
        JOIN dated ON dated.id = member.photo AND dated.area = album.area
        WHERE member.photo = ? AND album.area IN ({", ".join("?" * len(areas))})
        ORDER BY album.own, album.name""",  # noqa: S608
        (photo, *areas),
    )
    return [dict(row) for row in rows]


def change(
    log: sqlite3.Connection,
    areas: Sequence[str],
    *,
    id: str,
    user: str,
    album: str,
    action: Action,
    name: str | None,
    photos: Sequence[sqlite3.Row],
) -> None:
    """Log a change and apply it. Sending the same change again has no effect."""
    with transaction(log):
        if log.execute("SELECT 1 FROM album_change WHERE id = ?", (id,)).fetchone():
            return
        known = log.execute("SELECT * FROM own_album WHERE id = ?", (album,)).fetchone()
        if action == "create":
            if known or not photos:
                raise AlbumError
            area = photos[0]["shown_in"]
        elif known is None or known["area"] not in areas:
            raise LookupError
        else:
            area = known["area"]
        if any(photo["shown_in"] != area for photo in photos):
            raise AlbumError
        now = datetime.now(UTC).isoformat(timespec="seconds")
        first = (id, now, user, album, area, action, name)
        log.executemany(
            """INSERT INTO album_change
                (id, made_at, user, album, area, action, name, photo, path, sha256)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [(*first, photo["id"], photo["path"], photo["sha256"]) for photo in photos]
            or [(*first, None, None, None)],
        )
        if action == "create":
            log.execute(
                "INSERT INTO own_album (id, area, name) VALUES (?, ?, ?)", (album, area, name)
            )
        elif action == "rename":
            log.execute("UPDATE own_album SET name = ? WHERE id = ?", (name, album))
        elif action in ("delete", "restore"):
            log.execute(
                "UPDATE own_album SET deleted = ? WHERE id = ?", (action == "delete", album)
            )
        members = [(album, photo["id"]) for photo in photos]
        if action in ("create", "add"):
            log.executemany("INSERT OR IGNORE INTO own_album_photo VALUES (?, ?)", members)
        elif action == "remove":
            log.executemany("DELETE FROM own_album_photo WHERE album = ? AND photo = ?", members)
