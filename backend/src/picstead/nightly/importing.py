"""Copies new photos from an export into an area, after somebody confirmed it in the web app.

- Only areas in [import] of the configuration. The web app cannot change that.
- The export never changes. Nothing in the area is overwritten.
- Every step is in the database before it happens, so the next run goes on where one stopped.
- A file first gets a hidden name. Its own name appears once all of it is there and correct.

What is new was found out before, see import_check.py. Requests reach the run like those in
moving.py, see service/import_requests.py.
"""

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import time
from collections import Counter
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from itertools import count, groupby
from pathlib import Path, PurePosixPath
from typing import Any

from picstead.config import Config, Imports
from picstead.database import transaction
from picstead.nightly.moving import (
    Blocked,
    NotNowError,
    RefusedError,
    is_safe,
    judge,
    make_folders,
    remove_made_folders,
    rename,
)
from picstead.nightly.progress import progress
from picstead.nightly.requests import Requests
from picstead.nightly.scan import fingerprint
from picstead.run_status import IMPORT_REQUESTS

log = logging.getLogger(__name__)

_CHUNK = 1 << 20
# Stays free in the folder of the area
_FREE_SPACE = 1_000_000_000


def copy_all(connection: sqlite3.Connection, config: Config, deadline: float | None) -> None:
    """Called before the folders are read, so that the index knows the new files at once."""
    requests = Requests(config, IMPORT_REQUESTS)
    try:
        wanted = requests.get()
    except (OSError, ValueError) as error:
        log.error("Cannot read what to import: %s", error)
        return
    _add(connection, wanted)
    for request in connection.execute(
        "SELECT * FROM import_request WHERE finished_at IS NULL ORDER BY number"
    ).fetchall():
        blocked: Blocked | None = None
        try:
            if not _copy(connection, config, request, requests, deadline):
                continue  # The next run goes on.
        except NotNowError as error:
            log.error("Cannot import into area %s (%s)", request["area"], error.reason)
            blocked = error.reason
        if blocked and request["id"] not in wanted:
            _withdraw(connection, config, request)
            blocked = None
        connection.execute(
            "UPDATE import_request SET blocked = ?, finished_at = ? WHERE id = ?",
            (blocked, None if blocked else _now(), request["id"]),
        )


