"""Towns that somebody entered by hand for photos. They count more than the position.

The log keeps its own copy of every town in use, so it does not depend on towns.py.
"""

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from picstead.database import transaction
from picstead.text import fold, search_text, spellings

# Above all numbers of GeoNames, and still exact in the browser
FIRST_OWN = 1 << 40


def create(
    log: sqlite3.Connection,
    name: str,
    country: str,
    latitude: float,
    longitude: float,
    radius: int | None = None,
    near: str = "",
) -> int:
    """A place that the list of towns does not know. The same place keeps its number.

    With a radius in meters it also counts for photos taken around it, see nearby.py. `near`
    is the town around it. A search for that one still finds the photos.
    """
    spot = f"{latitude:.4f},{longitude:.4f}"
    digest = hashlib.sha256(f"{fold(name)}\0{spot}".encode()).digest()
    number = FIRST_OWN + int.from_bytes(digest[:5])
    with transaction(log):
        log.execute(
            """INSERT OR REPLACE INTO town
                (id, name, country, search, latitude, longitude, radius, near)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                number,
                name,
                country,
                search_text([name, near, country]),
                latitude,
                longitude,
                radius,
                near,
            ),
        )
    return number


def own(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[sqlite3.Row]:
    """Places made by hand. Others only see those of areas that they see."""
    return snapshot.execute(
        f"""SELECT id, name, country, near, latitude, longitude, radius FROM log.town
        WHERE id IN (SELECT town FROM log.own_place
            WHERE area IN ({", ".join("?" * len(areas))}))
        ORDER BY name, id""",  # noqa: S608
        areas,
    ).fetchall()


def overview(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[dict[str, Any]]:
    """Own places with the areas in which they count and their number of photos"""
    marks = ", ".join("?" * len(areas))
    photos = dict(
        snapshot.execute(
            f"""SELECT place, count(*) FROM visible WHERE area IN ({marks})
                AND place >= {FIRST_OWN} GROUP BY place""",  # noqa: S608
            areas,
        ).fetchall()
    )
    wanted: dict[int, list[str]] = {}
    for town, area in snapshot.execute(
        f"SELECT town, area FROM log.own_place WHERE area IN ({marks}) ORDER BY area",  # noqa: S608
        areas,
    ):
        wanted.setdefault(town, []).append(area)
    return [
        {**dict(row), "areas": wanted[row["id"]], "photos": photos.get(row["id"], 0)}
        for row in own(snapshot, areas)
    ]


def change_own(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    place: sqlite3.Row,
    name: str,
    radius: int | None,
    areas: Sequence[str],
    visible: Sequence[str],
) -> None:
    """Another name, radius or other areas. Areas that the person cannot see stay as they are."""
    with transaction(log):
        if not _log_own(log, id, user, place["id"], name, radius, areas):
            return
        log.execute(
            "UPDATE town SET name = ?, search = ?, radius = ? WHERE id = ?",
            (name, search_text([name, place["near"], place["country"]]), radius, place["id"]),
        )
        _leave(log, place["id"], [area for area in visible if area not in areas])
        _count_in(log, place["id"], areas)


def remove_own(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    town: int,
    photos: Sequence[sqlite3.Row],
    visible: Sequence[str],
) -> None:
    """The position decides again for all photos in these areas."""
    _store(log, id, user, [(photo, None) for photo in photos])
    with transaction(log):
        if _log_own(log, id, user, town, None, None, visible):
            _leave(log, town, visible)


def _log_own(
    log: sqlite3.Connection,
    id: str,
    user: str,
    town: int,
    name: str | None,
    radius: int | None,
    areas: Sequence[str],
) -> bool:
    """Returns False if this very change is known already."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    added = log.execute(
        """INSERT INTO own_place_change (id, made_at, user, town, name, radius, areas)
        VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING""",
        (id, now, user, town, name, radius, json.dumps(sorted(areas))),
    )
    return added.rowcount > 0


def _count_in(log: sqlite3.Connection, town: int, areas: Iterable[str]) -> None:
    log.executemany(
        "INSERT OR IGNORE INTO own_place (town, area) VALUES (?, ?)",
        [(town, area) for area in areas],
    )


def _leave(log: sqlite3.Connection, town: int, areas: Iterable[str]) -> None:
    log.executemany(
        "DELETE FROM own_place WHERE town = ? AND area = ?", [(town, area) for area in areas]
    )


def find_own(
    snapshot: sqlite3.Connection, areas: Sequence[str], query: str
) -> list[dict[str, Any]]:
    """Like towns.find"""
    text = fold(query)
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "country": row["country"],
            "near": row["near"] or None,
        }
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
        before = set()
        for photo, town in towns:
            row = log.execute(
                "DELETE FROM photo_place WHERE photo = ? RETURNING town", (photo["id"],)
            ).fetchone()
            if row and town is None and row["town"] >= FIRST_OWN:
                before.add(row["town"])
        log.executemany(
            "INSERT INTO photo_place (photo, town) VALUES (?, ?)",
            [(photo["id"], town) for photo, town in towns if town is not None],
        )
        for photo, town in towns:
            if town is not None and town >= FIRST_OWN:
                _count_in(log, town, [photo["shown_in"]])
        # Whoever takes a new place back does not want it for the photos around either.
        log.executemany(
            """DELETE FROM own_place WHERE town = ?1
                AND NOT EXISTS (SELECT 1 FROM photo_place WHERE town = ?1)""",
            [(town,) for town in before],
        )
