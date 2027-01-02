"""Puts a copy of the change log back in place, see log_copy.py.

If the index was lost as well, the nightly run has given new numbers to all photos. The
log names path and fingerprint of every photo, so the numbers can be replaced.
"""

import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from contextlib import closing
from datetime import datetime
from pathlib import Path

from picstead.config import Config
from picstead.database import transaction
from picstead.library import open_snapshot
from picstead.service.changes import DATABASE, open_changes

_DRAFT = "restore"
# In these tables, the column "photo" holds the number of a photo.
_TABLES = (
    "change",
    "edit",
    "album_change",
    "own_album_photo",
    "taken_change",
    "taken",
    "tag_change",
    "photo_tag",
    "face_change",
    "face_label",
    "by_change",
    "photo_by",
    "place_change",
    "photo_place",
    "area_change",
    "photo_area",
    "reading_change",
    "photo_reading",
    "caption_change",
    "photo_caption",
    "sort_move",
    "empty_file",
)


class RestoreError(Exception):
    """Nothing was restored."""


def restore(config: Config, copy: Path) -> tuple[int, int]:
    """Number of photos with entries, and how many of them are not in the index."""
    folder = config.service_dir / _DRAFT
    folder.mkdir(parents=True, exist_ok=True)
    draft = folder / DATABASE
    try:
        _remove(draft)
        with (
            closing(sqlite3.connect(f"{copy.resolve().as_uri()}?mode=ro", uri=True)) as source,
            closing(sqlite3.connect(draft)) as target,
        ):
            source.backup(target)
        with closing(open_changes(folder)) as log:
            with open_snapshot(config.library_dir) as snapshot:
                if snapshot is None:
                    raise RestoreError("There is no index yet. Finish a run first.")
                known, unknown = _renumber(log, snapshot)
            # Everything has to be in the one file that is moved.
            log.execute("PRAGMA journal_mode = DELETE")
        current = config.service_dir / DATABASE
        # Moved as it is, because it may be damaged.
        kept = f"changes-replaced-{datetime.now():%Y%m%d-%H%M%S}.db"
        for ending in ("", "-wal", "-shm"):
            old = current.with_name(DATABASE + ending)
            if old.exists():
                old.replace(current.with_name(kept + ending))
        draft.replace(current)
    except (OSError, sqlite3.Error) as error:
        raise RestoreError(f"Cannot restore {copy}: {error}") from error
    finally:
        _remove(draft)
        folder.rmdir()
    return known + unknown, unknown


def _remove(database: Path) -> None:
    for ending in ("", "-wal", "-shm", "-journal"):
        database.with_name(database.name + ending).unlink(missing_ok=True)


def _renumber(log: sqlite3.Connection, snapshot: sqlite3.Connection) -> tuple[int, int]:
    present = {row["id"] for row in snapshot.execute("SELECT id FROM photo")}
    # The latest entry knows best where a photo was.
    entries = {
        row["photo"]: (row["area"], row["path"], row["sha256"])
        for row in log.execute(
            """SELECT photo, area, path, sha256, made_at FROM change
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM album_change WHERE photo IS NOT NULL
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM taken_change
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM tag_change
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM face_change
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM by_change
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM place_change
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM area_change
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM reading_change
            UNION ALL
            SELECT photo, area, path, sha256, made_at FROM caption_change
            ORDER BY made_at"""
        )
    }
    lost = {photo: entry for photo, entry in entries.items() if photo not in present}
    free: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for row in snapshot.execute("SELECT * FROM photo WHERE missing_since IS NULL ORDER BY path"):
        if row["id"] not in entries:
            free[row["area"], row["sha256"]][row["path"]] = row["id"]

    found: dict[str, str] = {}
    # First all that are still in place, so that no moved duplicate takes their number.
    for photo, (area, path, sha256) in lost.items():
        if number := free[area, sha256].pop(path, None):
            found[photo] = number
    for photo, (area, _, sha256) in lost.items():
        if photo not in found and free[area, sha256]:
            found[photo] = free[area, sha256].pop(next(iter(free[area, sha256])))
    # The run may have moved the file to another area since.
    for row in log.execute(
        """SELECT photo, new_area, sha256 FROM sort_move JOIN sort_change ON id = request
        WHERE new_area != area ORDER BY sort_change.number DESC"""
    ):
        others = free[row["new_area"], row["sha256"]]
        if row["photo"] in lost and row["photo"] not in found and others:
            found[row["photo"]] = others.pop(next(iter(others)))
    with transaction(log):
        _replace(log, found.items())
        # Made anew with the new numbers
        log.execute("DELETE FROM near_place")
        log.execute("DELETE FROM near_state")
        log.execute("DELETE FROM ruled_date")
        log.execute("DELETE FROM ruled_state")
        # If files came back from a backup, an old request must not delete them again.
        log.execute("UPDATE empty_change SET withdrawn = 1")
        log.execute("UPDATE import_change SET withdrawn = 1")
        # The files next to the photos may know more than the copy. They stay until somebody has
        # read them back.
        log.execute("DELETE FROM origin")
        log.execute("INSERT INTO origin (id, own) VALUES (lower(hex(randomblob(16))), 1)")
    return len(entries) - len(lost) + len(found), len(lost) - len(found)


def _replace(log: sqlite3.Connection, numbers: Iterable[tuple[str, str]]) -> None:
    log.execute("CREATE TEMP TABLE number (old TEXT PRIMARY KEY, new TEXT NOT NULL)")
    log.executemany("INSERT INTO number VALUES (?, ?)", numbers)
    for table in _TABLES:
        log.execute(
            f"""UPDATE {table} SET photo = (SELECT new FROM number WHERE old = photo)
            WHERE photo IN (SELECT old FROM number)"""  # noqa: S608
        )
    log.execute("DROP TABLE number")
