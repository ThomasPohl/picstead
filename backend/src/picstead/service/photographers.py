"""Who took a photo.

The first of these that is known counts:

1. a name entered for this photo
2. the owner of the camera at that time, entered for the camera
3. the name in the file, as some cameras write it

Owners belong to a camera within one area, so nobody learns about cameras in areas that
are closed to them. As with tags, upper and lower case of names do not matter.
"""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Any

from picstead.database import transaction
from picstead.library import UNDATED
from picstead.service.tags import key_of

MAX_LENGTH = 50
MAX_OWNERS = 20

# For queries on the views of changes.attach. Without a date, only an owner for all time counts.
_BY_HAND = "(SELECT name FROM log.photo_by WHERE photo_by.photo = timeline.id)"
_OWNER = f"""(SELECT name FROM log.camera_owner AS owner
    WHERE owner.area = timeline.area AND owner.camera = timeline.camera
        AND (since IS NULL
            OR timeline.taken_at <> '{UNDATED}' AND substr(timeline.taken_at, 1, 10) >= since)
        AND (until IS NULL
            OR timeline.taken_at <> '{UNDATED}' AND substr(timeline.taken_at, 1, 10) <= until)
    ORDER BY position LIMIT 1)"""  # noqa: S608
NAME = f"coalesce({_BY_HAND}, {_OWNER}, timeline.artist)"


@dataclass(frozen=True)
class Owner:
    name: str
    # Days, both included. None: from the beginning, or until today
    since: str | None = None
    until: str | None = None

    def __post_init__(self) -> None:
        for day in (self.since, self.until):
            if day is not None and date.fromisoformat(day).isoformat() != day:
                raise ValueError("Not a day")
        if self.since and self.until and self.since > self.until:
            raise ValueError("The end is before the start")


