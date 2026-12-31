"""Finds faces in photos and groups those that probably show the same person.

Switched off by default. The features of faces are kept in a database of their own, which
the service never opens and which is deleted when the function is switched off. Only the
places of faces and the numbers of their groups reach the library. Names belong to the
change log of the service and refer to a place in a photo, so they survive another model.
"""

import hashlib
import importlib.util
import io
import logging
import sqlite3
import time
import urllib.request
from collections import defaultdict
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from PIL import Image

from picstead.config import Config, Faces
from picstead.database import open_database, transaction
from picstead.previews import PreviewStore

if TYPE_CHECKING:
    from picstead.nightly.facemodel import Face

log = logging.getLogger(__name__)

DATABASE = "faces.db"
MODELS = "models"
# Places in photos are stored as whole numbers.
UNIT = 10_000
_BATCH = 50
# Pixels in the preview. Smaller faces have too little detail to tell people apart.
_MIN_SIZE = 48
# Groups with at least this similarity are offered as the same person.
_SIMILAR = 0.25
_MOST_SIMILAR = 5
# Raise this if faces have to be searched again.
_VERSION = 1

_SOURCE = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/"
    "48b10fa505aeb51fbd127fc60a5c660040e823b7/models/"
)
# Path at the source and fingerprint. Licenses: docs/lizenzen.md
_DETECTOR = (
    "face_detection_yunet/face_detection_yunet_2026may.onnx",
    "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0",
)
_RECOGNIZER = (
    "face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
)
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


class ModelError(Exception):
    """The model is missing or damaged."""


class Finder(Protocol):
    def find(self, image: Image.Image, min_size: float) -> "list[Face]": ...


def download(library_dir: Path, *, get: Callable[[str], bytes] | None = None) -> int:
    """Fetch the standard models if they are missing. Returns the number of new files."""
    folder = library_dir / MODELS
    folder.mkdir(parents=True, exist_ok=True)
    new = 0
    for path, expected in (_DETECTOR, _RECOGNIZER):
        target = folder / Path(path).name
        if target.is_file() and _hash(target) == expected:
            continue
        content = (get or _get)(_SOURCE + path)
        if hashlib.sha256(content).hexdigest() != expected:
            raise ModelError(f"{target.name} is not the expected file")
        draft = target.with_name(f"{target.name}.new")
        draft.write_bytes(content)
        draft.replace(target)
        new += 1
    return new


def _get(address: str) -> bytes:
    with urllib.request.urlopen(address, timeout=60) as answer:  # noqa: S310
        content: bytes = answer.read()
        return content


