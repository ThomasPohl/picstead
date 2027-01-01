"""Deletes the files that somebody confirmed in the web app, when emptying the trash.

Nothing can bring these files back except a backup. That is why every rule is checked here
again, whatever the service asks for:

- Only areas in [trash] of the configuration. The web app cannot change that.
- Only photos that were in the trash for 30 days, and still are right before the deletion.
- Only the very file that somebody saw in the app: same number, same place, same content.
- Every step is in the database before it happens. After a power failure, the next run sees
  what the last one still managed to do.

Requests reach the run like those in moving.py, see service/trash_requests.py.
"""

import json
import logging
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from itertools import groupby
from pathlib import Path
from typing import Any

from picstead.config import Config
from picstead.database import transaction
from picstead.nightly.moving import (
    Blocked,
    NotNowError,
    Problem,
    RefusedError,
    check_source,
    is_safe,
    judge,
)
from picstead.nightly.progress import progress
from picstead.nightly.scan import fingerprint
from picstead.run_status import TRASH_DAYS, TRASH_REQUESTS

log = logging.getLogger(__name__)


class _Requests:
    """What the service asks for at this moment. People may change their mind during a run."""

    def __init__(self, config: Config) -> None:
        self._file = config.settings_dir and config.settings_dir / TRASH_REQUESTS
        self._state: tuple[int, int] | None = None
        self._found: dict[str, dict[str, Any]] = {}

    def get(self) -> Mapping[str, dict[str, Any]]:
        """By number. Raises OSError or ValueError if they cannot be read."""
        if self._file is None:
            return {}
        try:
            info = self._file.stat()
            if self._state != (state := (info.st_mtime_ns, info.st_ino)):
                text = self._file.read_text(encoding="utf-8")
                try:
                    self._found = {str(item["id"]): item for item in json.loads(text)["requests"]}
                except (KeyError, TypeError) as error:
                    raise ValueError("Not a list of requests") from error
                self._state = state
        except FileNotFoundError:
            return {}
        return self._found

    def wants(self, request: str, photo: str) -> bool:
        found = self.get().get(request, {"files": []})
        return any(file["photo"] == photo for file in found["files"])


def empty_all(connection: sqlite3.Connection, config: Config) -> bool:
    """Called before the folders are read. Returns whether any file is gone now."""
    requests = _Requests(config)
    try:
        wanted = requests.get()
    except (OSError, ValueError) as error:
        log.error("Cannot read what to delete: %s", error)
        return False
    _add(connection, wanted)
    deleted = 0
    for request in connection.execute(
        "SELECT id, area FROM trash_request WHERE finished_at IS NULL ORDER BY number"
    ).fetchall():
        rows = connection.execute(
            """SELECT * FROM trash_file WHERE request = ? AND state IN ('planned', 'deleting')
            ORDER BY number""",
            (request["id"],),
        ).fetchall()
        count, blocked = _delete(connection, config, request["area"], rows, requests)
        deleted += count
        if blocked and request["id"] not in wanted:
            connection.execute(
                """UPDATE trash_file SET state = 'failed', problem = 'withdrawn'
                WHERE request = ? AND state IN ('planned', 'deleting')""",
                (request["id"],),
            )
            blocked = None
        connection.execute(
            "UPDATE trash_request SET blocked = ?, finished_at = ? WHERE id = ?",
            (blocked, None if blocked else _now().isoformat(timespec="seconds"), request["id"]),
        )
    return deleted > 0


