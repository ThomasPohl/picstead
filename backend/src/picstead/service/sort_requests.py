"""What people confirmed on the page for sorting, and what became of it.

The service cannot move files. It writes the wish to the change log and leaves it in a file for
the run, see nightly/moving.py. The results come back with the next snapshot.
"""

import json
import sqlite3
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from picstead.database import transaction
from picstead.run_status import SORT_REQUESTS
from picstead.service.sorting import Move, folder_of

_SHOWN = 10


class RequestError(Exception):
    """Not possible. The text is a short code that the app translates."""


def movable(moves: Iterable[Move], area: str, new_area: str | None = None) -> list[Move]:
    """Those within an area, or from there to another one"""
    way = area, new_area or area
    return [move for move in moves if (move.area, move.new_area) == way]


def digest(moves: Iterable[Move]) -> str:
    """Changes with everything that would happen, so that nobody confirms something unseen."""
    text = json.dumps([(move.photo, move.path, move.new_path) for move in moves])
    return sha256(text.encode()).hexdigest()[:16]


def ask(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    settings: Path,
    *,
    id: str,
    user: str,
    area: str,
    new_area: str | None = None,
    moves: Sequence[Move],
    skip: Collection[str],
) -> None:
    chosen = [move for move in moves if folder_of(move.new_path) not in skip]
    contents = {
        row["path"]: row["sha256"]
        for row in snapshot.execute(
            "SELECT path, sha256 FROM photo WHERE area = ? AND missing_since IS NULL", (area,)
        )
    }
    rows = [(move.photo, move.path, move.new_path, contents[move.path]) for move in chosen]
    _store(log, snapshot, settings, id, user, (area, new_area or area), "sort", None, rows)


def undo(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    settings: Path,
    *,
    id: str,
    user: str,
    request: str,
) -> None:
    """Moves back all files that are still where the request brought them."""
    if not _may_undo(log, snapshot, request):
        raise RequestError("undone")
    areas = areas_of(log, request)
    if areas is None:
        raise RequestError("undone")
    area, new_area = areas
    rows = snapshot.execute(
        """SELECT sort_move.photo, new_path, sort_move.path, sort_move.sha256
        FROM main.sort_move JOIN main.photo ON photo.area = ? AND photo.path = new_path
            AND photo.sha256 = sort_move.sha256 AND missing_since IS NULL
        WHERE request = ? AND state = 'done' ORDER BY number""",
        (new_area, request),
    )
    back = [tuple(row) for row in rows]
    if area != new_area:
        # Only the files go back. In the app, the photos stay in the area where they are now.
        log.executemany(
            "INSERT OR IGNORE INTO photo_area (photo, area) VALUES (?, ?)",
            [(photo, new_area) for photo, *_ in back],
        )
    _store(log, snapshot, settings, id, user, (new_area, area), "undo", request, back)


def withdraw(
    log: sqlite3.Connection, snapshot: sqlite3.Connection, settings: Path, request: str
) -> None:
    """The run leaves out what it has not done yet."""
    with transaction(log):
        log.execute("UPDATE sort_change SET withdrawn = 1 WHERE id = ?", (request,))
        _export(log, snapshot, settings)


def areas_of(log: sqlite3.Connection, request: str) -> tuple[str, str] | None:
    """Where the files come from and where they go"""
    row = log.execute(
        "SELECT area, coalesce(new_area, area) AS new_area FROM sort_change WHERE id = ?",
        (request,),
    ).fetchone()
    return (row["area"], row["new_area"]) if row else None