def _hash(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _checked(folder: Path, model: tuple[str, str]) -> Path:
    path = folder / Path(model[0]).name
    if not path.is_file():
        raise ModelError("The model is missing. Load it with: picstead faces")
    if _hash(path) != model[1]:
        raise ModelError(f"{path.name} is damaged. Load it again with: picstead faces")
    return path


def _load(config: Config, settings: Faces) -> tuple[str, float, Callable[[], Finder]]:
    """Name of the model, its limit for the same person, and how to start it"""
    if not all(importlib.util.find_spec(name) for name in ("numpy", "onnxruntime")):
        raise ModelError("The libraries are missing. Install picstead[faces]")
    from picstead.nightly.facemodel import FaceModel, Recognizer

    folder = config.library_dir / MODELS
    detector = _checked(folder, _DETECTOR)
    if settings.recognizer:
        if not settings.recognizer.is_file():
            raise ModelError(f"The model {settings.recognizer} is missing")
        fingerprint = _hash(settings.recognizer)
        file, own = settings.recognizer, settings
    else:
        fingerprint = _RECOGNIZER[1]
        file, own = _checked(folder, _RECOGNIZER), Faces()
    input_format = f"{own.mean}/{own.scale}/{'bgr' if own.bgr else 'rgb'}"
    name = f"{_VERSION} {_DETECTOR[1][:16]} {fingerprint[:16]} {input_format}"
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
        _forget(connection, config.library_dir)
        return
    try:
        name, same, start = _load(config, config.faces)
        end = time.monotonic() + config.faces.minutes * 60
        if deadline is not None:
            end = min(end, deadline)
        with closing(open_database(config.library_dir / DATABASE, _MIGRATIONS)) as store:
            find_all(connection, store, previews, name, start, end)
            group(connection, store, same)
    except ModelError as error:
        log.error("No faces: %s", error)
    except Exception:
        # A model that does not fit must not keep new photos away.
        log.exception("Searching for faces failed")


def _forget(connection: sqlite3.Connection, folder: Path) -> None:
    with transaction(connection):
        connection.execute("DELETE FROM face")
        connection.execute("DELETE FROM similar_group")
    for ending in ("", "-wal", "-shm"):
        (folder / f"{DATABASE}{ending}").unlink(missing_ok=True)


def find_all(
    connection: sqlite3.Connection,
    store: sqlite3.Connection,
    previews: PreviewStore,
    model: str,
    start: Callable[[], Finder],
    end: float,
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
    if not waiting:
        return
    finder = start()
    for first in range(0, len(waiting), _BATCH):
        if time.monotonic() >= end:
            log.info("%s photos are not searched for faces yet", len(waiting) - first)
            return
        found = [
            (sha256, _faces(finder, preview))
            for sha256 in waiting[first : first + _BATCH]
            if (preview := previews.preview(sha256))
        ]
        with transaction(store):
            store.executemany("INSERT INTO scan VALUES (?)", [(sha256,) for sha256, _ in found])
            store.executemany(
                """INSERT INTO face (sha256, x, y, width, height, size, score, features)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [(sha256, *face) for sha256, faces in found for face in faces],
            )


def _faces(finder: Finder, preview: bytes) -> list[tuple[Any, ...]]:
    with Image.open(io.BytesIO(preview)) as image:
        return [
            (
                *(round(value * UNIT) for value in face.box),
                face.size,
                face.score,
                face.features.astype("<f4").tobytes(),
            )
            for face in finder.find(image, _MIN_SIZE)
        ]


def group(connection: sqlite3.Connection, store: sqlite3.Connection, same: float) -> None:
    """Areas are separate: faces in private photos never influence other areas."""
    import numpy as np

    from picstead.nightly.clusters import cluster, similar_groups

    photos: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in connection.execute(
        """SELECT photo.id, area, file.sha256 FROM photo JOIN file USING (area, path)
        WHERE missing_since IS NULL AND media = 'image' ORDER BY photo.id"""
    ):
        photos[row["area"]][row["sha256"]].append(row["id"])
    rows = store.execute("SELECT * FROM face ORDER BY sha256, x, y, id").fetchall()
    found: list[tuple[Any, ...]] = []
    pairs: list[tuple[int, int, float]] = []
    first = 1  # Numbers of groups are unique in all areas.
    for area in sorted(photos):
        faces = [row for row in rows if row["sha256"] in photos[area]]
        if not faces:
            continue
        features = np.stack([np.frombuffer(row["features"], "<f4") for row in faces])
        groups = [first + number for number in cluster(features, same)]
        first += len(faces)
        sizes = np.unique(np.array(groups), return_counts=True)
        large = {int(name) for name, size in zip(*sizes, strict=True) if size >= 3}
        for face, number in zip(faces, groups, strict=True):
            place = (face["x"], face["y"], face["width"], face["height"])
            quality = face["size"] * face["score"]
            found += [(photo, *place, quality, number) for photo in photos[area][face["sha256"]]]
        if chosen := [position for position, number in enumerate(groups) if number in large]:
            pairs += similar_groups(
                features[chosen], [groups[position] for position in chosen], _SIMILAR, _MOST_SIMILAR
            )
    with transaction(connection):
        connection.execute("DELETE FROM face")
        connection.executemany("INSERT OR IGNORE INTO face VALUES (?, ?, ?, ?, ?, ?, ?)", found)
        connection.execute("DELETE FROM similar_group")
        connection.executemany("INSERT INTO similar_group VALUES (?, ?, ?)", pairs)
    log.info("%s faces in %s groups", len(found), len({row[-1] for row in found}))
