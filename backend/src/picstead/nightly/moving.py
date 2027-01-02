"""Moves photos into the folders that somebody confirmed in the web app.

Only this code, emptying.py, importing.py and entries.py change anything where the originals
are. The rules here:

- Only areas in [sorting] of the configuration. The web app cannot change that.
- Files are renamed and never overwritten. Only if another area is on another drive, a file is
  copied, read back and compared, and its original is removed after that.
- Files only go to another area if both are in [sorting].
- Every step is in the database before it happens. After a power failure, the next run sees
  from the files how far the last one came, and goes on.
- Files that belong together, such as picture and video of a Live Photo, move together or not
  at all.

The service cannot write here and the run cannot read what people enter, so the service leaves
its requests in a file, see service/sort_requests.py. Nothing in it is trusted.
"""

import ctypes
import errno
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal

from picstead.config import Config
from picstead.database import transaction
from picstead.nightly.progress import progress
from picstead.nightly.scan import fingerprint
from picstead.run_status import SORT_REQUESTS

log = logging.getLogger(__name__)

# Shown in the app, see web/src/sorting.ts
Problem = Literal["taken", "gone", "changed", "invalid", "withdrawn", "early", "other"]
Blocked = Literal["read-only", "unreachable", "locked", "full"]

# Below the numbers that people.py gives to faces in other areas
_ALONE = -1_000_000
# Without the right to write, the first file already fails. Later ones are open in a program.
_DENIED = {errno.EACCES, errno.EPERM, errno.EBUSY}
_FULL = {errno.ENOSPC, errno.EDQUOT}
_CHUNK = 1 << 20
# Stays free in the folder of the area
_FREE_SPACE = 1_000_000_000
_BAD_NAME = {errno.EINVAL, errno.ENAMETOOLONG, errno.ENOTDIR, errno.EILSEQ}


class NotNowError(Exception):
    """Nothing in this area can be changed at the moment. The next run tries again."""

    def __init__(self, reason: Blocked) -> None:
        super().__init__(reason)
        self.reason = reason


class RefusedError(Exception):
    """These files stay where they are."""

    def __init__(self, problem: Problem) -> None:
        super().__init__(problem)
        self.problem = problem


@dataclass(frozen=True)
class _Way:
    """From one area to the same or another one"""

    area: str
    root: Path
    new_area: str
    new_root: Path


def move_all(connection: sqlite3.Connection, config: Config) -> bool:
    """Called before the folders are read, so that the index already knows the new places.

    Returns whether any file has another path now.
    """
    wanted = _requests(config)
    if wanted is None:
        return False
    before = _count_done(connection)
    _add(connection, wanted)
    for request in connection.execute(
        "SELECT id, area, new_area FROM sort_request WHERE finished_at IS NULL ORDER BY number"
    ).fetchall():
        rows = connection.execute(
            "SELECT * FROM sort_move WHERE request = ? AND state = 'planned' ORDER BY number",
            (request["id"],),
        ).fetchall()
        areas = request["area"], request["new_area"] or request["area"]
        blocked = _move(connection, config, areas, rows, request["id"] in wanted)
        # A group that was copied in part has to come to its end.
        if blocked and request["id"] not in wanted and not _is_copying(connection, request["id"]):
            connection.execute(
                """UPDATE sort_move SET state = 'failed', problem = 'withdrawn'
                WHERE request = ? AND state = 'planned'""",
                (request["id"],),
            )
            blocked = None
        connection.execute(
            "UPDATE sort_request SET blocked = ?, finished_at = ? WHERE id = ?",
            (blocked, None if blocked else _now(), request["id"]),
        )
    return _count_done(connection) > before


def _is_copying(connection: sqlite3.Connection, request: str) -> bool:
    return bool(
        connection.execute(
            "SELECT 1 FROM sort_move WHERE request = ? AND state = 'planned' AND copying",
            (request,),
        ).fetchone()
    )


def _count_done(connection: sqlite3.Connection) -> int:
    row = connection.execute("SELECT count(*) FROM sort_move WHERE state = 'done'").fetchone()
    return int(row[0])


def _requests(config: Config) -> dict[str, Any] | None:
    """What the service asks for, by number. None if it cannot be read."""
    if config.settings_dir is None:
        return None
    try:
        text = (config.settings_dir / SORT_REQUESTS).read_text(encoding="utf-8")
        found = {str(request["id"]): request for request in json.loads(text)["requests"]}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError) as error:
        log.error("Cannot read what to sort: %s", error)
        return None
    return found


