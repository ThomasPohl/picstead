"""Collects what people entered for each photo, so that the run can write it next to the photos.

See nightly/entries.py. Entries about a photo that somebody moved to another area are left out,
because its file still lies in a folder of the old one.
"""

import json
import logging
import sqlite3
import threading
from collections import defaultdict
from collections.abc import Collection
from contextlib import suppress
from typing import Any

from picstead.areas import AreaStore
from picstead.config import Config, ConfigError
from picstead.library import open_snapshot
from picstead.run_status import ENTRIES
from picstead.service import changes, people

log = logging.getLogger(__name__)

_INTERVAL = 60  # seconds
# Each of these has the column "photo".
_WITH_PHOTOS = (
    "edit",
    "own_album_photo",
    "taken",
    "photo_tag",
    "face_label",
    "photo_by",
    "photo_place",
    "photo_reading",
    "photo_caption",
)


class EntriesExport:
    """Writes the file again whenever somebody entered something or a run has ended."""

    def __init__(self, config: Config, areas: AreaStore) -> None:
        self._config = config
        self._areas = areas
        self._faces = people.Cache()
        self._state: tuple[int, ...] | None = None
        self._failed = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._work, name="entries", daemon=True)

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
            self._update()
            self._failed = False
        except (OSError, sqlite3.Error, ConfigError) as error:
            if not self._failed:
                log.warning("The run does not hear of new entries: %s", error)
            self._failed = True

    def _update(self) -> None:
        settings = self._config.settings_dir
        if settings is None:
            return
        with open_snapshot(self._config.library_dir) as snapshot:
            if snapshot is None:
                return
            changes.attach(snapshot, self._config.service_dir)
            origins = changes.origins(snapshot, "log")
            state = (
                snapshot.execute("SELECT max(id) FROM run").fetchone()[0],
                changes.entries(snapshot, "log"),
                self._areas.version,
                len(origins),
            )
            if state == self._state:
                return
            if _belongs_to_others(snapshot):
                log.warning(
                    "Most entries belong to photos that the index does not know. "
                    "They are not written to the folders of the photos."
                )
                self._state = state
                return
            active = {area.id for area in self._areas.load().active}
            wanted = sorted(self._config.entries & active)
            found = {
                "origin": origins[0],
                "origins": origins,
                "areas": collect(snapshot, self._faces.get(snapshot), wanted),
            }
        file = settings / ENTRIES
        draft = file.with_suffix(".new")
        draft.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
        with suppress(OSError):
            draft.chmod(0o640)  # The run belongs to the same group.
        draft.replace(file)
        self._state = state


def _belongs_to_others(snapshot: sqlite3.Connection) -> bool:
    """Without the index, all photos get new numbers until somebody restores the log."""
    photos = " UNION ".join(f"SELECT photo FROM log.{table}" for table in _WITH_PHOTOS)  # noqa: S608
    total, unknown = snapshot.execute(
        f"SELECT count(*), count(*) FILTER (WHERE photo NOT IN (SELECT id FROM main.photo))"  # noqa: S608
        f" FROM ({photos})"
    ).fetchone()
    return bool(unknown * 2 > total)


def collect(
    snapshot: sqlite3.Connection, known: people.People, areas: Collection[str]
) -> dict[str, dict[str, dict[str, Any]]]:
    """All entries by area and photo. Names of fields are part of the format of the files."""
    found: dict[str, dict[str, dict[str, Any]]] = {area: {} for area in areas}
    homes = {
        row["id"]: row["area"]
        for row in snapshot.execute(
            """SELECT dated.id, dated.area FROM dated JOIN timeline USING (id)
            WHERE dated.area = timeline.area"""
        )
        if row["area"] in found
    }
    entries: defaultdict[str, dict[str, Any]] = defaultdict(dict)

    def rows(query: str) -> list[sqlite3.Row]:
        return [row for row in snapshot.execute(query) if row["photo"] in homes]

    for row in rows("SELECT photo, text FROM log.photo_caption"):
        entries[row["photo"]]["description"] = row["text"]
    for row in rows("SELECT photo, value FROM log.taken"):
        entries[row["photo"]]["taken"] = row["value"]
    for photo in homes:
        faces = known.by_photo.get(photo, ())
        if names := sorted({name for face in faces if (name := known.name_of(face))}):
            entries[photo]["people"] = names
    for row in rows(
        """SELECT photo, id, name, country, latitude, longitude, radius, near
        FROM log.photo_place JOIN log.town ON town.id = town"""
    ):
        entries[row["photo"]]["place"] = {key: row[key] for key in row.keys()[1:]}
    for row in rows("SELECT photo, name FROM log.photo_by"):
        entries[row["photo"]]["taken_by"] = row["name"]
    for row in rows("SELECT photo, tag FROM log.photo_tag ORDER BY key"):
        entries[row["photo"]].setdefault("tags", []).append(row["tag"])
    for row in rows(
        """SELECT photo, id, name, area FROM log.own_album_photo
        JOIN log.own_album ON own_album.id = album WHERE deleted = 0 ORDER BY name, id"""
    ):
        if row["area"] == homes[row["photo"]]:
            album = {"id": row["id"], "name": row["name"]}
            entries[row["photo"]].setdefault("albums", []).append(album)
    for row in rows("SELECT photo, field, value FROM log.edit WHERE value != 0 ORDER BY field"):
        entries[row["photo"]].setdefault("marks", {})[row["field"]] = row["value"]
    for row in rows("SELECT photo, kind, value, register, meter FROM log.photo_reading"):
        entries[row["photo"]]["meter"] = {key: row[key] for key in row.keys()[1:]}
    # Places in the photo, in parts of 10000 of its width and height
    for row in rows("SELECT * FROM log.face_label ORDER BY number"):
        face = {
            "box": [row["x"], row["y"], row["width"], row["height"]],
            "name": row["name"],
            "whole": bool(row["whole"]),
        }
        entries[row["photo"]].setdefault("faces", []).append(face)
    for photo, entry in entries.items():
        found[homes[photo]][photo] = entry
    return found
