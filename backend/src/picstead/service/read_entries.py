"""Reads back what the run has written next to the photos, see nightly/entries.py.

For a new installation or after the loss of a database. Only fills gaps: whatever somebody has
already entered for a photo here stays. The files lie where others may write, so their content
is checked like a request of the app.
"""

import json
import logging
import os
import secrets
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, Field, ValidationError, field_validator

from picstead.areas import with_current_areas
from picstead.config import Area, Config
from picstead.database import transaction
from picstead.library import open_snapshot
from picstead.run_status import ENTRIES_FILE
from picstead.service import (
    albums,
    captions,
    changes,
    face_examples,
    locations,
    meters,
    people,
    photographers,
    tags,
    taken,
)
from picstead.service.admin import clean_name
from picstead.text import search_text

log = logging.getLogger(__name__)

# In the log, in place of the person
USER = "picstead"
_MOST_BYTES = 50_000_000


class ReadError(Exception):
    """Nothing, or not everything, was read."""


def _full(name: str) -> str:
    if not (name := clean_name(name)):
        raise ValueError("Empty")
    return name


Name = Annotated[str, Field(max_length=50), AfterValidator(_full)]
Part = Annotated[int, Field(ge=-people.UNIT, le=2 * people.UNIT)]

Time = Annotated[str, AfterValidator(taken.clean)]


class Place(BaseModel):
    id: int = Field(ge=1, lt=1 << 62)
    name: Annotated[str, Field(max_length=200), AfterValidator(_full)]
    country: Annotated[str, Field(max_length=100), AfterValidator(clean_name)]
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius: int | None = Field(None, ge=1, le=100_000)
    near: Annotated[str, Field(max_length=200), AfterValidator(clean_name)] = ""


class Album(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    name: Annotated[str, Field(max_length=100), AfterValidator(_full)]


class Meter(BaseModel):
    kind: meters.Kind | None
    value: str | None = Field(None, pattern=r"^\d{1,9}(\.\d{1,3})?$")
    register_: str | None = Field(None, alias="register", pattern=r"^[12]\.8\.[012]$")
    meter: str | None = Field(None, pattern=r"^[0-9A-Z]{1,20}$")


class Face(BaseModel):
    box: tuple[Part, Part, Part, Part]
    name: Name | None
    whole: bool


class Entry(BaseModel):
    """What is known about one photo. Unknown fields are left out."""

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    description: Annotated[str, Field(max_length=2000), AfterValidator(captions.clean)] = ""
    taken: Time | None = None
    place: Place | None = None
    taken_by: Name | None = None
    tags: list[Name] = Field([], max_length=1000)
    albums: list[Album] = Field([], max_length=1000)
    marks: dict[changes.Field, int] = {}
    meter: Meter | None = None
    faces: list[Face] = Field([], max_length=people.MAX_FACES)

    @field_validator("marks")
    @classmethod
    def allowed(cls, marks: dict[changes.Field, int]) -> dict[changes.Field, int]:
        if any(value not in changes.ALLOWED[name] for name, value in marks.items()):
            raise ValueError("Value not allowed")
        return marks


@dataclass
class Report:
    # Photos with at least one new entry
    photos: set[str] = field(default_factory=set)
    # Their files are there, but the index does not know them yet.
    waiting: int = 0
    # Files that are not as Picstead writes them
    damaged: list[Path] = field(default_factory=list)


def read_entries(config: Config) -> Report:
    config = with_current_areas(config)
    report = Report()
    with open_snapshot(config.library_dir) as snapshot:
        if snapshot is None:
            raise ReadError("There is no index yet. Finish a run first.")
        changes.open_changes(config.service_dir).close()
        changes.attach(snapshot, config.service_dir)
        found: list[tuple[sqlite3.Row, Entry]] = []
        origins = set()
        for area in config.areas:
            try:
                for file in _files(area.path):
                    origin = _read(snapshot, area, file, found, report)
                    if origin:
                        origins.add(origin)
            except OSError as error:
                raise ReadError(f"Cannot read {error.filename or area.path}") from error
        with closing(changes.open_changes(config.service_dir)) as store:
            _Filler(store, snapshot, report).fill(found)
            if not report.waiting:
                # From now on, the run may write these files again.
                with transaction(store):
                    store.executemany(
                        "INSERT OR IGNORE INTO origin (id, own) VALUES (?, 0)",
                        [(origin,) for origin in sorted(origins)],
                    )
            face_examples.export(store, config.settings_dir)
    return report


def _files(root: Path) -> Iterator[Path]:
    def fail(error: OSError) -> None:
        raise error

    for folder, folders, names in os.walk(root, onerror=fail):
        folders[:] = sorted(name for name in folders if not name.startswith((".", "@", "#")))
        file = Path(folder) / ENTRIES_FILE
        if ENTRIES_FILE in names and not file.is_symlink():
            yield file


def _read(
    snapshot: sqlite3.Connection,
    area: Area,
    file: Path,
    found: list[tuple[sqlite3.Row, Entry]],
    report: Report,
) -> str | None:
    try:
        if file.stat().st_size > _MOST_BYTES:
            raise ValueError("Too large")
        content = json.loads(file.read_text(encoding="utf-8"))
        if content["format"] != 1:
            raise ValueError("Another format")
        origin = str(content["origin"])
        entries = {str(name): Entry.model_validate(one) for name, one in content["photos"].items()}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, ValidationError):
        report.damaged.append(file)
        return None
    for name, entry in entries.items():
        if "/" in name or "\\" in name or name in ("", ".", ".."):
            continue
        path = (file.parent / name).relative_to(area.path).as_posix()
        photo = _find(snapshot, area.id, path, entry.sha256)
        if photo is not None:
            # Entries for a photo that belongs to another area by now are for others.
            if photo["shown_in"] == area.id:
                found.append((photo, entry))
        elif _is_waiting(snapshot, area.id, path, file.parent / name):
            report.waiting += 1
    return origin


