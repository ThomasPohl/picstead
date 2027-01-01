"""Notices when the last backup of the photos is too old.

Another program makes the backup. After each success it writes any file, and the time of that
file is all that counts here.
"""

import threading
import time
from datetime import UTC, datetime
from typing import Any

from picstead.config import Backup

_INTERVAL = 10 * 60  # seconds
_DAY = 86_400


class BackupWatch:
    def __init__(self, backup: Backup) -> None:
        self._backup = backup
        self._stop = threading.Event()
        # A storage that hangs must not stop the answers of the app, so this has its own thread.
        self._thread = threading.Thread(target=self._work, name="backup-watch", daemon=True)
        self._looked = False
        self._time: float | None = None

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _work(self) -> None:
        while True:
            self.look()
            if self._stop.wait(_INTERVAL):
                return

    def look(self) -> None:
        try:
            self._time = self._backup.file.stat().st_mtime
        except FileNotFoundError:
            self._time = None
        except OSError:
            pass  # The storage is off. The last known time gets old on its own.
        self._looked = True

    def state(self) -> dict[str, Any] | None:
        """None until the first look"""
        if not self._looked:
            return None
        if self._time is None:
            return {"at": None, "late": True}
        return {
            "at": datetime.fromtimestamp(self._time, UTC).isoformat(timespec="seconds"),
            "late": time.time() - self._time > self._backup.days * _DAY,
        }
