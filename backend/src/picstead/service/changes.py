"""What people changed by hand, stored as a log that only grows.

The log is the truth. It names the content and path of every photo, so the entries can
be assigned again if the library with its photo numbers is ever lost. The table `edit`
holds the current values and can be rebuilt from the log at any time.
"""

import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from picstead.database import open_database, transaction

DATABASE = "changes.db"

# Rotation is clockwise in degrees, in addition to the one stored in the photo.
Field = Literal["favorite", "rotation"]
ALLOWED: dict[Field, tuple[int, ...]] = {"favorite": (0, 1), "rotation": (0, 90, 180, 270)}

MIGRATIONS = (
    """
    -- The number is the order of arrival. The last change wins, whatever the device's clock says.
    CREATE TABLE change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        field TEXT NOT NULL,
        value INTEGER NOT NULL
    );

    CREATE TABLE edit (
        photo TEXT NOT NULL,
        field TEXT NOT NULL,
        value INTEGER NOT NULL,
        PRIMARY KEY (photo, field)
    ) WITHOUT ROWID
    """,
)


def open_changes(folder: Path) -> sqlite3.Connection:
    return open_database(folder / DATABASE, MIGRATIONS)


def add(
    connection: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photo: sqlite3.Row,
    field: Field,
    value: int,
) -> None:
    """Log a change and apply it. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(connection):
        added = connection.execute(
            """INSERT INTO change (id, made_at, user, photo, area, path, sha256, field, value)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING""",
            (
                id,
                now,
                user,
                photo["id"],
                photo["area"],
                photo["path"],
                photo["sha256"],
                field,
                value,
            ),
        ).rowcount
        if added:
            connection.execute(
                "INSERT OR REPLACE INTO edit (photo, field, value) VALUES (?, ?, ?)",
                (photo["id"], field, value),
            )


def find_photo(
    snapshot: sqlite3.Connection, areas: Sequence[str], photo: str
) -> sqlite3.Row | None:
    """What the log needs to know about a photo. None if it is unknown or in a foreign area."""
    marks = ", ".join("?" * len(areas))
    row: sqlite3.Row | None = snapshot.execute(
        f"""SELECT photo.id, photo.area, photo.path, timeline.sha256
        FROM timeline JOIN photo ON photo.id = timeline.id
        WHERE timeline.id = ? AND timeline.area IN ({marks})""",  # noqa: S608
        (photo, *areas),
    ).fetchone()
    return row


def edits(
    connection: sqlite3.Connection, snapshot: sqlite3.Connection, areas: Sequence[str]
) -> dict[str, dict[str, int]]:
    """Changed values of all photos in these areas. Values of 0 are left out."""
    found: dict[str, dict[str, int]] = {}
    for row in connection.execute("SELECT * FROM edit WHERE value != 0"):
        found.setdefault(row["photo"], {})[row["field"]] = row["value"]
    marks = ", ".join("?" * len(areas))
    visible = snapshot.execute(
        f"""SELECT id FROM timeline
        WHERE area IN ({marks}) AND id IN (SELECT value FROM json_each(?))""",  # noqa: S608
        (*areas, json.dumps(list(found))),
    )
    return {row["id"]: found[row["id"]] for row in visible}


def favorites(connection: sqlite3.Connection) -> list[str]:
    """Numbers of all favorites in all areas. Callers must still check the area."""
    rows = connection.execute("SELECT photo FROM edit WHERE field = 'favorite' AND value = 1")
    return [row["photo"] for row in rows]