def _find(snapshot: sqlite3.Connection, area: str, path: str, sha256: str) -> sqlite3.Row | None:
    """The photo in its place, or the same content elsewhere in the area"""
    row: sqlite3.Row | None = snapshot.execute(
        """SELECT photo.id, photo.area, photo.path, photo.sha256, dated.area AS shown_in
        FROM main.photo JOIN dated ON dated.id = photo.id
        WHERE photo.area = ? AND photo.sha256 = ? AND missing_since IS NULL
        ORDER BY photo.path != ?, photo.path LIMIT 1""",
        (area, sha256, path),
    ).fetchone()
    return row


def _is_waiting(snapshot: sqlite3.Connection, area: str, path: str, file: Path) -> bool:
    known = snapshot.execute(
        "SELECT 1 FROM main.photo WHERE area = ? AND path = ? AND missing_since IS NULL",
        (area, path),
    ).fetchone()
    return known is None and file.exists()


class _Filler:
    """Uses the same functions as the app, so that the entries are in the log like all others."""

    def __init__(
        self, store: sqlite3.Connection, snapshot: sqlite3.Connection, report: Report
    ) -> None:
        self._store = store
        self._snapshot = snapshot
        self._report = report

    def fill(self, found: list[tuple[sqlite3.Row, Entry]]) -> None:
        store = self._store
        self._each(
            "caption_change",
            [(photo, entry.description) for photo, entry in found if entry.description],
            lambda id, photos, text: captions.write(
                store, id=id, user=USER, photos=photos, text=text
            ),
        )
        self._each(
            "taken_change",
            [(photo, entry.taken) for photo, entry in found if entry.taken],
            lambda id, photos, value: taken.set_all(
                store, id=id, user=USER, photos=photos, value=value
            ),
        )
        self._each(
            "by_change",
            [(photo, entry.taken_by) for photo, entry in found if entry.taken_by],
            lambda id, photos, name: photographers.set_photos(
                store, id=id, user=USER, photos=photos, name=name
            ),
        )
        self._each(
            "tag_change",
            [(photo, tag) for photo, entry in found for tag in entry.tags],
            lambda id, photos, tag: tags.change(
                store, id=id, user=USER, photos=photos, tag=tag, present=True
            ),
        )
        self._places(found)
        self._meters(found)
        self._marks(found)
        self._albums(found)
        self._faces(found)

    def _each(
        self,
        table: str,
        values: list[tuple[sqlite3.Row, Any]],
        save: Callable[[str, list[sqlite3.Row], Any], object],
    ) -> None:
        """Saves each value for all of its photos that have no history of this kind."""
        touched = {
            row["photo"]
            for row in self._store.execute(f"SELECT DISTINCT photo FROM {table}")  # noqa: S608
        }
        groups: defaultdict[Any, dict[str, sqlite3.Row]] = defaultdict(dict)
        for photo, value in values:
            if photo["id"] not in touched:
                groups[value][photo["id"]] = photo
        for value, photos in groups.items():
            save(secrets.token_hex(16), list(photos.values()), value)
            self._report.photos.update(photos)

    def _places(self, found: list[tuple[sqlite3.Row, Entry]]) -> None:
        places = {entry.place.id: entry.place for _, entry in found if entry.place}
        with transaction(self._store):
            self._store.executemany(
                """INSERT OR IGNORE INTO town
                    (id, name, country, search, latitude, longitude, radius, near)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        place.id,
                        place.name,
                        place.country,
                        search_text([place.name, place.near, place.country]),
                        place.latitude,
                        place.longitude,
                        place.radius,
                        place.near,
                    )
                    for place in places.values()
                ],
            )
        self._each(
            "place_change",
            [(photo, entry.place.id) for photo, entry in found if entry.place],
            lambda id, photos, town: locations.set_all(
                self._store, id=id, user=USER, photos=photos, town=town
            ),
        )

    def _meters(self, found: list[tuple[sqlite3.Row, Entry]]) -> None:
        readings = []
        for photo, entry in found:
            if (one := entry.meter) is None:
                continue
            reading = None
            if one.kind and one.value:
                reading = meters.Entry(one.kind, one.value, one.register_, one.meter)
            readings.append((photo, reading))
        self._each(
            "reading_change",
            readings,
            lambda id, photos, reading: meters.enter(
                self._store, id=id, user=USER, photos=photos, entry=reading
            ),
        )

    def _marks(self, found: list[tuple[sqlite3.Row, Entry]]) -> None:
        touched = {
            (row["photo"], row["field"])
            for row in self._store.execute("SELECT DISTINCT photo, field FROM change")
        }
        groups: defaultdict[tuple[changes.Field, int], dict[str, sqlite3.Row]] = defaultdict(dict)
        for photo, entry in found:
            for name, value in entry.marks.items():
                if (photo["id"], name) not in touched:
                    groups[name, value][photo["id"]] = photo
        for (name, value), photos in groups.items():
            changes.add_all(
                self._store,
                id=secrets.token_hex(16),
                user=USER,
                photos=list(photos.values()),
                field=name,
                value=value,
            )
            self._report.photos.update(photos)

    def _albums(self, found: list[tuple[sqlite3.Row, Entry]]) -> None:
        touched = {
            (row["album"], row["photo"])
            for row in self._store.execute("SELECT DISTINCT album, photo FROM album_change")
        }
        known = {
            row["id"]: row for row in self._store.execute("SELECT id, area, deleted FROM own_album")
        }
        names: dict[str, str] = {}
        groups: defaultdict[str, dict[str, sqlite3.Row]] = defaultdict(dict)
        areas: dict[str, str] = {id: row["area"] for id, row in known.items()}
        for photo, entry in found:
            for album in entry.albums:
                if (album.id, photo["id"]) in touched:
                    continue
                if album.id in known and known[album.id]["deleted"]:
                    continue
                # An album only has photos of one area.
                if areas.setdefault(album.id, photo["shown_in"]) == photo["shown_in"]:
                    names[album.id] = album.name
                    groups[album.id][photo["id"]] = photo
        for id, photos in groups.items():
            albums.change(
                self._store,
                [areas[id]],
                id=secrets.token_hex(16),
                user=USER,
                album=id,
                action="add" if id in known else "create",
                name=None if id in known else names[id],
                photos=list(photos.values()),
            )
            self._report.photos.update(photos)

    def _faces(self, found: list[tuple[sqlite3.Row, Entry]]) -> None:
        touched = {
            row["photo"] for row in self._store.execute("SELECT DISTINCT photo FROM face_change")
        }
        entries = []
        for photo, entry in found:
            if photo["id"] not in touched:
                entries += [
                    people.Entry(photo["id"], face.box, face.whole, True, face.name)
                    for face in entry.faces
                ]
        if entries:
            people.save(
                self._store, self._snapshot, id=secrets.token_hex(16), user=USER, entries=entries
            )
            self._report.photos.update(entry.photo for entry in entries)
