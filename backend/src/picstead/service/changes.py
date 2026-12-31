"""What people changed by hand, stored as a log that only grows.

The log is the truth. It names the content and path of every photo, so the entries can
be assigned again if the library with its photo numbers is ever lost. The table `edit`
holds the current values and can be rebuilt from the log at any time.
"""

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from picstead.database import open_database, transaction

DATABASE = "changes.db"

# "cover" and "split" are explained in stacks.py.
# Rotation is clockwise in degrees, in addition to the one stored in the photo.
Field = Literal["favorite", "rotation", "trash", "cover", "split", "keep", "distinct"]
ALLOWED: dict[Field, tuple[int, ...]] = {
    "favorite": (0, 1),
    "rotation": (0, 90, 180, 270),
    "trash": (0, 1),
    "cover": (1,),
    "split": (0, 1),
    # Not suggested for sorting out anymore, see review.py
    "keep": (0, 1),
    # Not suggested as another version of a photo anymore, see duplicates.py
    "distinct": (0, 1),
}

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
    CREATE INDEX change_field ON change (field, number);

    CREATE TABLE edit (
        photo TEXT NOT NULL,
        field TEXT NOT NULL,
        value INTEGER NOT NULL,
        PRIMARY KEY (photo, field)
    ) WITHOUT ROWID;
    CREATE INDEX edit_value ON edit (field, value)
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


def attach(snapshot: sqlite3.Connection, folder: Path) -> None:
    """Make the current edits available to queries on a snapshot, read-only.

    Queries about photos use the view `visible`, which leaves out the trash.
    """
    snapshot.execute("ATTACH ? AS log", (f"{(folder / DATABASE).as_uri()}?mode=ro",))
    snapshot.execute(
        """CREATE TEMP VIEW visible AS SELECT * FROM main.timeline WHERE id NOT IN
        (SELECT photo FROM log.edit WHERE field = 'trash' AND value = 1)"""
    )


def view_version(snapshot: sqlite3.Connection) -> int:
    """Grows whenever a change by hand changes which photos a page shows."""
    row = snapshot.execute(
        "SELECT max(number) FROM log.change WHERE field IN ('trash', 'cover', 'split', 'distinct')"
    ).fetchone()
    return int(row[0] or 0)


def edits(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, dict[str, int]]:
    """Favorites and rotations of all photos in these areas. Values of 0 are left out."""
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT edit.* FROM log.edit JOIN visible ON visible.id = edit.photo
        WHERE edit.field IN ('favorite', 'rotation') AND edit.value != 0
            AND visible.area IN ({marks})""",  # noqa: S608
        areas,
    )
    found: dict[str, dict[str, int]] = {}
    for row in rows:
        found.setdefault(row["photo"], {})[row["field"]] = row["value"]
    return found
