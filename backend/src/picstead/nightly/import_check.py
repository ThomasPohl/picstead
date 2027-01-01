"""Finds out what an export from a cloud would add to an area. Only reads the export.

[import] of the configuration names a folder. In it, each area has a folder named like its id,
and in that one each folder is an export: import/gemeinsam/google/Takeout/...

Reading the files takes long, so what was found is kept in a database of its own. The results
are made anew whenever the library or the export has changed.
"""

import hashlib
import json
import logging
import os
import sqlite3
import time
from collections import defaultdict
from collections.abc import Collection, Sequence
from contextlib import closing
from functools import partial
from itertools import count
from pathlib import Path, PurePosixPath
from typing import Any

from PIL import Image

from picstead.config import Area, Config
from picstead.database import open_database, transaction
from picstead.nightly import live, takeout, videos
from picstead.nightly.import_preview import Picture, library_pictures, pixels
from picstead.nightly.progress import progress
from picstead.nightly.scan import VIDEOS, Listing, fingerprint, list_area
from picstead.nightly.stacks import look
from picstead.nightly.versions import EDGE, MAX_BITS, may_match, shrink
from picstead.nightly.worker import ImageWorker
from picstead.previews import PreviewStore

log = logging.getLogger(__name__)

DATABASE = "import.db"
# The folder in the area that everything goes to
INBOX = "Import"
# Results that an import copies
WANTED = ("new", "better")
_ARCHIVES = (".zip", ".tgz", ".gz", ".tar")
_NO_PHOTOS = (".json", ".csv", ".html", ".txt", ".pdf", ".ini", ".db")
_MIGRATIONS = (
    """
    CREATE TABLE picture (
        area TEXT NOT NULL,
        export TEXT NOT NULL,
        path TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        media TEXT NOT NULL,
        readable INTEGER NOT NULL,
        width INTEGER,
        height INTEGER,
        taken_at TEXT,
        look TEXT,
        shrunk BLOB,
        -- Of videos that could belong to a Live Photo
        duration REAL,
        PRIMARY KEY (area, export, path)
    ) WITHOUT ROWID
    """,
)


def check_all(
    connection: sqlite3.Connection,
    config: Config,
    previews: PreviewStore,
    deadline: float | None,
) -> bool:
    """Returns whether any result is different now."""
    before = _digests(connection)
    if config.imports is None and not before:
        return False
    found: set[tuple[str, str]] = set()
    unknown: set[str] = set()
    with closing(open_database(config.library_dir / DATABASE, _MIGRATIONS)) as store:
        for area in config.areas:
            if config.imports is None or area.id not in config.imports.areas:
                continue
            folder = config.imports.folder / area.id
            try:
                names = _exports(folder)
            except OSError:
                log.info("There is no folder with exports for area %s", area.id)
                unknown.add(area.id)
                continue
            for name in names:
                found.add((area.id, name))
                if _is_waiting(connection, area.id, name):
                    continue
                try:
                    _check(connection, store, config, area, folder / name, previews, deadline)
                except OSError as error:
                    log.warning("Cannot read an export for %s: %s", area.id, error.strerror)
        for area_id, name, *_ in before:
            if area_id not in unknown and (area_id, name) not in found:
                _forget(connection, store, area_id, name)
    return _digests(connection) != before


def _digests(connection: sqlite3.Connection) -> list[tuple[Any, ...]]:
    rows = connection.execute(
        "SELECT area, name, total, checked, packed, unknown, digest, state FROM import_export"
    )
    return [tuple(row) for row in rows]


def _exports(folder: Path) -> list[str]:
    with os.scandir(folder) as entries:
        names = [
            entry.name
            for entry in entries
            if entry.is_dir(follow_symlinks=False) and not entry.name.startswith((".", "@", "#"))
        ]
    return sorted(name for name in names if name.isprintable())


def _is_waiting(connection: sqlite3.Connection, area: str, name: str) -> bool:
    """Nothing may change what somebody confirmed."""
    row = connection.execute(
        "SELECT 1 FROM import_request WHERE area = ? AND export = ? AND finished_at IS NULL",
        (area, name),
    ).fetchone()
    return row is not None


def _forget(
    connection: sqlite3.Connection, store: sqlite3.Connection, area: str, name: str
) -> None:
    store.execute("DELETE FROM picture WHERE area = ? AND export = ?", (area, name))
    if _is_waiting(connection, area, name):
        return
    with transaction(connection):
        connection.execute("DELETE FROM import_file WHERE area = ? AND export = ?", (area, name))
        connection.execute("DELETE FROM import_export WHERE area = ? AND name = ?", (area, name))


