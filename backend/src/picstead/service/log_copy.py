"""Keeps a copy of everything entered by hand on another device.

Index and previews can be made again from the photos, favorites and albums cannot. The
copy is a complete database, one file for each day with changes. So an error does not
reach the older ones.
"""

import logging
import os
import re
import shutil
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from picstead.service.changes import DATABASE

log = logging.getLogger(__name__)

KEEP = 30
_INTERVAL = 60  # seconds
_AFTER_FAILURE = 10 * 60  # a storage that is off answers slowly
_NAME = re.compile(r"changes-\d{4}-\d\d-\d\d\.db")

_LOGS = (
    "change",
    "album_change",
    "taken_change",
    "tag_change",
    "face_change",
    "by_change",
    "owner_change",
    "place_change",
    "trip_change",
    "theme_change",
    "area_change",
    "reading_change",
    "caption_change",
)


class LogCopy:
    def __init__(self, service_dir: Path, target: Path) -> None:
        self._source = service_dir / DATABASE
        self._draft = service_dir / "changes-copy.db"
        self._target = target
        self._copied: int | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._work, name="log-copy", daemon=True)
        # When the last copy was complete. Everything entered until then is safe.
        self.finished_at: str | None = None
        self.failed = False

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _work(self) -> None:
        while True:
            self.update()
            if self._stop.wait(_AFTER_FAILURE if self.failed else _INTERVAL):
                return

    def update(self) -> None:
        """Copy if something changed since the last time."""
        try:
            with closing(sqlite3.connect(self._source, timeout=10)) as connection:
                state = _state(connection)
                if state != self._copied and state != 0:
                    self._copy(connection)
            self._copied = state
        except (OSError, sqlite3.Error) as error:
            if not self.failed:
                log.warning("Cannot copy the change log to %s: %s", self._target, error)
            self.failed = True
            return
        if self.failed:
            log.info("The change log can be copied again")
        self.failed = False
        if state != 0:
            self.finished_at = datetime.now(UTC).isoformat(timespec="seconds")

    def _copy(self, connection: sqlite3.Connection) -> None:
        # A database must not be written over the network, so only the finished file goes there.
        self._draft.unlink(missing_ok=True)
        try:
            connection.execute("VACUUM INTO ?", (str(self._draft),))
            target = self._target / f"changes-{datetime.now():%Y-%m-%d}.db"
            unfinished = target.with_suffix(".new")
            with self._draft.open("rb") as source, unfinished.open("wb") as copy:
                shutil.copyfileobj(source, copy)
                copy.flush()
                os.fsync(copy.fileno())
            unfinished.replace(target)
        finally:
            self._draft.unlink(missing_ok=True)
        copies = sorted(path for path in self._target.iterdir() if _NAME.fullmatch(path.name))
        for old in copies[:-KEEP]:
            old.unlink()


def _state(connection: sqlite3.Connection) -> int:
    """Grows with every change."""
    return sum(
        connection.execute(f"SELECT coalesce(max(number), 0) FROM {log}").fetchone()[0]  # noqa: S608
        for log in _LOGS
    )
