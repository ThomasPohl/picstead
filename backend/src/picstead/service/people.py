"""People in photos: groups of similar faces from the nightly run, with names by hand.

A person is a name, as with tags: "Oma" is the same person in all areas. A name belongs to
places in photos and not to a group, because the groups are made anew by every run:

- An entry for a whole group names all faces that end up in one group with this face.
- An entry for a single face only counts there and is stronger. It corrects mistakes.
- An entry without a name says that a face or a group is nobody to remember.

The run learns from both kinds, see nightly/corrections.py. If it makes a group because of
entries for single faces, this group has their name.
"""

import io
import json
import sqlite3
import threading
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from picstead.database import transaction
from picstead.facebox import Box, best_match
from picstead.service.tags import key_of
from picstead.text import search_text

UNIT = 10_000
MAX_LENGTH = 50
MAX_FACES = 500
# Fewer photos are rarely somebody to remember.
MIN_GROUP = 3
MAX_GROUPS = 60
SAMPLES = 9
_TILE = 200


@dataclass(frozen=True, slots=True)
class Face:
    photo: str
    area: str
    x: int
    y: int
    width: int
    height: int
    quality: float
    group: int

    @property
    def id(self) -> str:
        return f"{self.photo}-{self.x}-{self.y}"

    @property
    def box(self) -> Box:
        return self.x, self.y, self.width, self.height


@dataclass
class People:
    """Everything known about faces, for all areas"""

    faces: dict[str, Face] = field(default_factory=dict)
    by_photo: dict[str, list[Face]] = field(default_factory=dict)
    by_group: dict[int, list[Face]] = field(default_factory=dict)
    # The latest entry for a group. None: nobody to remember
    groups: dict[int, str | None] = field(default_factory=dict)
    single: dict[str, str | None] = field(default_factory=dict)
    # Places of the entries behind these names, by face and whether they are for a group.
    # They may differ a little from the places of the faces.
    labels: dict[tuple[str, bool], list[Box]] = field(default_factory=dict)
    # Faces by name, in every spelling
    named: dict[str, list[Face]] = field(default_factory=dict)
    # Numbers of groups that are similar, the most similar first
    similar: dict[int, list[int]] = field(default_factory=dict)
    # Faces whose own entries give a group its name, by group
    taught: dict[int, list[str]] = field(default_factory=dict)

    def name_of(self, face: Face) -> str | None:
        if face.id in self.single:
            return self.single[face.id]
        return self.groups.get(face.group)


