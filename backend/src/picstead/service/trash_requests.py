"""Emptying the trash: what may be deleted, what people confirmed, and what became of it.

The service cannot delete files. It writes the wish to the change log and leaves it in a file
for the run, see nightly/emptying.py. The results come back with the next snapshot.
"""

import json
import sqlite3
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

from picstead.database import transaction
from picstead.run_status import TRASH_DAYS, TRASH_REQUESTS

_SHOWN = 10
# When each photo was put into the trash. Only the last change counts, so taking a photo out and
# putting it back starts again.
_TRASHED = """SELECT photo, made_at, max(number) FROM log.change WHERE field = 'trash'
    GROUP BY photo HAVING value = 1"""


class RequestError(Exception):
    """Not possible. The text is a short code that the app translates."""


@dataclass(frozen=True)
class Item:
    """A photo in the trash with all its files"""

    photo: str
    # Path and fingerprint. The video of a Live Photo comes first: if only one file could be
    # deleted, the picture would still hide in the trash.
    files: tuple[tuple[str, str], ...]
    size: int
    trashed_at: str
    # The same file is still somewhere else in this area.
    copied: bool


def find(snapshot: sqlite3.Connection, area: str) -> tuple[list[Item], list[Item]]:
    """Photos that may be deleted, and those that have to wait"""
    rows = snapshot.execute(
        f"""SELECT dated.id, photo.path, photo.sha256, file.size, trashed.made_at,
            video.path AS video, video.sha256 AS video_sha256, video_file.size AS video_size,
            EXISTS (SELECT 1 FROM visible WHERE visible.area = dated.area
                AND visible.sha256 = photo.sha256) AS copied
        FROM ({_TRASHED}) AS trashed JOIN dated ON dated.id = trashed.photo
        JOIN main.photo ON photo.id = dated.id
        JOIN main.file ON file.area = photo.area AND file.path = photo.path
        LEFT JOIN main.photo AS video ON video.id = dated.live
        LEFT JOIN main.file AS video_file
            ON video_file.area = video.area AND video_file.path = video.path
        -- Photos that belong to another area than their file stay until they have moved.
        WHERE dated.area = ? AND photo.area = ?
            -- Deleted files that came back are only deleted again if somebody decides anew.
            AND NOT EXISTS (SELECT 1 FROM main.trash_file JOIN log.empty_change
                ON empty_change.id = trash_file.request
                WHERE trash_file.photo = dated.id AND state = 'done'
                    AND empty_change.made_at >= trashed.made_at)
        ORDER BY trashed.made_at, dated.id""",  # noqa: S608
        (area, area),
    )
    latest = datetime.now(UTC) - timedelta(days=TRASH_DAYS)
    ready: list[Item] = []
    later: list[Item] = []
    for row in rows:
        files = [(row["path"], row["sha256"])]
        if row["video"]:
            files.insert(0, (row["video"], row["video_sha256"]))
        item = Item(
            row["id"],
            tuple(files),
            row["size"] + (row["video_size"] or 0),
            row["made_at"],
            bool(row["copied"]),
        )
        (ready if datetime.fromisoformat(item.trashed_at) <= latest else later).append(item)
    return ready, later


def digest(items: Iterable[Item]) -> str:
    """Changes with everything that would be deleted, so that nobody confirms something unseen."""
    text = json.dumps([(item.photo, item.files) for item in items])
    return sha256(text.encode()).hexdigest()[:16]


def summary(snapshot: sqlite3.Connection, area: str) -> dict[str, Any]:
    ready, later = find(snapshot, area)
    return {
        "photos": len(ready),
        "size": sum(item.size for item in ready),
        "last": sum(not item.copied for item in ready),
        "digest": digest(ready),
        "later": len(later),
    }