def names(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[str]:
    """Everybody who may have taken a photo in these areas"""
    found = {key_of(name): name for name in _spellings(snapshot, areas)}
    return [found[key] for key in sorted(found)]


def spellings(snapshot: sqlite3.Connection, areas: Sequence[str], name: str) -> list[str]:
    """All ways in which this name was entered"""
    key = key_of(name)
    return [other for other in _spellings(snapshot, areas) if key_of(other) == key]


def _spellings(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[str]:
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT name FROM log.photo_by JOIN visible ON visible.id = photo
            WHERE visible.area IN ({marks})
        UNION SELECT name FROM log.camera_owner WHERE area IN ({marks})
        UNION SELECT artist FROM visible WHERE artist IS NOT NULL AND area IN ({marks})""",  # noqa: S608
        [*areas, *areas, *areas],
    )
    return [row[0] for row in rows]


def cameras(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[dict[str, Any]]:
    """All cameras and their owners, those with the most photos first"""
    marks = ", ".join("?" * len(areas))
    owners: defaultdict[str, dict[Owner, None]] = defaultdict(dict)
    for row in snapshot.execute(
        f"SELECT * FROM log.camera_owner WHERE area IN ({marks}) ORDER BY position",  # noqa: S608
        areas,
    ):
        owners[row["camera"]][Owner(row["name"], row["since"], row["until"])] = None
    rows = snapshot.execute(
        f"""SELECT camera, count(*) AS photos,
            min(CASE WHEN taken_at <> '{UNDATED}' THEN substr(taken_at, 1, 4) END) AS first,
            max(CASE WHEN taken_at <> '{UNDATED}' THEN substr(taken_at, 1, 4) END) AS last
        FROM visible WHERE camera IS NOT NULL AND area IN ({marks})
        GROUP BY camera ORDER BY photos DESC, camera LIMIT 200""",  # noqa: S608
        areas,
    )
    return [
        {**dict(row), "owners": [asdict(owner) for owner in owners[row["camera"]]]} for row in rows
    ]


def of_photo(snapshot: sqlite3.Connection, photo: str) -> dict[str, str] | None:
    """The name and where it comes from"""
    row = snapshot.execute(
        f"""SELECT {_BY_HAND} AS hand, {_OWNER} AS camera, artist AS exif
        FROM dated AS timeline WHERE id = ?""",  # noqa: S608
        (photo,),
    ).fetchone()
    for source in ("hand", "camera", "exif"):
        if row and row[source]:
            return {"name": row[source], "source": source}
    return None


def set_photos(
    log: sqlite3.Connection, *, id: str, user: str, photos: Sequence[sqlite3.Row], name: str | None
) -> None:
    """The same name for all. None lets the camera decide again."""
    _store(log, id, user, [(photo, name) for photo in photos])


def changed_by(log: sqlite3.Connection, id: str) -> list[str]:
    """The photos of an earlier change"""
    rows = log.execute("SELECT photo FROM by_change WHERE id = ?", (id,))
    return [row["photo"] for row in rows]


def undo_photos(
    log: sqlite3.Connection, *, id: str, user: str, photos: Sequence[sqlite3.Row], change: str
) -> None:
    """These photos get back what was entered before an earlier change, or nothing."""
    before = []
    for photo in photos:
        row = log.execute(
            """SELECT name FROM by_change WHERE photo = ? AND number <
                (SELECT number FROM by_change WHERE id = ? AND photo = ?)
            ORDER BY number DESC LIMIT 1""",
            (photo["id"], change, photo["id"]),
        ).fetchone()
        before.append((photo, row["name"] if row else None))
    _store(log, id, user, before)


def _store(
    log: sqlite3.Connection, id: str, user: str, names: Sequence[tuple[sqlite3.Row, str | None]]
) -> None:
    """Log a change and apply it. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        if log.execute("SELECT 1 FROM by_change WHERE id = ?", (id,)).fetchone():
            return
        log.executemany(
            """INSERT INTO by_change (id, made_at, user, photo, area, path, sha256, name)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (id, now, user, photo["id"], photo["area"], photo["path"], photo["sha256"], name)
                for photo, name in names
            ],
        )
        log.executemany("DELETE FROM photo_by WHERE photo = ?", [(row["id"],) for row, _ in names])
        log.executemany(
            "INSERT INTO photo_by (photo, name) VALUES (?, ?)",
            [(photo["id"], name) for photo, name in names if name is not None],
        )


def set_owners(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    *,
    id: str,
    user: str,
    areas: Sequence[str],
    camera: str,
    owners: Sequence[Owner],
) -> None:
    """Replace the owners of a camera in those of the areas that have photos of it."""
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"SELECT DISTINCT area FROM dated WHERE camera = ? AND area IN ({marks})",  # noqa: S608
        [camera, *areas],
    ).fetchall()
    text = json.dumps([asdict(owner) for owner in owners], ensure_ascii=False)
    _store_owners(log, id, user, [(row["area"], camera, text) for row in rows])


def undo_owners(
    log: sqlite3.Connection, *, id: str, user: str, areas: Sequence[str], change: str
) -> None:
    before = []
    for row in log.execute("SELECT * FROM owner_change WHERE id = ?", (change,)).fetchall():
        if row["area"] not in areas:
            continue
        earlier = log.execute(
            """SELECT owners FROM owner_change WHERE area = ? AND camera = ? AND number < ?
            ORDER BY number DESC LIMIT 1""",
            (row["area"], row["camera"], row["number"]),
        ).fetchone()
        before.append((row["area"], row["camera"], earlier["owners"] if earlier else "[]"))
    _store_owners(log, id, user, before)


def _store_owners(
    log: sqlite3.Connection, id: str, user: str, changes: Sequence[tuple[str, str, str]]
) -> None:
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        if log.execute("SELECT 1 FROM owner_change WHERE id = ?", (id,)).fetchone():
            return
        for area, camera, owners in changes:
            log.execute(
                """INSERT INTO owner_change (id, made_at, user, area, camera, owners)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (id, now, user, area, camera, owners),
            )
            log.execute("DELETE FROM camera_owner WHERE area = ? AND camera = ?", (area, camera))
            log.executemany(
                """INSERT INTO camera_owner (area, camera, position, name, since, until)
                VALUES (?, ?, ?, ?, ?, ?)""",
                [
                    (area, camera, position, owner["name"], owner["since"], owner["until"])
                    for position, owner in enumerate(json.loads(owners))
                ],
            )