def _add(connection: sqlite3.Connection, requests: Mapping[str, Any]) -> None:
    known = {row["id"] for row in connection.execute("SELECT id FROM sort_request")}
    for id, request in requests.items():
        if id in known:
            continue
        try:
            area = str(request["area"])
            new_area = str(request.get("new_area") or area)
            rows = [
                (
                    id,
                    number,
                    *(str(move[key]) for key in ("photo", "path", "new_path", "sha256")),
                )
                for number, move in enumerate(request["moves"])
            ]
        except (KeyError, TypeError, AttributeError):
            log.error("A request to sort photos is damaged and left out")
            continue
        with transaction(connection):
            connection.execute(
                "INSERT INTO sort_request (id, area, new_area) VALUES (?, ?, ?)",
                (id, area, new_area),
            )
            connection.executemany(
                """INSERT INTO sort_move (request, number, photo, path, new_path, sha256, state)
                VALUES (?, ?, ?, ?, ?, ?, 'planned')""",
                rows,
            )


def _move(
    connection: sqlite3.Connection,
    config: Config,
    areas: tuple[str, str],
    rows: Sequence[sqlite3.Row],
    wanted: bool,
) -> Blocked | None:
    """Returns why the rest has to wait, if it has to."""
    roots = {one.id: one.path for one in config.areas if one.id in config.sorting}
    area, new_area = areas
    for one in areas:
        if one not in roots:
            log.warning(
                "Photos in area %s are not sorted, because [sorting] does not allow it", one
            )
            return "locked"
        if not roots[one].is_dir():
            return "unreachable"
    way = _Way(area, roots[area], new_area, roots[new_area])
    progress.step("move", len(rows), area)
    moved = failed = 0
    for _, members in groupby(rows, key=lambda row: row["photo"]):
        group = list(members)
        problem: Problem | None = None
        try:
            _move_group(connection, way, group, wanted, first=not moved)
            moved += len(group)
        except RefusedError as error:
            problem = error.problem
            failed += len(group)
            log.warning("%s stays where it is (%s)", way.root / group[0]["path"], problem)
        except NotNowError as error:
            log.error("Cannot move photos in %s (%s)", way.root, error.reason)
            return error.reason
        connection.executemany(
            "UPDATE sort_move SET state = ?, problem = ? WHERE request = ? AND number = ?",
            [
                ("failed" if problem else "done", problem, row["request"], row["number"])
                for row in group
            ],
        )
        progress.done(moved + failed)
    log.info("Sorted %s files in area %s, %s stay where they are", moved, area, failed)
    return None


def _move_group(
    connection: sqlite3.Connection,
    way: _Way,
    group: Sequence[sqlite3.Row],
    wanted: bool,
    *,
    first: bool,
) -> None:
    pairs = []
    for row in group:
        if not (is_safe(row["path"]) and is_safe(row["new_path"])):
            raise RefusedError("invalid")
        pairs.append((way.root / row["path"], way.new_root / row["new_path"]))
    renamed: list[tuple[Path, Path]] = []
    copied: list[tuple[sqlite3.Row, Path, Path]] = []
    # As soon as the original of a copy is gone, the group can only go forward.
    no_way_back = False
    try:
        ready = []
        for row, (old, new) in zip(group, pairs, strict=True):
            if row["copying"]:
                _part(row, new).unlink(missing_ok=True)
            # An earlier run may have been interrupted between the file and the database.
            if _is_moved(connection, way, row, old, new):
                if row["copying"]:
                    no_way_back = True
                else:
                    renamed.append((old, new))
            elif row["copying"] and _is_copied(row, old, new):
                copied.append((row, old, new))
            else:
                ready.append((row, old, new))
        if ready and not wanted and not no_way_back:
            raise RefusedError("withdrawn")
        for row, old, _ in ready:
            check_source(connection, way.area, row, old)
        for row, old, new in ready:
            folder = PurePosixPath(row["new_path"]).parent
            make_folders(connection, way.new_root, way.new_area, folder)
            try:
                rename(old, new)
                renamed.append((old, new))
            except OSError as error:
                if error.errno != errno.EXDEV or way.area == way.new_area:
                    raise
                _copy(connection, way, row, old, new)
                copied.append((row, old, new))
        for row, old, _ in copied:
            check_source(connection, way.area, row, old)
        for _, old, _ in copied:
            old.unlink()
            no_way_back = True
    except (OSError, RefusedError) as error:
        if no_way_back:
            # Both files are complete, so the next run only has to remove the rest.
            log.error("%s is not completely moved: %s", way.root / group[0]["path"], error)
            raise NotNowError("unreachable") from error
        try:
            for row, _, new in copied:
                new.unlink()
                _set_copying(connection, row, False)
            for old, new in reversed(renamed):
                rename(new, old)
        except OSError as worse:
            # The next run finds out where the files are.
            raise NotNowError("unreachable") from worse
        for row in group:
            folder = PurePosixPath(row["new_path"]).parent
            remove_made_folders(connection, way.new_root, way.new_area, folder)
        if isinstance(error, OSError):
            root = way.new_root if way.root.is_dir() else way.root
            raise judge(error, root, first=first) from error
        raise
    with transaction(connection):
        # File and claims refer to each other.
        connection.execute("PRAGMA defer_foreign_keys = ON")
        for row, (_, new) in zip(group, pairs, strict=True):
            _register(connection, way, row, new)
    for row in group:
        remove_made_folders(connection, way.root, way.area, PurePosixPath(row["path"]).parent)


