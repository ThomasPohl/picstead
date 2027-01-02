"""The nightly run: read new files, keep photo numbers stable, publish a snapshot.

Only moving.py, emptying.py, importing.py and entries.py change anything where the originals
are, and only where somebody allowed it.
"""

import json
import logging
import secrets
import sqlite3
import time
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from picstead.areas import with_current_areas
from picstead.config import Area, Config
from picstead.database import transaction
from picstead.library import open_library, publish
from picstead.nightly import (
    analyzer,
    apart,
    captions,
    contents,
    dates,
    emptying,
    entries,
    faces,
    import_check,
    importing,
    live,
    metadata,
    meters,
    moving,
    places,
    sharpness,
    stacks,
    told,
    versions,
    videos,
)
from picstead.nightly.analyzer import Facts
from picstead.nightly.handover import Handover
from picstead.nightly.identity import Known, match
from picstead.nightly.progress import progress
from picstead.nightly.scan import Found, fingerprint, list_area
from picstead.nightly.worker import ImageWorker
from picstead.previews import PreviewStore
from picstead.run_status import LOCK, RunLog, shorten_log

log = logging.getLogger(__name__)

# Which statement about the time counts unless a person decides otherwise. The date of the file
# is only kept as a hint: it changes with every copy.
TAKEN_ORDER = ("exif", "video", "filename", "container", told.SOURCE, "folder")

# Marks videos that nobody looked into yet.
_WITHOUT_FFMPEG = -analyzer.VERSION

_MISSING_ALWAYS_FINE = 20
_MISSING_SHARE = 0.1


class RunError(Exception):
    """The run must not continue without a person looking at it."""


def run(config: Config, *, max_minutes: float | None = None, accept_missing: bool = False) -> str:
    """Index all areas and return the final state: ok, partial or failed."""
    deadline = time.monotonic() + max_minutes * 60 if max_minutes is not None else None
    # The areas must not change in the middle of a run.
    config = with_current_areas(config)
    with _only_run(config.library_dir), _reported(config):
        connection = open_library(config.library_dir)
        try:
            return _run(connection, config, deadline, accept_missing)
        finally:
            connection.close()


@contextmanager
def _reported(config: Config) -> Iterator[None]:
    """Messages and progress for the page that shows them"""
    shorten_log(config.library_dir)
    handler = RunLog(config.library_dir, config.areas)
    main = logging.getLogger("picstead")
    level = main.level
    main.setLevel(logging.INFO)
    main.addHandler(handler)
    progress.open(config.library_dir)
    try:
        log.info("The run has started")
        yield
        log.info("The run has ended")
    except BaseException:
        log.exception("The run was cut short")
        raise
    finally:
        progress.close()
        main.removeHandler(handler)
        main.setLevel(level)


@contextmanager
def _only_run(folder: Path) -> Iterator[None]:
    """Hold an SQLite lock. Unlike a lock file, it vanishes if the process dies."""
    folder.mkdir(parents=True, exist_ok=True)
    # Waits a moment, because the service looks at the lock to see whether a run is active.
    lock = sqlite3.connect(folder / LOCK, timeout=2, isolation_level=None)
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
    moved_any = moving.move_all(connection, config)
    if emptying.empty_all(connection, config) or moved_any:
        # Reading the folders may take hours, and until then nobody could open moved photos.
        early = connection.execute(
            "INSERT INTO run (started_at, finished_at, state) VALUES (?, ?, 'partial')",
            (_now(), _now()),
        ).lastrowid
        assert early is not None  # noqa: S101
        publish(connection, config.library_dir, early)
    # The other half is for reading what was copied.
    half = (time.monotonic() + deadline) / 2 if deadline is not None else None
    importing.copy_all(connection, config, half)
    run_id = connection.execute(
        "INSERT INTO run (started_at, state) VALUES (?, 'running')", (_now(),)
    ).lastrowid
    assert run_id is not None  # noqa: S101
    previews = PreviewStore(config.library_dir)
    state = "ok"
    report: dict[str, dict[str, int | str]] = {}
    handed = Handover(config)
    folders: dict[str, set[str]] = {}
    with ImageWorker(config.image_timeout_seconds) as worker:
        for area in config.areas:
            counts: Counter[str] = Counter()
            started = time.monotonic()
            try:
                folders[area.id] = _index_area(
                    connection,
                    config,
                    area,
                    worker,
                    previews,
                    handed,
                    counts,
                    deadline,
                    accept_missing,
                )
                if counts["waiting"] and state == "ok":
                    state = "partial"
                report[area.id] = dict(counts)
            except (OSError, RunError) as error:
                # One unreachable area must not block the others.
                state = "failed"
                log.error("Area %s: %s", area.id, error)
                report[area.id] = {**counts, "error": type(error).__name__}
            seconds = time.monotonic() - started
            log.info("Area %s after %.0f s: %s", area.id, seconds, dict(counts))

    progress.step("sort")
    importing.verify(connection)
    _update_name_dates(connection)
    told.apply(connection, TAKEN_ORDER)
    places.look_up(connection)
    places.write_towns(config.library_dir)
    live.join(connection)
    progress.step("compare")
    stacks.build(connection, previews)
    versions.find_all(connection, previews, deadline)
    sharpness.measure_all(connection, previews, deadline)
    if not config.faces:
        faces.forget(connection, config.library_dir)
    if not config.contents:
        contents.forget(connection, config.library_dir)
    if not config.meters:
        meters.forget(connection)
    connection.execute(
        "UPDATE run SET finished_at = ?, state = ?, report = ? WHERE id = ?",
        (_now(), state, json.dumps(report), run_id),
    )
    publish(connection, config.library_dir, run_id)
    if state == "ok":
        needed = {row["sha256"] for row in connection.execute("SELECT sha256 FROM file")}
        removed = previews.remove_except(needed)
        log.info("Removed %s previews of deleted photos", removed)
    entries.write_all(connection, config, folders)
    # After publishing, because this may take long and new photos should not wait for it.
    with ImageWorker(config.image_timeout_seconds) as worker:
        metadata.read_all(connection, config, worker, handed, deadline)
    if import_check.check_all(connection, config, previews, deadline):
        _publish_again(connection, config, run_id)
    more_texts = captions.update(connection, config.library_dir)
    if config.faces or config.contents or more_texts:
        _use_models(connection, config, run_id, deadline)
    videos.take_over(connection, previews, handed)
    if videos.available() and not (config.helper and config.helper.only):
        videos.convert_all(connection, config, previews, deadline)
    return state