class Cache:
    """Reading all faces takes a moment, so they are kept until something changes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._run: int | None = None
        self._change: int | None = None
        self._move: int | None = None
        self._found = People()

    def get(self, snapshot: sqlite3.Connection) -> People:
        run = snapshot.execute("SELECT max(id) FROM run").fetchone()[0]
        change = snapshot.execute("SELECT max(number) FROM log.face_change").fetchone()[0]
        move = snapshot.execute("SELECT max(number) FROM log.area_change").fetchone()[0]
        with self._lock:
            if self._run != run or self._move != move:
                self._found = _load(snapshot)
                self._run = None
            if self._run != run or self._change != change:
                self._found = _label(snapshot, self._found)
            self._run, self._change, self._move = run, change, move
            return self._found


def _load(snapshot: sqlite3.Connection) -> People:
    people = People()
    # Faces in photos that were moved to another area leave their group, because a name given
    # there must not show up here. Negative numbers never belong to a group of the run.
    apart: dict[tuple[int, str], int] = {}
    for photo, area, x, y, width, height, quality, group, home in snapshot.execute(
        """SELECT face.photo, dated.area, x, y, face.width, face.height, quality, number,
            timeline.area
        FROM face JOIN dated ON dated.id = face.photo JOIN timeline ON timeline.id = face.photo
        ORDER BY face.photo, x, y"""
    ):
        if area != home:
            group = apart.setdefault((group, area), -len(apart) - 1)
        face = Face(photo, area, x, y, width, height, quality, group)
        people.faces[face.id] = face
        people.by_photo.setdefault(face.photo, []).append(face)
        people.by_group.setdefault(face.group, []).append(face)
    for row in snapshot.execute("SELECT * FROM similar_group ORDER BY similarity DESC"):
        people.similar.setdefault(row["number"], []).append(row["other"])
    for row in snapshot.execute("SELECT * FROM taught_face ORDER BY number, photo, x, y"):
        example = people.faces.get(f"{row['photo']}-{row['x']}-{row['y']}")
        members = people.by_group.get(row["number"])
        # A photo that went to another area must not give names to this one.
        if example and members and example.group > 0 and example.area == members[0].area:
            people.taught.setdefault(row["number"], []).append(example.id)
    return people


def _label(snapshot: sqlite3.Connection, old: People) -> People:
    """The same faces with the current names"""
    people = People(old.faces, old.by_photo, old.by_group, similar=old.similar, taught=old.taught)
    votes: dict[int, Counter[str | None]] = defaultdict(Counter)
    # The latest entry comes last, so it wins.
    for row in snapshot.execute("SELECT * FROM log.face_label ORDER BY number"):
        face = _find(people, row)
        if face is None:
            continue
        place = (row["x"], row["y"], row["width"], row["height"])
        people.labels.setdefault((face.id, bool(row["whole"])), []).append(place)
        if row["whole"]:
            # Moves to the end, so that the latest name wins if there are equally many.
            count = votes[face.group].pop(row["name"], 0)
            votes[face.group][row["name"]] = count + 1
        else:
            people.single[face.id] = row["name"]
    for group, examples in people.taught.items():
        if group not in votes:
            votes[group].update(name for id in examples if (name := people.single.get(id)))
    for group, names in votes.items():
        if not names:
            continue
        most = max(names.values())
        people.groups[group] = [name for name, count in names.items() if count == most][-1]
    faces = {face.id: face for group in people.groups for face in people.by_group[group]}
    faces.update({id: people.faces[id] for id in people.single})
    for face in faces.values():
        if name := people.name_of(face):
            people.named.setdefault(name, []).append(face)
    return people


def _find(people: People, label: sqlite3.Row) -> Face | None:
    """Another model finds the same face at a slightly different place."""
    if exact := people.faces.get(f"{label['photo']}-{label['x']}-{label['y']}"):
        return exact
    box = (label["x"], label["y"], label["width"], label["height"])
    faces = people.by_photo.get(label["photo"], [])
    best = best_match(box, [face.box for face in faces])
    return None if best is None else faces[best]


def _in_trash(snapshot: sqlite3.Connection) -> set[str]:
    rows = snapshot.execute("SELECT photo FROM log.edit WHERE field = 'trash' AND value = 1")
    return {row["photo"] for row in rows}


def _by_name(
    people: People, areas: Collection[str], hidden: Collection[str]
) -> dict[str, dict[str, list[Face]]]:
    """Faces by the key of the name and its spelling"""
    found: dict[str, dict[str, list[Face]]] = defaultdict(lambda: defaultdict(list))
    for name, faces in people.named.items():
        for face in faces:
            if face.area in areas and face.photo not in hidden:
                found[key_of(name)][name].append(face)
    return found


def overview(
    snapshot: sqlite3.Connection, people: People, areas: Collection[str]
) -> dict[str, Any]:
    """Named people, those with the most photos first, and the largest groups without a name"""
    hidden = _in_trash(snapshot)
    named = []
    for spellings in _by_name(people, areas, hidden).values():
        faces = [face for group in spellings.values() for face in group]
        named.append(
            {
                "name": max(spellings, key=lambda name: len(spellings[name])),
                "photos": len({face.photo for face in faces}),
                "face": max(faces, key=lambda face: face.quality).id,
            }
        )
    groups = []
    for number, members in people.by_group.items():
        if number in people.groups or members[0].area not in areas:
            continue
        faces = [
            face for face in members if face.photo not in hidden and face.id not in people.single
        ]
        photos = len({face.photo for face in faces})
        if photos >= MIN_GROUP:
            groups.append((photos, number, faces))
    groups.sort(key=lambda group: (-group[0], group[1]))
    return {
        "people": sorted(named, key=lambda person: (-int(str(person["photos"])), person["name"])),
        "total": len(groups),
        "groups": [
            {
                "photos": photos,
                "faces": [face.id for face in _samples(faces)],
                "similar": _similar(people, number, areas),
            }
            for photos, number, faces in groups[:MAX_GROUPS]
        ],
    }


def _samples(faces: list[Face]) -> list[Face]:
    """The best faces of different photos"""
    best: dict[str, Face] = {}
    for face in sorted(faces, key=lambda face: -face.quality):
        best.setdefault(face.photo, face)
    return list(best.values())[:SAMPLES]


def _similar(people: People, group: int, areas: Collection[str]) -> list[str]:
    """Names that may fit to a group. Groups in the list always belong to the same area."""
    names = (people.groups.get(other) for other in people.similar.get(group, ()))
    return list(dict.fromkeys(name for name in names if name))[:3]


def faces_of(
    snapshot: sqlite3.Connection, people: People, areas: Collection[str], name: str
) -> list[str]:
    """Every face of a person. Similar ones are next to each other, the largest group first."""
    hidden = _in_trash(snapshot)
    faces = [face for face in _faces_of(people, areas, name) if face.photo not in hidden]
    sizes = Counter(face.group for face in faces)
    days = {
        row["id"]: row["taken_at"]
        for row in snapshot.execute(
            "SELECT id, taken_at FROM dated WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(list({face.photo for face in faces})),),
        )
    }
    faces.sort(key=lambda face: (-sizes[face.group], face.group, days[face.photo], face.id))
    return [face.id for face in faces]


def names(snapshot: sqlite3.Connection, people: People, areas: Collection[str]) -> list[str]:
    """All people, those with the most photos first"""
    return [person["name"] for person in overview(snapshot, people, areas)["people"]]


def photos_of(people: People, areas: Collection[str], name: str) -> list[str]:
    """Photos that show exactly this person"""
    return list({face.photo for face in _faces_of(people, areas, name)})


def photos_like(people: People, areas: Collection[str], word: str) -> list[str]:
    """Photos of people with a name that has a part starting with this word"""
    return list(
        {
            face.photo
            for name, faces in people.named.items()
            if f" {word}" in search_text([name])
            for face in faces
            if face.area in areas
        }
    )


def in_photo(people: People, photo: str) -> list[dict[str, Any]]:
    """Faces from left to right"""
    return [
        {
            "id": face.id,
            "name": people.name_of(face),
            # Left, top, width and height in percent of the photo
            "box": [value * 100 / UNIT for value in face.box],
            # Whether a new name should count for the whole group, and how many photos follow
            "whole": face.id not in people.single and not people.groups.get(face.group),
            "others": len({other.photo for other in people.by_group[face.group]}) - 1,
        }
        for face in sorted(people.by_photo.get(photo, []), key=lambda face: face.x)
    ]


def tile(preview: bytes, face: Face) -> bytes:
    """A square around a face as JPEG"""
    from PIL import Image

    with Image.open(io.BytesIO(preview)) as image:
        width, height = image.size
        across, down = face.width * width / UNIT, face.height * height / UNIT
        side = min(max(across, down) * 1.5, width, height)
        left = min(max(0.0, face.x * width / UNIT + across / 2 - side / 2), width - side)
        top = min(max(0.0, face.y * height / UNIT + down / 2 - side / 2), height - side)
        result = image.convert("RGB").resize(
            (_TILE, _TILE), Image.Resampling.LANCZOS, (left, top, left + side, top + side)
        )
    buffer = io.BytesIO()
    result.save(buffer, "JPEG", quality=82)
    return buffer.getvalue()


@dataclass(frozen=True)
class Entry:
    photo: str
    box: Box
    whole: bool
    present: bool = False
    name: str | None = None


def _clear(people: People, face: Face, whole: bool) -> list[Entry]:
    return [Entry(face.photo, box, whole) for box in people.labels.get((face.id, whole), ())]


def _clear_groups(people: People, groups: Iterable[int]) -> list[Entry]:
    """Every entry in a group has a vote, so a new name needs all of them gone."""
    return [
        entry
        for group in groups
        for face in people.by_group[group]
        for entry in _clear(people, face, True)
    ]


def name_faces(people: People, faces: Sequence[Face], name: str | None, whole: bool) -> list[Entry]:
    entries = [entry for face in faces for entry in _clear(people, face, False)]
    if whole:
        entries += _clear_groups(people, dict.fromkeys(face.group for face in faces))
    return entries + [Entry(face.photo, face.box, whole, True, name) for face in faces]


def rename(people: People, areas: Collection[str], old: str, new: str) -> list[Entry]:
    """Changes the entries, so the faces of a group stay together."""
    key = key_of(old)
    entries = []
    for group, name in people.groups.items():
        faces = people.by_group[group]
        if name and key_of(name) == key and faces[0].area in areas:
            best = max(faces, key=lambda face: face.quality)
            entries += _clear_groups(people, [group])
            entries.append(Entry(best.photo, best.box, True, True, new))
    for id, name in people.single.items():
        face = people.faces[id]
        if name and key_of(name) == key and face.area in areas:
            entries += _clear(people, face, False)
            entries.append(Entry(face.photo, face.box, False, True, new))
    return entries


def before_move(people: People, photos: Collection[str]) -> list[Entry]:
    """Keeps names when photos leave their area: the faces in them leave their groups."""
    entries = []
    groups = set()
    for face in (face for photo in photos for face in people.by_photo.get(photo, ())):
        if face.id not in people.single and (name := people.groups.get(face.group)):
            entries.append(Entry(face.photo, face.box, False, True, name))
        if (face.id, True) in people.labels:
            groups.add(face.group)
        groups.update(group for group, ids in people.taught.items() if face.id in ids)
    for group in sorted(groups):
        # Those that stay may have their name only from a face that leaves.
        staying = [face for face in people.by_group[group] if face.photo not in photos]
        if staying and group in people.groups:
            best = max(staying, key=lambda face: face.quality)
            entries.append(Entry(best.photo, best.box, True, True, people.groups[group]))
    return entries


def not_this(
    people: People, areas: Collection[str], photos: Collection[str], name: str
) -> list[Entry]:
    """Says that these photos do not show a person."""
    wrong = [face for face in _faces_of(people, areas, name) if face.photo in photos]
    return name_faces(people, wrong, None, False)


def _faces_of(people: People, areas: Collection[str], name: str) -> list[Face]:
    key = key_of(name)
    return [
        face
        for spelling, faces in people.named.items()
        if key_of(spelling) == key
        for face in faces
        if face.area in areas
    ]


def save(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    *,
    id: str,
    user: str,
    entries: Sequence[Entry],
) -> None:
    """Log changes and apply them. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    photos = json.dumps(list({entry.photo for entry in entries}))
    paths = {
        row["id"]: (row["area"], row["path"], row["sha256"])
        for row in snapshot.execute(
            """SELECT id, area, path, sha256 FROM photo
            WHERE id IN (SELECT value FROM json_each(?))""",
            (photos,),
        )
    }
    with transaction(log):
        if log.execute("SELECT 1 FROM face_change WHERE id = ?", (id,)).fetchone():
            return
        for entry in entries:
            start = (id, now, user, entry.photo, *paths[entry.photo], *entry.box, entry.whole)
            _apply(log, start, entry.present, entry.name)