def _add(connection: sqlite3.Connection, requests: Mapping[str, Any]) -> None:
    known = {row["id"] for row in connection.execute("SELECT id FROM trash_request")}
    latest = _now() - timedelta(days=TRASH_DAYS)
    for id, request in requests.items():
        if id in known:
            continue
        try:
            area = str(request["area"])
            rows = [
                (
                    id,
                    number,
                    *(str(file[key]) for key in ("photo", "path", "sha256")),
                    *(
                        ("planned", None)
                        if datetime.fromisoformat(file["trashed_at"]) <= latest
                        else ("failed", "early")
                    ),
                )
                for number, file in enumerate(request["files"])
            ]
        except (KeyError, TypeError, ValueError):
            log.error("A request to delete photos is damaged and left out")
            continue
        with transaction(connection):
            connection.execute("INSERT INTO trash_request (id, area) VALUES (?, ?)", (id, area))
            connection.executemany(
                """INSERT INTO trash_file (request, number, photo, path, sha256, state, problem)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )


def _delete(
    connection: sqlite3.Connection,
    config: Config,
    area: str,
    rows: Sequence[sqlite3.Row],
    requests: _Requests,
) -> tuple[int, Blocked | None]:
    """Returns how many files are gone, and why the rest has to wait, if it has to."""
    root = next((one.path for one in config.areas if one.id == area), None)
    if root is None or area not in config.trash:
        log.warning("Nothing is deleted in area %s, because [trash] does not allow it", area)
        return 0, "locked"
    if not root.is_dir():
        return 0, "unreachable"
    progress.step("delete", len(rows), area)
    deleted = failed = 0
    for photo, members in groupby(rows, key=lambda row: row["photo"]):
        group = list(members)
        try:
            # The files of a Live Photo stay together as long as none is gone.
            _check_group(connection, root, area, group, requests)
            for row in group:
                _delete_file(connection, root, area, row, first=not deleted)
                deleted += 1
        except RefusedError as error:
            failed += _refuse(connection, group, error.problem)
            log.warning("A file of photo %s is not deleted (%s)", photo, error.problem)
        except NotNowError as error:
            log.error("Cannot delete photos in %s (%s)", root, error.reason)
            return deleted, error.reason
        progress.done(deleted + failed)
    log.info("Deleted %s files in area %s, %s stay", deleted, area, failed)
    return deleted, None


def _check_group(
    connection: sqlite3.Connection,
    root: Path,
    area: str,
    group: Sequence[sqlite3.Row],
    requests: _Requests,
) -> None:
    left = []
    for row in group:
        if not is_safe(row["path"]):
            raise RefusedError("invalid")
        if row["state"] == "deleting" and _is_gone(root, row["path"]):
            # An earlier run was interrupted between the file and the database.
            _finish(connection, area, row)
        else:
            left.append(row)
    try:
        for row in left:
            path = root / row["path"]
            check_source(connection, area, row, path)
            _check_number(connection, area, row)
            # Somebody may have put another file there with the same size and time.
            if fingerprint(path) != row["sha256"]:
                raise RefusedError("changed")
    except OSError as error:
        raise judge(error, root, first=False) from error
    try:
        # As late as possible, because reading large videos takes a while.
        if left and not requests.wants(left[0]["request"], left[0]["photo"]):
            raise RefusedError("withdrawn")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise NotNowError("unreachable") from error


def _check_number(connection: sqlite3.Connection, area: str, row: sqlite3.Row) -> None:
    """Numbers are random. With a new index, no old request fits anymore."""
    if not connection.execute(
        """SELECT 1 FROM photo WHERE area = ? AND path = ? AND missing_since IS NULL
            AND (id = ? OR id = (SELECT video FROM live WHERE photo = ?))""",
        (area, row["path"], row["photo"], row["photo"]),
    ).fetchone():
        raise RefusedError("changed")


def _is_gone(root: Path, path: str) -> bool:
    """Not if the whole folder is missing, because then the storage may be disconnected."""
    return root.is_dir() and not (root / path).exists(follow_symlinks=False)


def _delete_file(
    connection: sqlite3.Connection, root: Path, area: str, row: sqlite3.Row, *, first: bool
) -> None:
    key = (row["request"], row["number"])
    if _state(connection, key) == "done":
        return
    connection.execute(
        "UPDATE trash_file SET state = 'deleting' WHERE request = ? AND number = ?", key
    )
    try:
        (root / row["path"]).unlink()
    except OSError as error:
        connection.execute(
            "UPDATE trash_file SET state = 'planned' WHERE request = ? AND number = ?", key
        )
        raise judge(error, root, first=first) from error
    _finish(connection, area, row)


def _state(connection: sqlite3.Connection, key: tuple[str, int]) -> str:
    row = connection.execute(
        "SELECT state FROM trash_file WHERE request = ? AND number = ?", key
    ).fetchone()
    return str(row["state"])


def _finish(connection: sqlite3.Connection, area: str, row: sqlite3.Row) -> None:
    with transaction(connection):
        connection.execute(
            "UPDATE trash_file SET state = 'done' WHERE request = ? AND number = ?",
            (row["request"], row["number"]),
        )
        connection.execute("DELETE FROM file WHERE area = ? AND path = ?", (area, row["path"]))
        # The number stays known. If the file comes back, for example from a phone that saves
        # it again, it is in the trash as before. Many deleted photos must not look like a
        # disconnected folder either.
        connection.execute(
            """UPDATE photo SET missing_since = ?
            WHERE area = ? AND path = ? AND missing_since IS NULL""",
            (_now().isoformat(timespec="seconds"), area, row["path"]),
        )


def _refuse(connection: sqlite3.Connection, group: Sequence[sqlite3.Row], problem: Problem) -> int:
    return sum(
        connection.execute(
            """UPDATE trash_file SET state = 'failed', problem = ?
            WHERE request = ? AND number = ? AND state != 'done'""",
            (problem, row["request"], row["number"]),
        ).rowcount
        for row in group
    )


def _now() -> datetime:
    return datetime.now(UTC)