def latest(
    log: sqlite3.Connection, snapshot: sqlite3.Connection, areas: Sequence[str]
) -> list[dict[str, Any]]:
    """The latest requests in these areas and their results"""
    found = []
    marks = ", ".join("?" * len(areas))
    for row in log.execute(
        f"""SELECT * FROM sort_change WHERE area IN ({marks})
            AND coalesce(new_area, area) IN ({marks})
        ORDER BY number DESC LIMIT {_SHOWN}""",  # noqa: S608
        (*areas, *areas),
    ).fetchall():
        result = snapshot.execute(
            "SELECT blocked, finished_at FROM main.sort_request WHERE id = ?", (row["id"],)
        ).fetchone()
        finished = result["finished_at"] if result else None
        if row["withdrawn"] and result is None:
            continue
        states = Counter[str]()
        for state in snapshot.execute(
            "SELECT coalesce(problem, state) AS state FROM main.sort_move WHERE request = ?",
            (row["id"],),
        ):
            states[state["state"]] += 1
        files = log.execute(
            "SELECT count(*) FROM sort_move WHERE request = ?", (row["id"],)
        ).fetchone()[0]
        moved = states.pop("done", 0)
        del states["planned"]
        found.append(
            {
                "id": row["id"],
                "at": row["made_at"],
                "user": row["user"],
                "area": row["area"],
                "to": row["new_area"] or row["area"],
                "action": row["action"],
                "files": files,
                "finished": finished,
                "blocked": result["blocked"] if result else None,
                "moved": moved,
                "problems": dict(states),
                "canUndo": finished is not None
                and moved > 0
                and _may_undo(log, snapshot, row["id"]),
            }
        )
    return found


def waiting(log: sqlite3.Connection, snapshot: sqlite3.Connection, areas: Collection[str]) -> bool:
    return any(row["area"] in areas or row["new_area"] in areas for row in _open(log, snapshot))


def _open(log: sqlite3.Connection, snapshot: sqlite3.Connection) -> list[sqlite3.Row]:
    done = {
        row["id"]
        for row in snapshot.execute(
            "SELECT id FROM main.sort_request WHERE finished_at IS NOT NULL"
        )
    }
    rows = log.execute("SELECT * FROM sort_change WHERE withdrawn = 0 ORDER BY number")
    return [row for row in rows if row["id"] not in done]


def _may_undo(log: sqlite3.Connection, snapshot: sqlite3.Connection, request: str) -> bool:
    row = log.execute("SELECT action FROM sort_change WHERE id = ?", (request,)).fetchone()
    if row is None or row["action"] != "sort":
        return False
    return not log.execute(
        "SELECT 1 FROM sort_change WHERE undone = ? AND withdrawn = 0", (request,)
    ).fetchone()


def _store(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    settings: Path,
    id: str,
    user: str,
    areas: tuple[str, str],
    action: str,
    undone: str | None,
    rows: Sequence[tuple[Any, ...]],
) -> None:
    """Sending the same request again has no effect."""
    with transaction(log):
        if log.execute("SELECT 1 FROM sort_change WHERE id = ?", (id,)).fetchone():
            return
        if waiting(log, snapshot, areas):
            raise RequestError("waiting")
        if not rows:
            raise RequestError("nothing")
        log.execute(
            """INSERT INTO sort_change (id, made_at, user, area, new_area, action, undone)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (id, datetime.now(UTC).isoformat(timespec="seconds"), user, *areas, action, undone),
        )
        log.executemany(
            """INSERT INTO sort_move (request, number, photo, path, new_path, sha256)
            VALUES (?, ?, ?, ?, ?, ?)""",
            [(id, number, *row) for number, row in enumerate(rows)],
        )
        # Before the log is saved, so that nothing waits that the run never hears of.
        _export(log, snapshot, settings)


def _export(log: sqlite3.Connection, snapshot: sqlite3.Connection, settings: Path) -> None:
    requests = [
        {
            "id": row["id"],
            "area": row["area"],
            "new_area": row["new_area"] or row["area"],
            "moves": [
                dict(move)
                for move in log.execute(
                    """SELECT photo, path, new_path, sha256 FROM sort_move WHERE request = ?
                    ORDER BY number""",
                    (row["id"],),
                )
            ],
        }
        for row in _open(log, snapshot)
    ]
    file = settings / SORT_REQUESTS
    draft = file.with_suffix(".new")
    draft.write_text(json.dumps({"requests": requests}, ensure_ascii=False), encoding="utf-8")
    with suppress(OSError):
        draft.chmod(0o640)  # The run belongs to the same group.
    draft.replace(file)
