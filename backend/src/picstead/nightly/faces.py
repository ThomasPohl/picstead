"""Finds faces in photos and groups those that probably show the same person.

Switched off by default. The features of faces are kept in a database of their own, which
the service never opens and which is deleted when the function is switched off. Only the
places of faces and the numbers of their groups reach the library. Names belong to the
change log of the service and refer to a place in a photo, so they survive another model.
"""

import io
import json
import logging
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from PIL import Image

from picstead.config import Config, Faces
from picstead.database import open_database, transaction
from picstead.facebox import Box, best_match
from picstead.nightly.handover import FaceRow, Handover
from picstead.nightly.models import Model, ModelError, find, fingerprint, need_libraries
from picstead.nightly.progress import progress
from picstead.previews import PreviewStore
from picstead.run_status import FACE_EXAMPLES

if TYPE_CHECKING:
    from picstead.nightly.corrections import Example
    from picstead.nightly.facemodel import Face

log = logging.getLogger(__name__)

DATABASE = "faces.db"
# Places in photos are stored as whole numbers.
UNIT = 10_000
_BATCH = 50
_BOX = ("x", "y", "width", "height")
# Pixels in the preview. Smaller faces have too little detail to tell people apart.
_MIN_SIZE = 48
# Groups with at least this similarity are offered as the same person.
_SIMILAR = 0.25
_MOST_SIMILAR = 5
# Smaller groups are not compared with others.
_LARGE = 3
# As many other groups the expert mode shows for a face
_NEAR = 3
# Raise this if faces have to be searched again.
_VERSION = 1

_SOURCE = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/"
    "48b10fa505aeb51fbd127fc60a5c660040e823b7/models/"
)
# Licenses: docs/licenses.md
_DETECTOR = Model(
    f"{_SOURCE}face_detection_yunet/face_detection_yunet_2026may.onnx",
    "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0",
    "face_detection_yunet_2026may.onnx",
)
_RECOGNIZER = Model(
    f"{_SOURCE}face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    "face_recognition_sface_2021dec.onnx",
)
MODELS = (_DETECTOR, _RECOGNIZER)
# The authors recommend 0.363 to compare two photos. Groups need more certainty.
_SAME = 0.45

_MIGRATIONS = (
    """
    CREATE TABLE model (name TEXT NOT NULL);
    -- Contents that were searched, by fingerprint of the file.
    CREATE TABLE scan (sha256 TEXT PRIMARY KEY) WITHOUT ROWID;
    CREATE TABLE face (
        id INTEGER PRIMARY KEY,
        sha256 TEXT NOT NULL REFERENCES scan (sha256) ON DELETE CASCADE,
        x INTEGER NOT NULL,
        y INTEGER NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        size REAL NOT NULL,
        score REAL NOT NULL,
        -- Numbers of 32 bits
        features BLOB NOT NULL
    );
    CREATE INDEX face_content ON face (sha256)
    """,
)


class Finder(Protocol):
    def find(self, image: Image.Image, min_size: float) -> "list[Face]": ...


def _load(config: Config, settings: Faces) -> tuple[str, float, Callable[[], Finder]]:
    """Name of the model, its limit for the same person, and how to start it"""
    need_libraries()
    from picstead.nightly.facemodel import FaceModel, Recognizer

    detector = find(config.library_dir, _DETECTOR)
    if settings.recognizer:
        if not settings.recognizer.is_file():
            raise ModelError(f"The model {settings.recognizer} is missing")
        used = fingerprint(settings.recognizer)
        file, own = settings.recognizer, settings
    else:
        used = _RECOGNIZER.sha256
        file, own = find(config.library_dir, _RECOGNIZER), Faces()
    input_format = f"{own.mean}/{own.scale}/{'bgr' if own.bgr else 'rgb'}"
    name = f"{_VERSION} {_DETECTOR.sha256[:16]} {used[:16]} {input_format}"
    same = settings.same or _SAME
    recognizer = Recognizer(file, own.mean, own.scale, own.bgr)
    return name, same, lambda: FaceModel(detector, recognizer)


def update(
    connection: sqlite3.Connection,
    config: Config,
    previews: PreviewStore,
    deadline: float | None,
) -> None:
    if not config.faces:
        return
    try:
        name, same, start = _load(config, config.faces)
        end = time.monotonic() + config.faces.minutes * 60
        if deadline is not None:
            end = min(end, deadline)
        with closing(open_database(config.library_dir / DATABASE, _MIGRATIONS)) as store:
            only = config.helper is not None and config.helper.only
            find_all(connection, store, previews, name, start, end, Handover(config), only)
            used = config.faces.recognizer or Path(_RECOGNIZER.name)
            group(connection, store, same, _labels(config), used.name)
    except ModelError as error:
        log.error("No faces: %s", error)
    except Exception:
        # A model that does not fit must not keep new photos away.
        log.exception("Searching for faces failed")