def ask(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    settings: Path,
    *,
    id: str,
    user: str,
    area: str,
    seen: str,
) -> None:
    """Sending the same request again has no effect."""
    with transaction(log):
        if log.execute("SELECT 1 FROM empty_change WHERE id = ?", (id,)).fetchone():
            return
        if any(row["area"] == area for row in _open(log, snapshot)):
            raise RequestError("waiting")
        items, _ = find(snapshot, area)
        if not items:
            raise RequestError("nothing")
        if digest(items) != seen:
            raise RequestError("outdated")
        log.execute(
            "INSERT INTO empty_change (id, made_at, user, area) VALUES (?, ?, ?, ?)",
            (id, datetime.now(UTC).isoformat(timespec="seconds"), user, area),
        )
        files = [(item.photo, *file, item.trashed_at) for item in items for file in item.files]
        log.executemany(
            """INSERT INTO empty_file (request, number, photo, path, sha256, trashed_at)
            VALUES (?, ?, ?, ?, ?, ?)""",
            [(id, number, *file) for number, file in enumerate(files)],
        )
        # Before the log is saved, so that nothing waits that the run never hears of.
        _export(log, snapshot, settings)


def withdraw(
    log: sqlite3.Connection, snapshot: sqlite3.Connection, settings: Path, request: str
) -> None:
    """The run leaves out what it has not done yet."""
    with transaction(log):
        log.execute("UPDATE empty_change SET withdrawn = 1 WHERE id = ?", (request,))
        _export(log, snapshot, settings)


def release(
    log: sqlite3.Connection, snapshot: sqlite3.Connection, settings: Path, photos: Collection[str]
) -> None:
    """Has to come before these photos leave the trash, so that the run cannot miss it."""
    if _open(log, snapshot):
        _export(log, snapshot, settings, without=photos)


def area_of(log: sqlite3.Connection, request: str) -> str | None:
    row = log.execute("SELECT area FROM empty_change WHERE id = ?", (request,)).fetchone()
    return row["area"] if row else None


def latest(
    log: sqlite3.Connection, snapshot: sqlite3.Connection, areas: Sequence[str]
) -> list[dict[str, Any]]:
    """The latest requests in these areas and their results"""
    found = []
    for row in log.execute(
        f"""SELECT * FROM empty_change WHERE area IN ({", ".join("?" * len(areas))})
        ORDER BY number DESC LIMIT {_SHOWN}""",  # noqa: S608
        areas,
    ).fetchall():
        result = snapshot.execute(
            "SELECT blocked, finished_at FROM main.trash_request WHERE id = ?", (row["id"],)
        ).fetchone()
        if row["withdrawn"] and result is None:
            continue
        states = Counter(
            state["state"]
            for state in snapshot.execute(
                "SELECT coalesce(problem, state) AS state FROM main.trash_file WHERE request = ?",
                (row["id"],),
            )
        )
        files = log.execute(
            "SELECT count(*) FROM empty_file WHERE request = ?", (row["id"],)
        ).fetchone()[0]
        deleted = states.pop("done", 0)
        for waiting in ("planned", "deleting"):
            del states[waiting]
        found.append(
            {
                "id": row["id"],
                "at": row["made_at"],
                "user": row["user"],
                "area": row["area"],
                "files": files,
                "finished": result["finished_at"] if result else None,
                "blocked": result["blocked"] if result else None,
                "deleted": deleted,
                "problems": dict(states),
            }
        )
    return found


def _open(log: sqlite3.Connection, snapshot: sqlite3.Connection) -> list[sqlite3.Row]:
    done = {
        row["id"]
        for row in snapshot.execute(
            "SELECT id FROM main.trash_request WHERE finished_at IS NOT NULL"
        )
    }
    rows = log.execute("SELECT * FROM empty_change WHERE withdrawn = 0 ORDER BY number")
    return [row for row in rows if row["id"] not in done]


def _export(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    settings: Path,
    *,
    without: Collection[str] = (),
) -> None:
    requests = [
        {
            "id": row["id"],
            "area": row["area"],
            "files": [
                dict(file)
                for file in log.execute(
                    """SELECT photo, path, sha256, trashed_at FROM empty_file
                    WHERE request = ? AND photo IN
                        (SELECT photo FROM edit WHERE field = 'trash' AND value = 1)
                    ORDER BY number""",
                    (row["id"],),
                )
                if file["photo"] not in without
            ],
        }
        for row in _open(log, snapshot)
    ]
    file = settings / TRASH_REQUESTS
    draft = file.with_suffix(".new")
    draft.write_text(json.dumps({"requests": requests}, ensure_ascii=False), encoding="utf-8")
    with suppress(OSError):
        draft.chmod(0o640)  # The run belongs to the same group.
    draft.replace(file)