def _check(
    connection: sqlite3.Connection,
    store: sqlite3.Connection,
    config: Config,
    area: Area,
    folder: Path,
    previews: PreviewStore,
    deadline: float | None,
) -> None:
    key = (area.id, folder.name)
    listing = list_area(folder)
    paths = {item.path for item in listing.found}
    with transaction(store):
        for row in store.execute(
            "SELECT path FROM picture WHERE area = ? AND export = ?", key
        ).fetchall():
            if row["path"] not in paths:
                store.execute(
                    "DELETE FROM picture WHERE area = ? AND export = ? AND path = ?",
                    (*key, row["path"]),
                )
    unknown = {
        end or "?": number
        for end, number in listing.others.items()
        if end not in _ARCHIVES and end not in _NO_PHOTOS
    }
    areas = _comparable(config, area)
    checked = _read(connection, store, config, area, folder, listing, areas, deadline)
    connection.execute(
        """INSERT INTO import_export (area, name, total, checked, packed, unknown)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (area, name) DO UPDATE SET total = excluded.total, checked = excluded.checked,
            packed = excluded.packed, unknown = excluded.unknown""",
        (
            *(*key, len(listing.found), checked),
            sum(listing.others[end] for end in _ARCHIVES),
            json.dumps({end: unknown[end] for end in sorted(unknown)}),
        ),
    )
    if checked < len(listing.found):
        # Which version of a photo is the best one is only certain at the end.
        with transaction(connection):
            _clear(connection, key)
            connection.execute(
                "UPDATE import_export SET digest = '', state = '' WHERE area = ? AND name = ?", key
            )
        return
    _decide(connection, store, area.id, folder.name, areas, previews)


def _comparable(config: Config, area: Area) -> set[str]:
    """Areas that everybody in this one may see. Others must not show through the results."""
    return {one.id for one in config.areas if one.id == area.id or area.members <= one.members}


def _clear(connection: sqlite3.Connection, key: tuple[str, str]) -> None:
    connection.execute(
        "DELETE FROM import_file WHERE area = ? AND export = ? AND state = 'checked'", key
    )