def _use_models(
    connection: sqlite3.Connection, config: Config, run_id: int, deadline: float | None
) -> None:
    """May take hours with many new photos, so the results are published on their own."""
    if config.faces:
        apart.call(faces.update, config, config.faces.minutes, deadline)
    if config.contents:
        apart.call(contents.update, config, config.contents.minutes, deadline)
    if config.meters:
        apart.call(meters.update, config, config.meters.minutes, deadline)
    _publish_again(connection, config, run_id)


def _publish_again(connection: sqlite3.Connection, config: Config, run_id: int) -> None:
    second = connection.execute(
        """INSERT INTO run (started_at, finished_at, state, report)
        SELECT finished_at, ?, state, report FROM run WHERE id = ?""",
        (_now(), run_id),
    ).lastrowid
    assert second is not None  # noqa: S101
    publish(connection, config.library_dir, second)


def _index_area(
    connection: sqlite3.Connection,
    config: Config,
    area: Area,
    worker: ImageWorker,
    previews: PreviewStore,
    handed: Handover,
    counts: Counter[str],
    deadline: float | None,
    accept_missing: bool,
) -> set[str]:
    """Returns all folders with files."""
    progress.step("list", area=area.id)
    listing = list_area(area.path)
    counts["others"] = listing.others.total()
    counts["unusable"] = listing.unusable
    known = {
        row["path"]: (row["size"], row["mtime_ns"], row["analyzer"])
        for row in connection.execute("SELECT * FROM file WHERE area = ?", (area.id,))
        # Lost previews are drawn again.
        if row["color"] is None or previews.exists(row["sha256"])
    }
    # Videos are read again once FFmpeg is installed.
    expected = {"image": {analyzer.VERSION}, "video": {analyzer.VERSION}}
    if not videos.available():
        expected["video"].add(_WITHOUT_FFMPEG)
    undecided: set[str] = set()
    now_ns = time.time_ns()
    progress.step("read", len(listing.found), area.id)
    for number, item in enumerate(listing.found):
        progress.done(number)
        size, mtime_ns, version = known.get(item.path, (None, None, None))
        if (size, mtime_ns) == (item.size, item.mtime_ns) and version in expected[item.media]:
            continue
        out_of_time = deadline is not None and time.monotonic() >= deadline
        uploading = 0 <= now_ns - item.mtime_ns < config.settle_seconds * 1_000_000_000
        # Each file is saved at once, so an interrupted run continues where it stopped.
        if (
            out_of_time
            or uploading
            or not _read_file(
                connection, area, item, worker, previews, handed, config.image_timeout_seconds
            )
        ):
            undecided.add(item.path)
        else:
            counts["read"] += 1
    counts["waiting"] = len(undecided)
    _update_photos(
        connection, area, {item.path for item in listing.found}, undecided, counts, accept_missing
    )
    return listing.folders


