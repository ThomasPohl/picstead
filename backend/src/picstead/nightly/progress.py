"""What the run is doing right now, for the page that shows it. See run_status.py."""

import json
import time
from pathlib import Path
from typing import Any

from picstead.run_status import FILE, now

# Often enough to watch, rare enough to spare the memory card
_SECONDS = 5


class Progress:
    """Steps report here from wherever they are. Without `open`, nothing is written."""

    def __init__(self) -> None:
        self._file: Path | None = None
        self._state: dict[str, Any] = {}
        self._written = 0.0

    def open(self, folder: Path) -> None:
        self._file = folder / FILE
        self._state = {}

    def close(self) -> None:
        self._file = None

    def step(self, name: str, total: int = 0, area: str | None = None) -> None:
        self._state = {"step": name, "area": area, "done": 0, "total": total, "since": now()}
        self._write()

    def done(self, number: int) -> None:
        self._state["done"] = number
        if time.monotonic() - self._written >= _SECONDS:
            self._write()

    def _write(self) -> None:
        self._written = time.monotonic()
        if self._file is None:
            return
        draft = self._file.with_suffix(".new")
        try:
            draft.write_text(json.dumps(self._state), encoding="utf-8")
            draft.replace(self._file)
        except OSError:
            # Somebody is reading it, or the disk is full. Other steps notice that better.
            return


progress = Progress()
