"""Importing photos from a cloud: what was found, what people confirmed, what became of it.

The run reads the exports and copies, see nightly/import_check.py and nightly/importing.py. The
service only shows the numbers and leaves the confirmation in a file for the run.
"""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from picstead.database import transaction
from picstead.run_status import IMPORT_REQUESTS

_SHOWN = 10


class RequestError(Exception):
    """Not possible. The text is a short code that the app translates."""


def exports(snapshot: sqlite3.Connection, areas: Collection[str]) -> list[dict[str, Any]]:
    """What each export would add"""
    counts: defaultdict[tuple[str, str], dict[str, dict[str, int]]] = defaultdict(dict)
    for row in snapshot.execute(
        # A better version of a photo in the trash is not wanted either, see `_export`.
        """SELECT area, export, count(*) AS files, sum(size) AS size,
            CASE WHEN state != 'checked' THEN 'imported'
                WHEN same_as IN (SELECT sha256 FROM main.photo WHERE id IN
                    (SELECT photo FROM log.edit WHERE field = 'trash' AND value = 1))
                THEN 'deleted' ELSE result END AS what
        FROM main.import_file GROUP BY area, export, what"""
    ):
        counts[row["area"], row["export"]][row["what"]] = {
            "files": row["files"],
            "size": row["size"],
        }
    return [
        {
            "area": row["area"],
            "name": row["name"],
            "total": row["total"],
            "checked": row["checked"],
            "packed": row["packed"],
            "unknown": json.loads(row["unknown"]),
            "digest": row["digest"],
            "results": counts[row["area"], row["name"]],
        }
        for row in snapshot.execute("SELECT * FROM main.import_export ORDER BY area, name")
        if row["area"] in areas
    ]


def count(log: sqlite3.Connection, snapshot: sqlite3.Connection, areas: Collection[str]) -> int:
    """Exports with something new that nobody has confirmed yet"""
    waiting = {(row["area"], row["export"]) for row in _open(log, snapshot)}
    rows = snapshot.execute("SELECT area, name FROM main.import_export WHERE digest != ''")
    return sum(row["area"] in areas and (row["area"], row["name"]) not in waiting for row in rows)


def ask(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    settings: Path,
    *,
    id: str,
    user: str,
    area: str,
    export: str,
    seen: str,
) -> None:
    """Sending the same request again has no effect."""
    with transaction(log):
        if log.execute("SELECT 1 FROM import_change WHERE id = ?", (id,)).fetchone():
            return
        if any((row["area"], row["export"]) == (area, export) for row in _open(log, snapshot)):
            raise RequestError("waiting")
        found = snapshot.execute(
            "SELECT digest FROM main.import_export WHERE area = ? AND name = ?", (area, export)
        ).fetchone()
        if found is None or not found["digest"]:
            raise RequestError("nothing")
        if found["digest"] != seen:
            raise RequestError("outdated")
        log.execute(
            """INSERT INTO import_change (id, made_at, user, area, export, digest)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (id, datetime.now(UTC).isoformat(timespec="seconds"), user, area, export, seen),
        )
        # Before the log is saved, so that nothing waits that the run never hears of.
        _export(log, snapshot, settings)


def withdraw(
    log: sqlite3.Connection, snapshot: sqlite3.Connection, settings: Path, request: str
) -> None:
    """The run stops copying. What it has copied already stays."""
    with transaction(log):
        log.execute("UPDATE import_change SET withdrawn = 1 WHERE id = ?", (request,))
        _export(log, snapshot, settings)


def area_of(log: sqlite3.Connection, request: str) -> str | None:
    row = log.execute("SELECT area FROM import_change WHERE id = ?", (request,)).fetchone()
    return row["area"] if row else None


def latest(
    log: sqlite3.Connection, snapshot: sqlite3.Connection, areas: Sequence[str]
) -> list[dict[str, Any]]:
    """The latest requests in these areas and their results"""
    found = []
    for row in log.execute(
        f"""SELECT * FROM import_change WHERE area IN ({", ".join("?" * len(areas))})
        ORDER BY number DESC LIMIT {_SHOWN}""",  # noqa: S608
        areas,
    ).fetchall():
        result = snapshot.execute(
            "SELECT * FROM main.import_request WHERE id = ?", (row["id"],)
        ).fetchone()
        if row["withdrawn"] and result is None:
            continue
        found.append(
            {
                "id": row["id"],
                "at": row["made_at"],
                "user": row["user"],
                "area": row["area"],
                "export": row["export"],
                "withdrawn": bool(row["withdrawn"]),
                "files": result["files"] if result else None,
                "finished": result["finished_at"] if result else None,
                "blocked": result["blocked"] if result else None,
                "copied": result["copied"] if result else 0,
                "problems": json.loads(result["problems"]) if result else {},
            }
        )
    return found


def _open(log: sqlite3.Connection, snapshot: sqlite3.Connection) -> list[sqlite3.Row]:
    done = {
        row["id"]
        for row in snapshot.execute(
            "SELECT id FROM main.import_request WHERE finished_at IS NOT NULL"
        )
    }
    rows = log.execute("SELECT * FROM import_change WHERE withdrawn = 0 ORDER BY number")
    return [row for row in rows if row["id"] not in done]


def _export(log: sqlite3.Connection, snapshot: sqlite3.Connection, settings: Path) -> None:
    requests = [
        {
            "id": row["id"],
            "area": row["area"],
            "export": row["export"],
            "digest": row["digest"],
            # The run does not know what is in the trash. It must not bring larger versions of it.
            "trashed": [
                photo["same_as"]
                for photo in snapshot.execute(
                    """SELECT DISTINCT same_as FROM main.import_file
                    WHERE area = ? AND export = ? AND same_as IN
                        (SELECT sha256 FROM main.photo WHERE id IN
                            (SELECT photo FROM log.edit WHERE field = 'trash' AND value = 1))
                    ORDER BY same_as""",
                    (row["area"], row["export"]),
                )
            ],
        }
        for row in _open(log, snapshot)
    ]
    file = settings / IMPORT_REQUESTS
    draft = file.with_suffix(".new")
    draft.write_text(json.dumps({"requests": requests}, ensure_ascii=False), encoding="utf-8")
    with suppress(OSError):
        draft.chmod(0o640)  # The run belongs to the same group.
    draft.replace(file)
