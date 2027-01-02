"""Leaves the newest meter readings for `picstead publish`, see publish.py."""

import json
import logging
import re
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path

from picstead import publish
from picstead.config import Config, Mqtt
from picstead.library import open_snapshot
from picstead.service import changes, meters

log = logging.getLogger(__name__)

_INTERVAL = 60  # seconds


def newest(snapshot: sqlite3.Connection, areas: Sequence[str], topic: str) -> dict[str, str]:
    """Value and date of each meter, by topic.

    Uncertain readings wait until somebody has confirmed them, and so do those that do not fit
    to the others.
    """
    found = {}
    for series in meters.find(snapshot, areas)["series"]:
        good = [
            reading
            for reading in series["readings"]
            if reading["fits"] and (reading["sure"] or reading["hand"])
        ]
        if good:
            names = (series["kind"], series["meter"] or "unknown", series["register"])
            path = "/".join([topic, *(_part(name) for name in names if name)])
            found[f"{path}/value"] = good[-1]["value"]
            found[f"{path}/date"] = good[-1]["photo"][1]
    return found


def _part(name: str) -> str:
    """Slashes, dots and wildcards have a meaning in topics or in home automation."""
    return re.sub(r"[^\w-]", "_", name)


class MeterExport:
    def __init__(self, config: Config, settings: Mqtt) -> None:
        self._config = config
        self._settings = settings
        self._failed = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._work, name="meter-export", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _work(self) -> None:
        while True:
            self.update()
            if self._stop.wait(_INTERVAL):
                return

    def update(self) -> None:
        try:
            with open_snapshot(self._config.library_dir) as snapshot:
                if snapshot is None:
                    return
                changes.attach(snapshot, self._config.service_dir)
                self._write(newest(snapshot, sorted(self._settings.areas), self._settings.topic))
            self._failed = False
        except (OSError, sqlite3.Error) as error:
            if not self._failed:
                log.warning("Cannot write the meter readings: %s", error)
            self._failed = True

    def _write(self, readings: dict[str, str]) -> None:
        content = json.dumps(readings, sort_keys=True).encode()
        folder = self._settings.folder
        waiting, sent = folder / publish.WAITING, folder / publish.SENT
        known = _read(waiting) or _read(sent) or b"{}"
        if content == known:
            return
        folder.mkdir(parents=True, exist_ok=True)
        draft = waiting.with_suffix(".new")
        draft.write_bytes(content)
        draft.replace(waiting)


def _read(file: Path) -> bytes | None:
    try:
        return file.read_bytes()
    except FileNotFoundError:
        return None