def _register(connection: sqlite3.Connection, way: _Way, row: sqlite3.Row, new: Path) -> None:
    """The index knows the new place, so that nothing has to be read again."""
    source, target = (way.area, row["path"]), (way.new_area, row["new_path"])
    if connection.execute("SELECT 1 FROM file WHERE area = ? AND path = ?", source).fetchone():
        # A file that was there earlier is gone, otherwise renaming would have failed.
        connection.execute("DELETE FROM file WHERE area = ? AND path = ?", target)
    if way.area != way.new_area:
        # Groups of faces belong to one area. Until the next one is found, each face is alone.
        lowest = connection.execute("SELECT min(number) FROM face").fetchone()[0] or 0
        faces = connection.execute(
            """SELECT photo, x, y FROM face WHERE photo IN
                (SELECT id FROM photo WHERE area = ? AND path = ?)""",
            source,
        ).fetchall()
        connection.executemany(
            "UPDATE face SET number = ? WHERE photo = ? AND x = ? AND y = ?",
            [(min(lowest, _ALONE) - number, *face) for number, face in enumerate(faces, start=1)],
        )
    for table in ("file", "claim", "photo"):
        connection.execute(
            f"UPDATE {table} SET area = ?, path = ? WHERE area = ? AND path = ?",  # noqa: S608
            (*target, *source),
        )
    if way.area != way.new_area:
        # Not every drive keeps the time to the last digit.
        connection.execute(
            "UPDATE file SET mtime_ns = ? WHERE area = ? AND path = ?",
            (new.lstat().st_mtime_ns, *target),
        )


def _copy(
    connection: sqlite3.Connection, way: _Way, row: sqlite3.Row, old: Path, new: Path
) -> None:
    """To another drive. The original stays for now."""
    found = old.stat()
    check_space(way.new_root, found.st_size)
    _set_copying(connection, row, True)
    part = _part(row, new)
    try:
        write_copy(old, part, row["sha256"])
        if fingerprint(part) != row["sha256"]:
            raise RefusedError("other")
        os.utime(part, ns=(found.st_atime_ns, found.st_mtime_ns))
        rename(part, new)
    except (OSError, RefusedError):
        with suppress(OSError):
            part.unlink(missing_ok=True)
        _set_copying(connection, row, False)
        raise


def _part(row: sqlite3.Row, new: Path) -> Path:
    """Hidden, so that no scan takes it for a photo"""
    return new.with_name(f".picstead-{row['request'][:8]}-{row['number']}.part")


def _set_copying(connection: sqlite3.Connection, row: sqlite3.Row, copying: bool) -> None:
    connection.execute(
        "UPDATE sort_move SET copying = ? WHERE request = ? AND number = ?",
        (copying, row["request"], row["number"]),
    )


def _is_copied(row: sqlite3.Row, old: Path, new: Path) -> bool:
    """Whether the copy is complete and its original still has to go"""
    return (
        _size(old) is not None
        and _size(new) is not None
        and not new.is_symlink()
        and fingerprint(new) == row["sha256"]
    )


def judge(error: OSError, root: Path, *, first: bool) -> RefusedError | NotNowError:
    """Whether only these files stay, or everything has to wait"""
    if isinstance(error, FileExistsError):
        return RefusedError("taken")
    if error.errno in _FULL:
        return NotNowError("full")
    if error.errno == errno.EROFS or (error.errno in _DENIED and first):
        return NotNowError("read-only")
    if error.errno in _DENIED:
        return RefusedError("other")
    if error.errno in _BAD_NAME:
        return RefusedError("invalid")
    if isinstance(error, FileNotFoundError) and root.is_dir():
        return RefusedError("gone")
    return NotNowError("unreachable")


