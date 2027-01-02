"""State and messages of the nightly run. The run writes them, the service only reads."""

import json
import logging
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from picstead.config import Area

FILE = "progress.json"
LOG = "run-log.jsonl"
LOCK = "run-lock.db"
RESTORE_TEST = "restore-test.json"
# In the folder for settings. The service writes it and the run reads it.
SORT_REQUESTS = "sorting.json"
TRASH_REQUESTS = "trash.json"
IMPORT_REQUESTS = "import.json"
FACE_EXAMPLES = "faces.json"
ENTRIES = "entries.json"
# In each folder with photos, see nightly/entries.py
ENTRIES_FILE = ".picstead.json"
# Before that, nobody can delete a photo in the trash for good.
TRASH_DAYS = 30
_LOG_BYTES = 1_000_000


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class RunLog(logging.Handler):
    """Keeps the messages and remembers which area they are about.

    They name files, and the names in a private area are only for its members.
    """

    def __init__(self, folder: Path, areas: Iterable[Area]) -> None:
        super().__init__(logging.INFO)
        self._file = folder / LOG
        # Messages of the system write a backslash twice.
        self._areas = [
            (text, area.id)
            for area in areas
            for text in {str(area.path), str(area.path).replace("\\", "\\\\")}
        ]

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage()
            if record.exc_info and record.exc_info[1]:
                text += f" ({type(record.exc_info[1]).__name__}: {record.exc_info[1]})"
            about = sorted({area for path, area in self._areas if path in text})
            entry = {
                "at": now(),
                "level": record.levelname.lower(),
                "text": text[:1000],
                "areas": about,
            }
            with self._file.open("a", encoding="utf-8") as file:
                file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            self.handleError(record)


def shorten_log(folder: Path) -> None:
    """Called before a run. One older file remains."""
    file = folder / LOG
    if file.exists() and file.stat().st_size > _LOG_BYTES:
        file.replace(folder / f"{LOG}.1")


def messages(folder: Path, most: int) -> list[dict[str, Any]]:
    """The newest first"""
    lines: list[str] = []
    for name in (LOG, f"{LOG}.1"):
        try:
            text = (folder / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines += reversed(text.splitlines())
        if len(lines) >= most:
            break
    found = []
    for line in lines[:most]:
        try:
            found.append(json.loads(line))
        except ValueError:
            continue  # cut off when the power failed
    return found


def restore_test(folder: Path) -> dict[str, Any] | None:
    """The latest check of restored files, see nightly/restore_test.py"""
    try:
        found: dict[str, Any] = json.loads((folder / RESTORE_TEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    # Decided here, so that it also applies to results of earlier versions.
    problems = ("different", "unreadable", "unknown", "missing")
    return {**found, "passed": found["same"] > 0 and not any(found[key] for key in problems)}


def is_running(folder: Path) -> bool:
    """A run holds a lock that vanishes with its process."""
    file = folder / LOCK
    if not file.exists():
        return False
    try:
        with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True, timeout=0)) as lock:
            lock.execute("SELECT * FROM sqlite_master").fetchall()
    except sqlite3.OperationalError as error:
        return "locked" in str(error)
    return False


def current(folder: Path) -> dict[str, Any] | None:
    """The step a run is at, or None while there is no run"""
    if not is_running(folder):
        return None
    try:
        state: dict[str, Any] = json.loads((folder / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    return state
