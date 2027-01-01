"""Towns that somebody entered by hand for photos. They count more than the position.

The log keeps its own copy of every town in use, so it does not depend on towns.py.
"""

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime

from picstead.database import transaction
from picstead.text import search_text


def set_all(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    town: sqlite3.Row | None,
) -> None:
    """The same town for all. None lets the position decide again."""
    if town:
        names = [town["name"], town["original"], town["country"]]
        log.execute(
            """INSERT OR REPLACE INTO town (id, name, country, search, latitude, longitude)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (
                town["id"],
                town["name"],
                town["country"],
                search_text(names),
                town["latitude"],
                town["longitude"],
            ),
        )
    _store(log, id, user, [(photo, town["id"] if town else None) for photo in photos])


def changed_by(log: sqlite3.Connection, id: str) -> list[str]:
    """The photos of an earlier change"""
    rows = log.execute("SELECT photo FROM place_change WHERE id = ?", (id,))
    return [row["photo"] for row in rows]


def undo(
    log: sqlite3.Connection, *, id: str, user: str, photos: Sequence[sqlite3.Row], change: str
) -> None:
    """These photos get back what was entered before an earlier change, or nothing."""
    before = []
    for photo in photos:
        row = log.execute(
            """SELECT town FROM place_change WHERE photo = ? AND number <
                (SELECT number FROM place_change WHERE id = ? AND photo = ?)
            ORDER BY number DESC LIMIT 1""",
            (photo["id"], change, photo["id"]),
        ).fetchone()
        before.append((photo, row["town"] if row else None))
    _store(log, id, user, before)


def _store(
    log: sqlite3.Connection, id: str, user: str, towns: Sequence[tuple[sqlite3.Row, int | None]]
) -> None:
    """Log a change and apply it. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        if log.execute("SELECT 1 FROM place_change WHERE id = ?", (id,)).fetchone():
            return
        log.executemany(
            """INSERT INTO place_change (id, made_at, user, photo, area, path, sha256, town)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (id, now, user, photo["id"], photo["area"], photo["path"], photo["sha256"], town)
                for photo, town in towns
            ],
        )
        log.executemany(
            "DELETE FROM photo_place WHERE photo = ?", [(photo["id"],) for photo, _ in towns]
        )
        log.executemany(
            "INSERT INTO photo_place (photo, town) VALUES (?, ?)",
            [(photo["id"], town) for photo, town in towns if town is not None],
        )