def is_safe(path: str) -> bool:
    """Whether a path stays in its area, on every system"""
    parts = path.split("/")
    return (
        all(part not in ("", ".", "..") for part in parts)
        and not any(char in path for char in "\\\0")
        and not PureWindowsPath(path).drive
    )


def _size(path: Path) -> int | None:
    try:
        return path.lstat().st_size
    except FileNotFoundError:
        return None


def _is_moved(
    connection: sqlite3.Connection, way: _Way, row: sqlite3.Row, old: Path, new: Path
) -> bool:
    if (size := _size(new)) is None or _size(old) is not None:
        return False
    known = connection.execute(
        """SELECT size FROM file WHERE sha256 = ?
            AND ((area = ? AND path = ?) OR (area = ? AND path = ?))""",
        (row["sha256"], way.area, row["path"], way.new_area, row["new_path"]),
    ).fetchone()
    return known is not None and known["size"] == size


def check_source(connection: sqlite3.Connection, area: str, row: sqlite3.Row, old: Path) -> None:
    """Only files that are still the ones that somebody saw in the app"""
    known = connection.execute(
        "SELECT size, mtime_ns FROM file WHERE area = ? AND path = ? AND sha256 = ?",
        (area, row["path"], row["sha256"]),
    ).fetchone()
    found = old.lstat()
    if known is None or (known["size"], known["mtime_ns"]) != (found.st_size, found.st_mtime_ns):
        raise RefusedError("changed")
    if any(path.is_symlink() for path in _down_to(old, row["path"])):
        raise RefusedError("invalid")


def _down_to(file: Path, path: str) -> Iterator[Path]:
    """The file and its folders within the area"""
    yield file
    yield from file.parents[: path.count("/")]


def make_folders(
    connection: sqlite3.Connection, root: Path, area: str, folder: PurePosixPath
) -> None:
    for part in [*reversed(folder.parents), folder]:
        path = root / part
        if path.is_symlink():
            raise RefusedError("invalid")  # It could lead out of the area.
        if path.is_dir():
            continue
        path.mkdir()  # FileExistsError if there is a file with this name
        connection.execute(
            "INSERT OR IGNORE INTO made_folder (area, path) VALUES (?, ?)", (area, str(part))
        )


def remove_made_folders(
    connection: sqlite3.Connection, root: Path, area: str, folder: PurePosixPath
) -> None:
    """Folders that were only made for sorting and are empty again, after an undo"""
    for part in (folder, *folder.parents):
        if not connection.execute(
            "SELECT 1 FROM made_folder WHERE area = ? AND path = ?", (area, str(part))
        ).fetchone():
            return
        try:
            (root / part).rmdir()  # fails if anything is in it
        except OSError:
            return
        connection.execute("DELETE FROM made_folder WHERE area = ? AND path = ?", (area, str(part)))


def check_space(root: Path, size: int) -> None:
    if shutil.disk_usage(root).free < size + _FREE_SPACE:
        raise NotNowError("full")


def write_copy(original: Path, part: Path, sha256: str) -> None:
    digest = hashlib.sha256()
    with part.open("xb") as writer:
        for chunk in _chunks(original):
            digest.update(chunk)
            writer.write(chunk)
        writer.flush()
        os.fsync(writer.fileno())
        if sys.platform == "linux":
            # Whoever reads it now gets it from the drive and not from memory.
            with suppress(OSError):
                os.posix_fadvise(writer.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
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


_AT_FDCWD = -100
_RENAME_NOREPLACE = 1


def rename(old: Path, new: Path) -> None:
    """Like os.rename, but fails on every system if there is already a file."""
    if os.name != "nt":  # Windows never replaces a file.
        with suppress(AttributeError):  # not Linux, or an old C library
            renameat2 = ctypes.CDLL(None, use_errno=True).renameat2
            result = renameat2(
                _AT_FDCWD, os.fsencode(old), _AT_FDCWD, os.fsencode(new), _RENAME_NOREPLACE
            )
            if result == 0:
                return
            code = ctypes.get_errno()
            if code not in (errno.EINVAL, errno.ENOSYS):
                raise OSError(code, os.strerror(code), str(old), None, str(new))
        # Not every file system can do this in one step. Only one run moves files at a time.
        if os.path.lexists(new):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(new))
    old.rename(new)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