def _add(connection: sqlite3.Connection, requests: Mapping[str, Any]) -> None:
    known = {row["id"] for row in connection.execute("SELECT id FROM import_request")}
    for id, request in requests.items():
        if id in known:
            continue
        try:
            area, export = str(request["area"]), str(request["export"])
            digest = str(request["digest"])
        except KeyError:
            log.error("A request to import photos is damaged and left out")
            continue
        found = connection.execute(
            "SELECT digest FROM import_export WHERE area = ? AND name = ?", (area, export)
        ).fetchone()
        # Nobody has seen the numbers of a later check.
        fits = bool(digest) and found is not None and found["digest"] == digest
        end = ("{}", None) if fits else ('{"outdated": 1}', _now())
        with transaction(connection):
            files = 0
            if fits:
                files = connection.execute(
                    """UPDATE import_file SET state = 'planned', request = ?
                    WHERE area = ? AND export = ? AND state = 'checked' AND target IS NOT NULL""",
                    (id, area, export),
                ).rowcount
            connection.execute(
                """INSERT INTO import_request (id, area, export, files, problems, finished_at)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (id, area, export, files, *end),
            )


def _copy(
    connection: sqlite3.Connection,
    config: Config,
    request: sqlite3.Row,
    requests: Requests,
    deadline: float | None,
) -> bool:
    """Returns whether everything is done that can be done."""
    id, area = request["id"], request["area"]
    root = next((one.path for one in config.areas if one.id == area), None)
    if root is None or config.imports is None or area not in config.imports.areas:
        raise NotNowError("locked")
    source = _source(config.imports, request)
    rows = connection.execute(
        "SELECT * FROM import_file WHERE request = ? ORDER BY number", (id,)
    ).fetchall()
    rows.sort(key=lambda row: _group(row["target"]))
    left = sum(row["state"] in ("planned", "copying") for row in rows)
    if left and not (root.is_dir() and source.is_dir()):
        raise NotNowError("unreachable")
    progress.step("import", left, area)
    handled = copied = 0
    problems: Counter[str] = Counter()
    for _, members in groupby(rows, key=lambda row: _group(row["target"])):
        group = list(members)
        open_rows = [row for row in group if row["state"] in ("planned", "copying")]
        if not open_rows:
            continue
        if deadline is not None and time.monotonic() >= deadline:
            log.info("%s files of an export still have to be copied", left - handled)
            return False
        try:
            wish = requests.get().get(id)
            trashed = set(wish.get("trashed", ())) if wish else set()
        except (OSError, ValueError, TypeError) as error:
            raise NotNowError("unreachable") from error
        if wish is None:
            _withdraw(connection, config, request)
            return True
        for row, problem in _copy_group(
            connection, root, source, area, group, open_rows, trashed, first=not copied
        ):
            handled += 1
            if problem:
                problems[problem] += 1
                _refuse(connection, row, problem)
            else:
                copied += 1
        progress.done(handled)
    log.info("Copied %s files of an export into %s, %s not", copied, root, problems.total())
    return True


def _source(imports: Imports, request: sqlite3.Row) -> Path:
    if not (is_safe(request["export"]) and "/" not in request["export"]):
        raise NotNowError("locked")
    return imports.folder / str(request["area"]) / str(request["export"])


def _group(target: str) -> str:
    """The files of a Live Photo have the same one."""
    return str(PurePosixPath(target).with_suffix("")).casefold()


def _copy_group(
    connection: sqlite3.Connection,
    root: Path,
    source: Path,
    area: str,
    group: Sequence[sqlite3.Row],
    open_rows: Sequence[sqlite3.Row],
    trashed: Collection[str],
    *,
    first: bool,
) -> Iterator[tuple[sqlite3.Row, str | None]]:
    """Copies files that only differ in their ending. They get the same number if they need one."""
    try:
        end = _free_ending(root, group)
    except RefusedError as error:
        yield from ((row, error.problem) for row in open_rows)
        return
    except OSError as error:
        raise NotNowError("unreachable") from error
    if any(row["same_as"] in trashed for row in open_rows):
        yield from ((row, "trashed") for row in open_rows)
        return
    for row in open_rows:
        target = _numbered(row["target"], end)
        try:
            _copy_file(connection, root, source, area, row, target)
        except RefusedError as error:
            yield row, error.problem
        except OSError as error:
            if not source.is_dir():
                raise NotNowError("unreachable") from error
            found = judge(error, root, first=first)
            if isinstance(found, NotNowError):
                raise found from error
            yield row, found.problem
        else:
            first = False
            yield row, None


def _numbered(target: str, end: str) -> str:
    path = PurePosixPath(target)
    return str(path.with_name(f"{path.stem}{end}{path.suffix}"))


def _free_ending(root: Path, group: Sequence[sqlite3.Row]) -> str:
    """ "" or "_2", so that no file is in the way, or only the same one from an earlier run"""
    if not all(is_safe(row["target"]) and is_safe(row["path"]) for row in group):
        raise RefusedError("invalid")
    open_rows = [row for row in group if row["state"] in ("planned", "copying")]
    for row in group:
        if row["state"] not in ("planned", "copying"):
            # An earlier run has copied a file of this group, so the others should fit to it.
            end = PurePosixPath(row["new_path"]).stem[len(PurePosixPath(row["target"]).stem) :]
            if all(_is_free(root, one, _numbered(one["target"], end)) for one in open_rows):
                return end
    for number in count(1):
        end = f"_{number}" if number > 1 else ""
        if all(_is_free(root, row, _numbered(row["target"], end)) for row in open_rows):
            return end
    raise AssertionError


def _is_free(root: Path, row: sqlite3.Row, target: str) -> bool:
    path = root / target
    try:
        found = path.lstat()
    except FileNotFoundError:
        return True
    return bool(
        not path.is_symlink()
        and path.is_file()
        and found.st_size == row["size"]
        and fingerprint(path) == row["sha256"]
    )


def _copy_file(
    connection: sqlite3.Connection,
    root: Path,
    source: Path,
    area: str,
    row: sqlite3.Row,
    target: str,
) -> None:
    original = source / row["path"]
    if any(path.is_symlink() for path in [original, *original.parents[: row["path"].count("/")]]):
        raise RefusedError("invalid")
    new = root / target
    if not _is_free(root, row, target):
        raise RefusedError("taken")
    if not os.path.lexists(new):
        found = original.stat()
        if (found.st_size, found.st_mtime_ns) != (row["size"], row["mtime_ns"]):
            raise RefusedError("changed")
        if shutil.disk_usage(root).free < found.st_size + _FREE_SPACE:
            raise NotNowError("full")
        folder = PurePosixPath(target).parent
        connection.execute(
            "UPDATE import_file SET state = 'copying', new_path = ? WHERE number = ?",
            (target, row["number"]),
        )
        part = _part(root, target, row)
        try:
            make_folders(connection, root, area, folder)
            part.unlink(missing_ok=True)
            _write(original, part, row["sha256"])
            os.utime(part, ns=(found.st_atime_ns, found.st_mtime_ns))
            rename(part, new)
        except BaseException:
            with suppress(OSError):
                part.unlink(missing_ok=True)
            remove_made_folders(connection, root, area, folder)
            raise
    connection.execute(
        "UPDATE import_file SET state = 'copied', new_path = ? WHERE number = ?",
        (target, row["number"]),
    )
    connection.execute(
        "UPDATE import_request SET copied = copied + 1 WHERE id = ?", (row["request"],)
    )


def _part(root: Path, target: str, row: sqlite3.Row) -> Path:
    """Hidden, so that no scan takes it for a photo"""
    return (root / target).with_name(f".picstead-{row['request'][:8]}-{row['number']}.part")


def _write(original: Path, part: Path, sha256: str) -> None:
    digest = hashlib.sha256()
    with part.open("xb") as writer:
        for chunk in _chunks(original):
            digest.update(chunk)
            writer.write(chunk)
        writer.flush()
        os.fsync(writer.fileno())
    if digest.hexdigest() != sha256:
        raise RefusedError("changed")


def _chunks(original: Path) -> Iterator[bytes]:
    try:
        with original.open("rb") as reader:
            while chunk := reader.read(_CHUNK):
                yield chunk
    except OSError as error:
        if not original.parent.is_dir():
            raise
        # Only this file, so the others need not wait.
        raise RefusedError("other") from error


def _refuse(connection: sqlite3.Connection, row: sqlite3.Row, problem: str) -> None:
    """The next check looks at the file again, and somebody may confirm it once more."""
    connection.execute(
        "UPDATE import_file SET state = 'checked', request = NULL, new_path = NULL"
        " WHERE number = ?",
        (row["number"],),
    )
    _count_problem(connection, row["request"], problem)
    connection.execute(
        "UPDATE import_export SET state = '' WHERE area = ? AND name = ?",
        (row["area"], row["export"]),
    )


def _count_problem(
    connection: sqlite3.Connection, request: str, problem: str, number: int = 1
) -> None:
    row = connection.execute(
        "SELECT problems FROM import_request WHERE id = ?", (request,)
    ).fetchone()
    problems = json.loads(row["problems"])
    problems[problem] = problems.get(problem, 0) + number
    connection.execute(
        "UPDATE import_request SET problems = ? WHERE id = ?", (json.dumps(problems), request)
    )


def _withdraw(connection: sqlite3.Connection, config: Config, request: sqlite3.Row) -> None:
    root = next((one.path for one in config.areas if one.id == request["area"]), None)
    for row in connection.execute(
        "SELECT * FROM import_file WHERE request = ? AND state = 'copying'", (request["id"],)
    ).fetchall():
        if root:
            with suppress(OSError):
                _part(root, row["new_path"], row).unlink(missing_ok=True)
    left = connection.execute(
        """UPDATE import_file SET state = 'checked', request = NULL, new_path = NULL
        WHERE request = ? AND state IN ('planned', 'copying')""",
        (request["id"],),
    ).rowcount
    if left:
        _count_problem(connection, request["id"], "withdrawn", left)


def verify(connection: sqlite3.Connection) -> None:
    """The index has read the new files again. So it knows whether they arrived as they were."""
    for row in connection.execute(
        """SELECT import_file.*, file.sha256 AS found FROM import_file
        JOIN file ON file.area = import_file.area AND file.path = new_path
        WHERE state = 'copied'"""
    ).fetchall():
        connection.execute(
            "UPDATE import_file SET state = 'done' WHERE number = ?", (row["number"],)
        )
        if row["found"] != row["sha256"]:
            log.error("A copied file in area %s is not like its original", row["area"])
            _count_problem(connection, row["request"], "damaged")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
