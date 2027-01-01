"""Keeps all metadata of the files, so that the app can show what Picstead does not use itself.

It has its own database: the library is copied with every run, and this part is large.
"""

import json
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from picstead.config import Config
from picstead.database import transaction
from picstead.metadata import DATABASE, SCHEMA, VERSION
from picstead.nightly import videos
from picstead.nightly.handover import Handover
from picstead.nightly.progress import progress
from picstead.nightly.worker import ImageWorker

log = logging.getLogger(__name__)

_BATCH = 100
# The rest follows in the next nights.
_MOST_SECONDS = 60 * 60


def read_all(
    connection: sqlite3.Connection,
    config: Config,
    worker: ImageWorker,
    handed: Handover,
    deadline: float | None,
) -> None:
    """Read what is new. Contents that no file has anymore are forgotten."""
    end = time.monotonic() + _MOST_SECONDS
    if deadline is not None:
        end = min(end, deadline)
    folders = {area.id: area.path for area in config.areas}
    files = {row["sha256"]: row for row in connection.execute("SELECT * FROM file")}
    with closing(_open(config.library_dir / DATABASE)) as store:
        known = {
            row["sha256"]: row["version"]
            for row in store.execute("SELECT sha256, version FROM metadata")
        }
        with transaction(store):
            store.executemany(
                "DELETE FROM metadata WHERE sha256 = ?",
                [(sha256,) for sha256 in known if sha256 not in files],
            )
        wanted = [
            row
            for sha256, row in files.items()
            if known.get(sha256) != VERSION
            and row["area"] in folders
            and (row["media"] == "image" or videos.available())
        ]
        batch: list[tuple[str, int, str]] = []
        unreachable: set[str] = set()
        progress.step("metadata", len(wanted))
        for done, row in enumerate(wanted):
            progress.done(done)
            if time.monotonic() >= end:
                log.info("All metadata of %s files is still unknown", len(wanted) - done)
                break
            if row["area"] in unreachable:
                continue
            if (found := handed.metadata(row["sha256"], VERSION)) is not None:
                batch.append((row["sha256"], VERSION, json.dumps(found, ensure_ascii=False)))
                if len(batch) >= _BATCH:
                    _save(store, batch)
                continue
            path = folders[row["area"]] / row["path"]
            try:
                status = path.stat()
            except FileNotFoundError:
                continue  # The next run notices.
            except OSError as error:
                log.warning("Cannot read %s: %s", path, error.strerror)
                unreachable.add(row["area"])
                continue
            if (status.st_size, status.st_mtime_ns) != (row["size"], row["mtime_ns"]):
                continue
            if row["media"] == "image":
                entries = worker.details(path)
            else:
                entries = videos.tags(path, config.image_timeout_seconds)
            batch.append((row["sha256"], VERSION, json.dumps(entries, ensure_ascii=False)))
            if len(batch) >= _BATCH:
                _save(store, batch)
        _save(store, batch)


def _open(path: Path) -> sqlite3.Connection:
    # Without a write-ahead log, which the service could not read: it may not write here.
    store = sqlite3.connect(path, timeout=10, isolation_level=None)
    store.row_factory = sqlite3.Row
    store.execute(SCHEMA)
    return store


def _save(store: sqlite3.Connection, batch: list[tuple[str, int, str]]) -> None:
    with transaction(store):
        store.executemany("INSERT OR REPLACE INTO metadata VALUES (?, ?, ?)", batch)
    batch.clear()
