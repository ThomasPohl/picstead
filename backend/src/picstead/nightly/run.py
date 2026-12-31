"""The nightly run: read new files, keep photo numbers stable, publish a snapshot.

This version only reads the originals.
"""

import json
import logging
import secrets
import sqlite3
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from picstead.config import Area, Config
from picstead.database import transaction
from picstead.library import open_library, publish
from picstead.nightly import analyzer, dates
from picstead.nightly.analyzer import Facts
from picstead.nightly.identity import Known, match
from picstead.nightly.scan import Found, fingerprint, list_area
from picstead.nightly.worker import ImageWorker

log = logging.getLogger(__name__)

# Which statement about the time counts unless a person decides otherwise.
TAKEN_ORDER = ("exif", "filename", "folder", "file")

_MISSING_ALWAYS_FINE = 20
_MISSING_SHARE = 0.1


class RunError(Exception):
    """The run must not continue without a person looking at it."""


def run(config: Config, *, max_minutes: float | None = None, accept_missing: bool = False) -> str:
    """Index all areas and return the final state: ok, partial or failed."""
    deadline = time.monotonic() + max_minutes * 60 if max_minutes is not None else None
    with _only_run(config.library_dir):
        connection = open_library(config.library_dir)
        try:
            return _run(connection, config, deadline, accept_missing)
        finally:
            connection.close()


@contextmanager
def _only_run(folder: Path) -> Iterator[None]:
    """Hold an SQLite lock. Unlike a lock file, it vanishes if the process dies."""
    folder.mkdir(parents=True, exist_ok=True)
    lock = sqlite3.connect(folder / "run-lock.db", timeout=0, isolation_level=None)
    try:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            raise RunError("Another run is still active") from error
        yield
    finally:
        lock.close()


def _run(
    connection: sqlite3.Connection, config: Config, deadline: float | None, accept_missing: bool
) -> str:
    # We hold the lock, so an older run still marked as running was interrupted.
    connection.execute("UPDATE run SET state = 'failed' WHERE state = 'running'")
    run_id = connection.execute(
        "INSERT INTO run (started_at, state) VALUES (?, 'running')", (_now(),)
    ).lastrowid
    assert run_id is not None  # noqa: S101
    state = "ok"
    report: dict[str, dict[str, int | str]] = {}
    with ImageWorker(config.image_timeout_seconds) as worker:
        for area in config.areas:
            counts: Counter[str] = Counter()
            try:
                _index_area(connection, config, area, worker, counts, deadline, accept_missing)
                if counts["waiting"] and state == "ok":
                    state = "partial"
                report[area.id] = dict(counts)
            except (OSError, RunError) as error:
                # One unreachable area must not block the others.
                state = "failed"
                log.error("Area %s: %s", area.id, error)
                report[area.id] = {**counts, "error": type(error).__name__}
            log.info("Area %s: %s", area.id, dict(counts))

    connection.execute(
        "UPDATE run SET finished_at = ?, state = ?, report = ? WHERE id = ?",
        (_now(), state, json.dumps(report), run_id),
    )
    publish(connection, config.library_dir, run_id)
    return state


def _index_area(
    connection: sqlite3.Connection,
    config: Config,
    area: Area,
    worker: ImageWorker,
    counts: Counter[str],
    deadline: float | None,
    accept_missing: bool,
) -> None:
    listing = list_area(area.path)
    counts["others"] = listing.others.total()
    counts["unusable"] = listing.unusable
    known = {
        row["path"]: (row["size"], row["mtime_ns"], row["analyzer"])
        for row in connection.execute(
            "SELECT path, size, mtime_ns, analyzer FROM file WHERE area = ?", (area.id,)
        )
    }
    undecided: set[str] = set()
    now_ns = time.time_ns()
    for item in listing.found:
        if known.get(item.path) == (item.size, item.mtime_ns, analyzer.VERSION):
            continue
        out_of_time = deadline is not None and time.monotonic() >= deadline
        uploading = 0 <= now_ns - item.mtime_ns < config.settle_seconds * 1_000_000_000
        # Each file is saved at once, so an interrupted run continues where it stopped.
        if out_of_time or uploading or not _read_file(connection, area, item, worker):
            undecided.add(item.path)
        else:
            counts["read"] += 1
    counts["waiting"] = len(undecided)
    _update_photos(
        connection, area, {item.path for item in listing.found}, undecided, counts, accept_missing
    )