def _read(
    connection: sqlite3.Connection,
    store: sqlite3.Connection,
    config: Config,
    area: Area,
    folder: Path,
    listing: Listing,
    areas: set[str],
    deadline: float | None,
) -> int:
    """Looks into files that are new in the export. Returns how many are done."""
    known = {
        row["path"]: (row["size"], row["mtime_ns"], row["sha256"])
        for row in store.execute(
            "SELECT * FROM picture WHERE area = ? AND export = ?", (area.id, folder.name)
        )
    }
    told = {
        row["sha256"]
        for row in connection.execute("SELECT sha256 FROM told WHERE area = ?", (area.id,))
    }
    there = _contents(connection, areas)
    sidecars = takeout.Sidecars(folder)
    images = {_stem(item.path) for item in listing.found if item.media == "image"}
    with_ffmpeg = videos.available()
    progress.step("import-check", len(listing.found), area.id)
    done = 0
    with ImageWorker(config.image_timeout_seconds) as worker:
        for number, item in enumerate(listing.found):
            progress.done(number)
            path = folder / item.path
            size, mtime_ns, sha256 = known.get(item.path, (None, None, None))
            if (size, mtime_ns) != (item.size, item.mtime_ns):
                if deadline is not None and time.monotonic() >= deadline:
                    continue
                facts: dict[str, Any] = {"readable": True}
                try:
                    sha256 = fingerprint(path)
                except OSError as error:
                    if not folder.is_dir():
                        raise
                    log.warning("Cannot read a file of an export: %s", error.strerror)
                    # One bad file must not hold up the others. The next run tries it again.
                    store.execute(
                        """INSERT OR REPLACE INTO picture
                            (area, export, path, size, mtime_ns, sha256, media, readable)
                        VALUES (?, ?, ?, ?, -1, '', ?, 0)""",
                        (area.id, folder.name, item.path, item.size, item.media),
                    )
                    done += 1
                    continue
                # Nobody needs to look into a file that is already there.
                if sha256 not in there:
                    if item.media == "image":
                        facts = _look_at(worker, path)
                    elif with_ffmpeg and _stem(item.path) in images:
                        facts["duration"] = videos.duration(path, config.image_timeout_seconds)
                store.execute(
                    """INSERT OR REPLACE INTO picture (area, export, path, size, mtime_ns, sha256,
                        media, readable, width, height, taken_at, look, shrunk, duration)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        *(area.id, folder.name, item.path, item.size, item.mtime_ns, sha256),
                        item.media,
                        *(
                            facts.get(name)
                            for name in (
                                *("readable", "width", "height", "taken_at"),
                                *("look", "shrunk", "duration"),
                            )
                        ),
                    ),
                )
            done += 1
            if sha256 not in told and (words := sidecars.find(item.path)):
                told.add(str(sha256))
                latitude, longitude = words.position or (None, None)
                connection.execute(
                    "INSERT OR REPLACE INTO told VALUES (?, ?, ?, ?, ?)",
                    (area.id, sha256, words.taken_at, latitude, longitude),
                )
    return done


def _look_at(worker: ImageWorker, path: Path) -> dict[str, Any]:
    facts = worker.analyze(path)
    if facts.images is None or not facts.width or not facts.height:
        return {"readable": False}
    return {
        "readable": True,
        "width": facts.width,
        "height": facts.height,
        "taken_at": facts.claims.get(("taken_at", "exif")),
        "look": look(facts.images.tile),
        "shrunk": shrink(facts.images.tile).tobytes(),
    }


def _stem(path: str) -> str:
    """The same for the picture and the video of a Live Photo"""
    place = PurePosixPath(path)
    name = str(place.with_suffix("")).casefold()
    return name.removesuffix(live.VIDEO_ENDING) if place.suffix.lower() in VIDEOS else name


def _contents(connection: sqlite3.Connection, areas: Collection[str]) -> set[str]:
    rows = connection.execute("SELECT area, sha256 FROM photo WHERE missing_since IS NULL")
    return {row["sha256"] for row in rows if row["area"] in areas}


class _Deleted:
    """Photos that somebody has deleted for good"""

    def __init__(self, connection: sqlite3.Connection, areas: Collection[str]) -> None:
        self.contents = {
            row["sha256"]
            for row in connection.execute(
                """SELECT area, sha256 FROM trash_file
                JOIN trash_request ON trash_request.id = trash_file.request WHERE state = 'done'"""
            )
            if row["area"] in areas
        }
        self._looks: defaultdict[str, list[sqlite3.Row]] = defaultdict(list)
        for row in connection.execute("SELECT * FROM deleted_look"):
            if row["area"] in areas:
                self._looks[row["taken_at"]].append(row)

    def has(self, photo: sqlite3.Row) -> bool:
        """Also smaller versions. Without the picture itself, the time has to be the same."""
        if photo["sha256"] in self.contents:
            return True
        return bool(photo["taken_at"]) and any(
            (int(photo["look"], 16) ^ int(other["look"], 16)).bit_count() <= MAX_BITS
            and may_match(photo, other)
            for other in self._looks.get(photo["taken_at"], ())
        )


def _decide(
    connection: sqlite3.Connection,
    store: sqlite3.Connection,
    area: str,
    export: str,
    areas: set[str],
    previews: PreviewStore,
) -> None:
    rows = store.execute(
        """SELECT path, size, mtime_ns, sha256, media, readable, width, height, taken_at, look,
            duration
        FROM picture WHERE area = ? AND export = ?""",
        (area, export),
    ).fetchall()
    state = _state(connection, rows, areas)
    known = connection.execute(
        "SELECT state FROM import_export WHERE area = ? AND name = ?", (area, export)
    ).fetchone()
    if known["state"] == state:
        return
    there = _contents(connection, areas)
    deleted = _Deleted(connection, areas)
    pictures = library_pictures(connection, areas, previews)
    taken = {
        row["path"]
        for row in connection.execute(
            "SELECT path FROM import_file WHERE area = ? AND export = ? AND state != 'checked'",
            (area, export),
        )
    }
    results: dict[str, tuple[str, str | None]] = {}
    # For each content or picture, the file that would be copied
    best: dict[str, str] = {}
    images: dict[str, str] = {}
    for row in sorted(rows, key=_preference):
        path, sha256 = row["path"], row["sha256"]
        same_as: str | None = None
        if row["media"] == "image":
            images[_stem(path)] = path
        if sha256 in there:
            result = "known"
        elif sha256 in best:
            result, same_as = "repeated", best[sha256]
        elif not row["readable"]:
            result = "unreadable"
        elif row["look"] is None:
            result = "deleted" if sha256 in deleted.contents else "new"
        elif deleted.has(row):
            result = "deleted"
        else:
            facts = {name: row[name] for name in ("sha256", "width", "height", "taken_at")}
            bits = int(row["look"], 16)
            # Read one by one, because together they would fill the memory of a small computer.
            shrunk = partial(_shrunk, store, area, export, path)
            same = pictures.find(bits, facts, Image.frombytes("L", (EDGE, EDGE), shrunk()))
            if same is None:
                result = "new"
            elif same.shrunk is not None:
                result, same_as = "repeated", same.name
            else:
                result = "better" if pixels(facts) > pixels(same.facts) else "version"
                same_as = same.facts["sha256"]
            if result in WANTED:
                pictures.add(Picture(path, bits, facts, shrunk))
        if result in WANTED:
            best[sha256] = path
        results[path] = (result, same_as)
    targets = _targets(export, rows, results, images)
    wanted = [row for row in rows if results[row["path"]][0] in WANTED and row["path"] not in taken]
    digest = hashlib.sha256(
        json.dumps([(row["path"], row["sha256"]) for row in wanted]).encode()
    ).hexdigest()[:16]
    with transaction(connection):
        _clear(connection, (area, export))
        connection.executemany(
            """INSERT INTO import_file
                (area, export, path, size, mtime_ns, sha256, result, same_as, target, state)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'checked')""",
            [
                (
                    *(area, export, row["path"], row["size"], row["mtime_ns"], row["sha256"]),
                    results[row["path"]][0],
                    results[row["path"]][1] if results[row["path"]][0] == "better" else None,
                    targets.get(row["path"]),
                )
                for row in rows
                if row["path"] not in taken
            ],
        )
        connection.execute(
            "UPDATE import_export SET digest = ?, state = ? WHERE area = ? AND name = ?",
            (digest if wanted else "", state, area, export),
        )
    log.info("An export for area %s has %s new files", area, len(wanted))


def _shrunk(store: sqlite3.Connection, area: str, export: str, path: str) -> bytes:
    row = store.execute(
        "SELECT shrunk FROM picture WHERE area = ? AND export = ? AND path = ?",
        (area, export, path),
    ).fetchone()
    return bytes(row["shrunk"])


def _state(connection: sqlite3.Connection, rows: Sequence[sqlite3.Row], areas: set[str]) -> str:
    """Changes with everything that the results depend on"""
    digest = hashlib.sha256(json.dumps(sorted(areas)).encode())
    for row in rows:
        digest.update(f"{row['path']}\0{row['sha256']}\0".encode())
    for query in (
        "SELECT area, count(*), max(first_seen), count(missing_since) FROM photo GROUP BY area",
        "SELECT area, sum(size) FROM file GROUP BY area",
        "SELECT count(*) FROM import_file WHERE state != 'checked'",
        "SELECT count(*) FROM deleted_look",
    ):
        found = [tuple(row) for row in connection.execute(query)]
        digest.update(json.dumps(found).encode())
    return digest.hexdigest()[:16]


def _preference(row: sqlite3.Row) -> tuple[Any, ...]:
    """The best version first. Of equal ones, that in an album and with the plain name."""
    path = row["path"]
    return (
        -(row["width"] or 0) * (row["height"] or 0),
        takeout.is_year(path),
        len(PurePosixPath(path).name),
        path,
    )


def _targets(
    export: str,
    rows: Sequence[sqlite3.Row],
    results: dict[str, tuple[str, str | None]],
    images: dict[str, str],
) -> dict[str, str]:
    """Where new files would go. Changes the results of videos that belong to a Live Photo."""
    targets: dict[str, str] = {}
    used: set[str] = set()
    owners: dict[str, str] = {}
    numbers: dict[str, int] = {}
    for row in rows:
        path = PurePosixPath(row["path"])
        if results[row["path"]][0] not in WANTED:
            continue
        # Two albums may become the same folder. The files of a Live Photo share their number.
        photo = _stem(row["path"])
        folder = PurePosixPath(INBOX, export, *takeout.album_folders(row["path"]))
        for number in count(numbers.get(photo, 1)):
            end = f"_{number}" if number > 1 else ""
            target = str(folder / f"{path.stem}{end}{path.suffix}")
            owner = owners.setdefault(_stem(target), photo)
            if owner == photo and target.casefold() not in used:
                used.add(target.casefold())
                numbers[photo] = number
                targets[row["path"]] = target
                break
    for row in rows:
        path = row["path"]
        picture = images.get(_stem(path))
        if row["media"] != "video" or path not in targets or picture is None:
            continue
        if row["duration"] is None or row["duration"] > live.LONGEST:
            continue
        result, same_as = results[picture]
        if result == "repeated" and same_as in targets:
            # Only the picture from another folder is copied, so the video has to go there.
            place = PurePosixPath(targets[same_as])
            targets[path] = str(place.with_suffix(PurePosixPath(path).suffix))
        elif result in ("known", "version", "deleted"):
            results[path] = ("companion", None)
            del targets[path]
    return targets
