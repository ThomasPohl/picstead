"""Tags that people give to photos.

A tag exists as long as a photo has it. Upper and lower case do not matter: "Garten" and
"garten" are the same tag.
"""

import sqlite3
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime

from picstead.database import transaction
from picstead.text import search_text

MAX_LENGTH = 50


def key_of(tag: str) -> str:
    return unicodedata.normalize("NFC", tag.casefold())


def change(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    tag: str,
    present: bool,
) -> list[str]:
    """Add or remove a tag. Returns only the photos that really changed, for "undo".

    Sending the same change again has no effect and gets the same answer.
    """
    key = key_of(tag)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        known = log.execute("SELECT photo FROM tag_change WHERE id = ?", (id,)).fetchall()
        if known:
            return [row["photo"] for row in known]
        having = {
            row["photo"] for row in log.execute("SELECT photo FROM photo_tag WHERE key = ?", (key,))
        }
        changed = [photo for photo in photos if (photo["id"] in having) != present]
        log.executemany(
            """INSERT INTO tag_change (id, made_at, user, photo, area, path, sha256, tag, present)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (id, now, user, row["id"], row["area"], row["path"], row["sha256"], tag, present)
                for row in changed
            ],
        )
        if present:
            log.executemany(
                "INSERT INTO photo_tag (photo, key, tag, search) VALUES (?, ?, ?, ?)",
                [(photo["id"], key, tag, search_text([tag])) for photo in changed],
            )
        else:
            log.executemany(
                "DELETE FROM photo_tag WHERE photo = ? AND key = ?",
                [(photo["id"], key) for photo in changed],
            )
    return [photo["id"] for photo in changed]


def names(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[str]:
    """All tags of visible photos in these areas, by name."""
    rows = snapshot.execute(
        f"""SELECT max(tag) AS tag FROM log.photo_tag JOIN visible ON visible.id = photo
        WHERE visible.area IN ({", ".join("?" * len(areas))})
        GROUP BY key ORDER BY key""",  # noqa: S608
        areas,
    )
    return [row["tag"] for row in rows]


def of_photo(snapshot: sqlite3.Connection, photo: str) -> list[str]:
    rows = snapshot.execute("SELECT tag FROM log.photo_tag WHERE photo = ? ORDER BY key", (photo,))
    return [row["tag"] for row in rows]
