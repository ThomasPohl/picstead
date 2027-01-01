"""Towns that somebody entered by hand for photos. They count more than the position.

The log keeps its own copy of every town in use, so it does not depend on towns.py.
"""

import hashlib
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from picstead.database import transaction
from picstead.text import fold, search_text, spellings

# Above all numbers of GeoNames, and still exact in the browser
_FIRST_OWN = 1 << 40


def create(
    log: sqlite3.Connection,
    name: str,
    country: str,
    latitude: float,
    longitude: float,
    radius: int | None = None,
) -> int:
    """A place that the list of towns does not know. The same place keeps its number.

    With a radius in meters it also counts for photos taken around it, see nearby.py.
    """
    spot = f"{latitude:.4f},{longitude:.4f}"
    digest = hashlib.sha256(f"{fold(name)}\0{spot}".encode()).digest()
    number = _FIRST_OWN + int.from_bytes(digest[:5])
    with transaction(log):
        log.execute(
            """INSERT OR REPLACE INTO town
                (id, name, country, search, latitude, longitude, radius)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (number, name, country, search_text([name, country]), latitude, longitude, radius),
        )
    return number


def own(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[sqlite3.Row]:
    """Places made by hand. Others only see those of photos that they see."""
    return snapshot.execute(
        f"""SELECT id, name, country FROM log.town WHERE id >= {_FIRST_OWN} AND id IN
            (SELECT place FROM visible WHERE area IN ({", ".join("?" * len(areas))})
                AND id IN (SELECT photo FROM log.photo_place))
        ORDER BY name, id""",  # noqa: S608
        areas,
    ).fetchall()


def find_own(
    snapshot: sqlite3.Connection, areas: Sequence[str], query: str
) -> list[dict[str, Any]]:
    """Like towns.find"""
    text = fold(query)
    return [
        {**dict(row), "near": None}
        for row in own(snapshot, areas)
        if text and any(word.startswith(text) for word in spellings([row["name"]]))
    ]


def set_all(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    town: sqlite3.Row | int | None,
) -> None:
    """The same town for all. None lets the position decide again. A number is one of `own`."""
    if isinstance(town, int):
        _store(log, id, user, [(photo, town) for photo in photos])
        return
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