def _apply(
    log: sqlite3.Connection, start: tuple[Any, ...], present: bool, name: str | None
) -> None:
    number = log.execute(
        """INSERT INTO face_change (id, made_at, user, photo, area, path, sha256,
            x, y, width, height, whole, present, name)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (*start, present, name),
    ).lastrowid
    _, _, _, photo, _, _, _, x, y, width, height, whole = start
    if present:
        log.execute(
            "INSERT OR REPLACE INTO face_label VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (photo, x, y, width, height, whole, name, number),
        )
    else:
        log.execute(
            "DELETE FROM face_label WHERE photo = ? AND x = ? AND y = ? AND whole = ?",
            (photo, x, y, whole),
        )


def undo(
    log: sqlite3.Connection, areas: Collection[str], *, id: str, user: str, change: str
) -> None:
    """Every place gets back the entry from before an earlier change, or none."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        if log.execute("SELECT 1 FROM face_change WHERE id = ?", (id,)).fetchone():
            return
        rows = log.execute(
            """SELECT *, min(number) AS first FROM face_change WHERE id = ?
            GROUP BY photo, x, y, whole ORDER BY first""",
            (change,),
        ).fetchall()
        for row in rows:
            if row["area"] not in areas:
                continue
            before = log.execute(
                """SELECT present, name FROM face_change
                WHERE photo = ? AND x = ? AND y = ? AND whole = ? AND number < ?
                ORDER BY number DESC LIMIT 1""",
                (row["photo"], row["x"], row["y"], row["whole"], row["first"]),
            ).fetchone()
            columns = ("photo", "area", "path", "sha256", "x", "y", "width", "height", "whole")
            _apply(
                log,
                (id, now, user, *(row[name] for name in columns)),
                bool(before and before["present"]),
                before["name"] if before else None,
            )