def _read_file(
    connection: sqlite3.Connection,
    area: Area,
    item: Found,
    worker: ImageWorker,
    previews: PreviewStore,
    handed: Handover,
    timeout: float,
) -> bool:
    """Read one file and store what it says. False if it has to wait for the next run."""
    path = area.path / item.path
    try:
        sha256 = fingerprint(path)
        facts = _known_facts(connection, sha256, previews)
        if facts is None and (bundle := handed.bundle(sha256)):
            facts = worker.bundle(bundle)
        if facts is None:
            if item.media == "image":
                facts = worker.analyze(path)
            elif videos.available():
                facts = videos.analyze(path, worker, timeout)
            else:
                facts = Facts()
        after = path.stat()
    except OSError as error:
        log.warning("Cannot read %s: %s", path, error.strerror)
        return False
    if (after.st_size, after.st_mtime_ns) != (item.size, item.mtime_ns):
        return False  # still being written
    if facts.error:
        log.warning("Damaged file %s: %s", path, facts.error)
    if facts.images:
        # Before the database entry, so that an entry with a color always has previews.
        previews.save(sha256, facts.images)
    _store(connection, area, item, sha256, facts)
    return True


def _known_facts(
    connection: sqlite3.Connection, sha256: str, previews: PreviewStore
) -> Facts | None:
    """Facts about the same content at another path. Makes moved folders cheap."""
    row = connection.execute(
        "SELECT * FROM file WHERE sha256 = ? AND analyzer = ? AND color IS NOT NULL LIMIT 1",
        (sha256, analyzer.VERSION),
    ).fetchone()
    if row is None or not previews.exists(sha256):
        return None
    claims = connection.execute(
        "SELECT * FROM claim WHERE area = ? AND path = ? "
        "AND source IN ('exif', 'gps', 'video', 'container')",
        (row["area"], row["path"]),
    )
    return Facts(
        width=row["width"],
        height=row["height"],
        claims={(claim["field"], claim["source"]): claim["value"] for claim in claims},
        latitude=row["latitude"],
        longitude=row["longitude"],
        color=row["color"],
        duration=row["duration"],
        playable=row["playable"],
    )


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
    source = next((name for name in TAKEN_ORDER if ("taken_at", name) in claims), None)
    examined = item.media == "image" or facts.playable is not None or facts.error
    version = analyzer.VERSION if examined else _WITHOUT_FFMPEG

    with transaction(connection):
        connection.execute("DELETE FROM file WHERE area = ? AND path = ?", (area.id, item.path))
        connection.execute(
            """INSERT INTO file (area, path, size, mtime_ns, sha256, analyzer, media, width,
                height, taken_at, taken_source, latitude, longitude, camera, error, color,
                duration, playable)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                area.id,
                item.path,
                item.size,
                item.mtime_ns,
                sha256,
                version,
                item.media,
                facts.width,
                facts.height,
                claims["taken_at", source] if source else None,
                source,
                facts.latitude,
                facts.longitude,
                claims.get(("camera", "exif")) or claims.get(("camera", "video")),
                facts.error,
                facts.color,
                facts.duration,
                facts.playable,
            ),
        )
        connection.executemany(
            "INSERT INTO claim (area, path, field, source, value) VALUES (?, ?, ?, ?, ?)",
            [(area.id, item.path, *key, value) for key, value in claims.items()],
        )


def _update_name_dates(connection: sqlite3.Connection) -> None:
    """Dates in names need no file access, so known files profit from better rules at once."""
    claims: defaultdict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for row in connection.execute("SELECT * FROM claim WHERE field = 'taken_at'"):
        claims[row["area"], row["path"]][row["source"]] = row["value"]
    changed = []
    for (area, path), known in claims.items():
        relative = PurePosixPath(path)
        named = {
            "filename": dates.from_file_name(relative),
            "folder": dates.from_folder(relative),
        }
        if any(known.get(source) != value for source, value in named.items()):
            merged = {**known, **named}
            changed.append((area, path, {name: value for name, value in merged.items() if value}))
    with transaction(connection):
        for area, path, times in changed:
            source = next((name for name in TAKEN_ORDER if name in times), None)
            connection.execute(
                "UPDATE file SET taken_at = ?, taken_source = ? WHERE area = ? AND path = ?",
                (times[source] if source else None, source, area, path),
            )
            connection.execute(
                """DELETE FROM claim WHERE area = ? AND path = ? AND field = 'taken_at'
                    AND source IN ('filename', 'folder')""",
                (area, path),
            )
            connection.executemany(
                "INSERT INTO claim (area, path, field, source, value)"
                " VALUES (?, ?, 'taken_at', ?, ?)",
                [
                    (area, path, name, times[name])
                    for name in ("filename", "folder")
                    if name in times
                ],
            )
    if changed:
        log.info("Read the dates in %s names again", len(changed))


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