def _read_file(
    connection: sqlite3.Connection, area: Area, item: Found, worker: ImageWorker
) -> bool:
    """Read one file and store what it says. False if it has to wait for the next run."""
    path = area.path / item.path
    try:
        sha256 = fingerprint(path)
        facts = worker.analyze(path) if item.media == "image" else Facts()
        after = path.stat()
    except OSError as error:
        log.warning("Cannot read %s: %s", path, error.strerror)
        return False
    if (after.st_size, after.st_mtime_ns) != (item.size, item.mtime_ns):
        return False  # still being written
    if facts.error:
        log.warning("Damaged image %s: %s", path, facts.error)
    _store(connection, area, item, sha256, facts)
    return True


def _store(
    connection: sqlite3.Connection, area: Area, item: Found, sha256: str, facts: Facts
) -> None:
    relative = PurePosixPath(item.path)
    claims = dict(facts.claims)
    if value := dates.from_file_name(relative):
        claims["taken_at", "filename"] = value
    if value := dates.from_folder(relative):
        claims["taken_at", "folder"] = value
    modified = datetime.fromtimestamp(item.mtime_ns // 1_000_000_000, UTC).astimezone()
    claims["taken_at", "file"] = modified.replace(tzinfo=None).isoformat()
    source = next(name for name in TAKEN_ORDER if ("taken_at", name) in claims)

    with transaction(connection):
        connection.execute("DELETE FROM file WHERE area = ? AND path = ?", (area.id, item.path))
        connection.execute(
            """INSERT INTO file (area, path, size, mtime_ns, sha256, analyzer, media, width,
                height, taken_at, taken_source, latitude, longitude, camera, error)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                area.id,
                item.path,
                item.size,
                item.mtime_ns,
                sha256,
                analyzer.VERSION,
                item.media,
                facts.width,
                facts.height,
                claims["taken_at", source],
                source,
                facts.latitude,
                facts.longitude,
                claims.get(("camera", "exif")),
                facts.error,
            ),
        )
        connection.executemany(
            "INSERT INTO claim (area, path, field, source, value) VALUES (?, ?, ?, ?, ?)",
            [(area.id, item.path, *key, value) for key, value in claims.items()],
        )


def _update_photos(
    connection: sqlite3.Connection,
    area: Area,
    present: set[str],
    undecided: set[str],
    counts: Counter[str],
    accept_missing: bool,
) -> None:
    with transaction(connection):
        rows = connection.execute("SELECT path, sha256 FROM file WHERE area = ?", (area.id,))
        stored = {row["path"]: row["sha256"] for row in rows}
        connection.executemany(
            "DELETE FROM file WHERE area = ? AND path = ?",
            [(area.id, path) for path in stored.keys() - present],
        )
        files = {
            path: sha for path, sha in stored.items() if path in present and path not in undecided
        }
        photos = [
            Known(row["id"], row["path"], row["sha256"], row["missing_since"] is not None)
            for row in connection.execute("SELECT * FROM photo WHERE area = ?", (area.id,))
        ]
        found = match(photos, files, undecided)
        if undecided:
            # A photo without a file may just have moved to one that was not read yet.
            found.missing = []
        _check_missing(len(found.missing), sum(not p.missing for p in photos), accept_missing)

        now = _now()
        placed = [(photo, photo.path) for photo in found.unchanged if photo.missing]
        placed += [*found.moved, *((photo, photo.path) for photo in found.changed)]
        connection.executemany(
            "UPDATE photo SET path = ?, sha256 = ?, missing_since = NULL WHERE id = ?",
            [(path, files[path], photo.id) for photo, path in placed],
        )
        connection.executemany(
            "INSERT INTO photo (id, area, path, sha256, first_seen) VALUES (?, ?, ?, ?, ?)",
            # Random, so a rebuilt database can never assign an old number to another photo.
            [(secrets.token_hex(8), area.id, path, files[path], now) for path in found.added],
        )
        connection.executemany(
            "UPDATE photo SET missing_since = ? WHERE id = ?",
            [(now, photo.id) for photo in found.missing],
        )
    for name in ("added", "moved", "changed", "missing"):
        counts[name] = len(getattr(found, name))


def _check_missing(missing: int, total: int, accepted: bool) -> None:
    everything = missing > 0 and missing == total
    many = missing > max(_MISSING_ALWAYS_FINE, total * _MISSING_SHARE)
    if (everything or many) and not accepted:
        raise RunError(
            f"{missing} of {total} photos are gone. Check that the folder is connected. "
            "If this is intended, start the run once with --accept-missing."
        )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
