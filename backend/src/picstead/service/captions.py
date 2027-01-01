"""Captions that somebody wrote for photos. They replace the one in the file."""

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from picstead.database import transaction
from picstead.text import search_text

MAX_LENGTH = 1000


def clean(text: str) -> str:
    """Keeps line breaks, but nothing else that is invisible"""
    lines = text.replace("\r\n", "\n").split("\n")
    shown = ("".join(char if char.isprintable() else " " for char in line) for line in lines)
    return "\n".join(line.strip() for line in shown).strip()


def write(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    text: str | None,
) -> None:
    """The same caption for all. None shows the one in the file again."""
    _store(log, id, user, [(photo, text) for photo in photos])


def changed_by(log: sqlite3.Connection, id: str) -> list[str]:
    """The photos of an earlier change"""
    rows = log.execute("SELECT photo FROM caption_change WHERE id = ?", (id,))
    return [row["photo"] for row in rows]


def undo(
    log: sqlite3.Connection, *, id: str, user: str, photos: Sequence[sqlite3.Row], change: str
) -> None:
    """These photos get back what was written before an earlier change, or nothing."""
    before = []
    for photo in photos:
        row = log.execute(
            """SELECT text FROM caption_change WHERE photo = ? AND number <
                (SELECT number FROM caption_change WHERE id = ? AND photo = ?)
            ORDER BY number DESC LIMIT 1""",
            (photo["id"], change, photo["id"]),
        ).fetchone()
        before.append((photo, row["text"] if row else None))
    _store(log, id, user, before)


def of_photo(snapshot: sqlite3.Connection, photo: str) -> dict[str, Any] | None:
    row = snapshot.execute(
        """SELECT photo_caption.text AS own, caption.text AS written
        FROM timeline LEFT JOIN log.photo_caption ON photo_caption.photo = timeline.id
        LEFT JOIN caption USING (sha256) WHERE timeline.id = ?""",
        (photo,),
    ).fetchone()
    text = row and (row["own"] or row["written"])
    return {"text": text, "hand": row["own"] is not None} if text else None


def _store(
    log: sqlite3.Connection, id: str, user: str, texts: Sequence[tuple[sqlite3.Row, str | None]]
) -> None:
    """Log a change and apply it. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        if log.execute("SELECT 1 FROM caption_change WHERE id = ?", (id,)).fetchone():
            return
        log.executemany(
            """INSERT INTO caption_change (id, made_at, user, photo, area, path, sha256, text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (id, now, user, photo["id"], photo["area"], photo["path"], photo["sha256"], text)
                for photo, text in texts
            ],
        )
        log.executemany(
            "DELETE FROM photo_caption WHERE photo = ?", [(photo["id"],) for photo, _ in texts]
        )
        log.executemany(
            "INSERT INTO photo_caption (photo, text, search) VALUES (?, ?, ?)",
            [(photo["id"], text, search_text([text])) for photo, text in texts if text],
        )
