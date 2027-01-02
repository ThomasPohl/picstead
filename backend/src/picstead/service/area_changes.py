"""Photos that somebody moved to another area, for example to a private one.

This counts at once in everything the service answers, but the file stays where it is. So the
area of a photo is the one from the view `dated`, while the table `photo` names the one where
the file lies. Whoever can open the folder on the storage still sees the file there.

Exact copies and other versions of a photo go along, because they show the same picture.
"""

import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime

from picstead.database import transaction


def with_copies(snapshot: sqlite3.Connection, photos: Sequence[sqlite3.Row]) -> list[str]:
    """Numbers of these photos and of all copies and versions in the same area, also those in
    the trash"""
    rows = snapshot.execute(
        """WITH wanted AS
            (SELECT id, area, sha256 FROM dated WHERE id IN (SELECT value FROM json_each(?)))
        SELECT id FROM wanted
        UNION SELECT dated.id FROM dated JOIN wanted USING (area, sha256)
        UNION SELECT dated.id FROM wanted JOIN version AS own ON own.photo = wanted.id
            JOIN version AS other ON other.original = own.original
            JOIN dated ON dated.id = other.photo AND dated.area = wanted.area""",
        (json.dumps([photo["id"] for photo in photos]),),
    )
    return [row["id"] for row in rows]


def move(
    log: sqlite3.Connection, *, id: str, user: str, photos: Sequence[sqlite3.Row], area: str
) -> int:
    """Returns the number of photos that were somewhere else."""
    return _store(log, id, user, [(photo, area) for photo in photos if photo["shown_in"] != area])


def changed_by(log: sqlite3.Connection, id: str, user: str) -> list[str]:
    """The photos of an earlier change, if it was made by the same person"""
    rows = log.execute("SELECT photo FROM area_change WHERE id = ? AND user = ?", (id, user))
    return [row["photo"] for row in rows]


def undo(
    log: sqlite3.Connection, *, id: str, user: str, photos: Sequence[sqlite3.Row], change: str
) -> int:
    """These photos go back to where they were before an earlier change."""
    before = []
    for photo in photos:
        row = log.execute(
            """SELECT target FROM area_change WHERE photo = ? AND number <
                (SELECT number FROM area_change WHERE id = ? AND photo = ?)
            ORDER BY number DESC LIMIT 1""",
            (photo["id"], change, photo["id"]),
        ).fetchone()
        if row is None:
            # It was where its file lay. The run may have moved that one since.
            row = log.execute(
                "SELECT area AS target FROM area_change WHERE id = ? AND photo = ?",
                (change, photo["id"]),
            ).fetchone()
        before.append((photo, row["target"]))
    return _store(log, id, user, before)


def _store(
    log: sqlite3.Connection, id: str, user: str, targets: Sequence[tuple[sqlite3.Row, str]]
) -> int:
    """Log a change and apply it. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        known = log.execute("SELECT count(*) FROM area_change WHERE id = ?", (id,)).fetchone()[0]
        if known:
            return int(known)
        log.executemany(
            """INSERT INTO area_change (id, made_at, user, photo, area, path, sha256, target)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (id, now, user, photo["id"], photo["area"], photo["path"], photo["sha256"], area)
                for photo, area in targets
            ],
        )
        log.executemany(
            "DELETE FROM photo_area WHERE photo = ?", [(photo["id"],) for photo, _ in targets]
        )
        log.executemany(
            "INSERT INTO photo_area (photo, area) VALUES (?, ?)",
            [(photo["id"], area) for photo, area in targets if area != photo["area"]],
        )
    return len(targets)