def forget(connection: sqlite3.Connection, folder: Path) -> None:
    with transaction(connection):
        connection.execute("DELETE FROM face")
        connection.execute("DELETE FROM similar_group")
        connection.execute("DELETE FROM taught_face")
        connection.execute("DELETE FROM face_raw")
        connection.execute("DELETE FROM face_model")
    for ending in ("", "-wal", "-shm"):
        (folder / f"{DATABASE}{ending}").unlink(missing_ok=True)


def find_all(
    connection: sqlite3.Connection,
    store: sqlite3.Connection,
    previews: PreviewStore,
    model: str,
    start: Callable[[], Finder],
    end: float,
    handed: Handover,
    only_helper: bool = False,
) -> None:
    """Search all new photos, the newest first."""
    known = store.execute("SELECT name FROM model").fetchone()
    with transaction(store):
        if known is None or known["name"] != model:
            store.execute("DELETE FROM scan")
            store.execute("DELETE FROM model")
            store.execute("INSERT INTO model (name) VALUES (?)", (model,))
    contents = [
        row["sha256"]
        for row in connection.execute(
            """SELECT sha256 FROM file WHERE media = 'image' AND color IS NOT NULL
            GROUP BY sha256 ORDER BY max(taken_at) DESC, sha256"""
        )
    ]
    done = {row["sha256"] for row in store.execute("SELECT sha256 FROM scan")}
    with transaction(store):
        store.executemany(
            "DELETE FROM scan WHERE sha256 = ?", [(old,) for old in done - set(contents)]
        )
    waiting = [sha256 for sha256 in contents if sha256 not in done]
    ready: set[str] = set()
    for sha256 in waiting:
        if time.monotonic() >= end:
            break
        result = handed.faces(sha256, model)
        if result is not None and _save(store, [(sha256, result)]):
            ready.add(sha256)
    waiting = [sha256 for sha256 in waiting if sha256 not in ready]
    if not waiting or only_helper:
        return
    finder = start()
    progress.step("faces", len(waiting))
    for first in range(0, len(waiting), _BATCH):
        progress.done(first)
        if time.monotonic() >= end:
            log.info("%s photos are not searched for faces yet", len(waiting) - first)
            return
        found = [
            (sha256, _faces(finder, preview))
            for sha256 in waiting[first : first + _BATCH]
            if (preview := previews.preview(sha256))
        ]
        _save(store, found)


def _save(store: sqlite3.Connection, found: list[tuple[str, list[FaceRow]]]) -> bool:
    """False if the features do not fit to the others. Then nothing is stored."""
    known = store.execute("SELECT length(features) AS size FROM face LIMIT 1").fetchone()
    sizes = {len(face[-1]) for _, faces in found for face in faces}
    if known:
        sizes.add(known["size"])
    if len(sizes) > 1:
        log.warning("Some features of faces have another size")
        return False
    with transaction(store):
        store.executemany("INSERT INTO scan VALUES (?)", [(sha256,) for sha256, _ in found])
        store.executemany(
            """INSERT INTO face (sha256, x, y, width, height, size, score, features)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [(sha256, *face) for sha256, faces in found for face in faces],
        )
    return True


def _faces(finder: Finder, preview: bytes) -> list[FaceRow]:
    with Image.open(io.BytesIO(preview)) as image:
        return [
            (
                *_whole(face.box),
                face.size,
                face.score,
                face.features.astype("<f4").tobytes(),
            )
            for face in finder.find(image, _MIN_SIZE)
        ]


def _whole(box: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    x, y, width, height = (round(value * UNIT) for value in box)
    return x, y, width, height


@dataclass(frozen=True)
class Label:
    """What people said about a place in a photo, see service/face_examples.py"""

    photo: str
    box: Box
    whole: bool
    person: int | None


def _labels(config: Config) -> list[Label]:
    """The latest comes last."""
    if config.settings_dir is None:
        return []
    try:
        text = (config.settings_dir / FACE_EXAMPLES).read_text(encoding="utf-8")
        return [_label(entry) for entry in json.loads(text)["faces"]]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError) as error:
        log.warning("Corrected faces are left out: %s", error)
        return []


def _label(entry: dict[str, Any]) -> Label:
    x, y, width, height = (int(value) for value in entry["box"])
    person = entry["person"]
    return Label(
        str(entry["photo"]),
        (x, y, width, height),
        bool(entry["whole"]),
        None if person is None else int(person),
    )


def _examples(
    labels: Sequence[Label], contents: Mapping[str, str], faces: Sequence[sqlite3.Row]
) -> "tuple[dict[int, Example], dict[int, str]]":
    """What is known about faces, by position, and a photo for each of them"""
    from picstead.nightly.corrections import Example

    places: dict[str, list[int]] = defaultdict(list)
    for position, face in enumerate(faces):
        places[face["sha256"]].append(position)
    examples: dict[int, Example] = {}
    photos: dict[int, str] = {}
    for label in labels:
        positions = places.get(contents.get(label.photo, ""), [])
        boxes = [tuple(faces[position][name] for name in _BOX) for position in positions]
        best = best_match(label.box, boxes)
        if best is None:
            continue
        position = positions[best]
        kind = "whole" if label.whole else "single"
        known = examples.get(position, Example())
        examples[position] = replace(known, **{kind: (label.person,)})
        photos[position] = label.photo
    return examples, photos


def group(
    connection: sqlite3.Connection,
    store: sqlite3.Connection,
    same: float,
    labels: Sequence[Label] = (),
    model: str = "",
) -> None:
    """Areas are separate: faces in private photos never influence other areas."""
    import numpy as np

    from picstead.nightly.clusters import cluster, likeness, similar_groups
    from picstead.nightly.corrections import divide

    photos: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in connection.execute(
        """SELECT photo.id, area, file.sha256 FROM photo JOIN file USING (area, path)
        WHERE missing_since IS NULL AND media = 'image' ORDER BY photo.id"""
    ):
        photos[row["area"]][row["sha256"]].append(row["id"])
    rows = store.execute("SELECT * FROM face ORDER BY sha256, x, y, id").fetchall()
    found: list[tuple[Any, ...]] = []
    raw: list[tuple[Any, ...]] = []
    pairs: list[tuple[int, int, float]] = []
    taught: list[tuple[int, str, int, int]] = []
    first = 1  # Numbers of groups are unique in all areas.
    for area in sorted(photos):
        faces = [row for row in rows if row["sha256"] in photos[area]]
        if not faces:
            continue
        features = np.stack([np.frombuffer(row["features"], "<f4") for row in faces])
        whole = cluster(features, same)
        contents = {id: sha256 for sha256, ids in photos[area].items() for id in ids}
        examples, known = _examples(labels, contents, faces)
        divided = divide(features, whole, examples, same)
        groups = [first + number for number in divided.groups]
        taught += [
            (first + number, known[position], faces[position]["x"], faces[position]["y"])
            for number, positions in divided.taught.items()
            for position in positions
        ]
        # Parts of one group look alike, but people said that they are not the same.
        origin = dict(zip(groups, whole, strict=True))
        first = max(groups) + 1
        sizes = np.unique(np.array(groups), return_counts=True)
        large = {int(name) for name, size in zip(*sizes, strict=True) if size >= _LARGE}
        similarities = likeness(features, groups, _LARGE, _NEAR)
        for face, number, (own, near) in zip(faces, groups, similarities, strict=True):
            place = (face["x"], face["y"], face["width"], face["height"])
            quality = face["size"] * face["score"]
            found += [(photo, *place, quality, number) for photo in photos[area][face["sha256"]]]
            details = (face["x"], face["y"], face["score"], face["size"], own, json.dumps(near))
            raw += [(photo, *details) for photo in photos[area][face["sha256"]]]
        if chosen := [position for position, number in enumerate(groups) if number in large]:
            similar = similar_groups(
                features[chosen], [groups[position] for position in chosen], _SIMILAR, _MOST_SIMILAR
            )
            pairs += [pair for pair in similar if origin[pair[0]] != origin[pair[1]]]
    with transaction(connection):
        connection.execute("DELETE FROM face")
        connection.executemany("INSERT OR IGNORE INTO face VALUES (?, ?, ?, ?, ?, ?, ?)", found)
        connection.execute("DELETE FROM similar_group")
        connection.executemany("INSERT INTO similar_group VALUES (?, ?, ?)", pairs)
        connection.execute("DELETE FROM taught_face")
        connection.executemany("INSERT INTO taught_face VALUES (?, ?, ?, ?)", taught)
        connection.execute("DELETE FROM face_raw")
        connection.executemany("INSERT OR IGNORE INTO face_raw VALUES (?, ?, ?, ?, ?, ?, ?)", raw)
        connection.execute("DELETE FROM face_model")
        connection.execute("INSERT INTO face_model VALUES (?, ?)", (model, same))
    log.info("%s faces in %s groups", len(found), len({row[-1] for row in found}))
