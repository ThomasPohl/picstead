"""Recognizes what photos show: a beach, a dog, a birthday cake.

Switched off by default. A model turns every photo into a list of numbers, its features.
A second model did the same with the German words of tools/words.txt when Picstead was
made, so it is not needed here. A photo gets the words with the most similar features.

The features stay in a database of their own, so that new words do not need the model again.
"""

import io
import json
import logging
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from contextlib import closing
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from PIL import Image

from picstead.config import Config
from picstead.database import open_database, transaction
from picstead.nightly.handover import Handover
from picstead.nightly.models import Model, ModelError, find, need_libraries
from picstead.nightly.progress import progress
from picstead.previews import PreviewStore
from picstead.text import search_text

if TYPE_CHECKING:
    from picstead.nightly.contentmodel import Floats

log = logging.getLogger(__name__)

DATABASE = "contents.db"
# OpenCLIP ViT-B/32, trained with LAION-2B. Licenses: docs/licenses.md
MODEL = Model(
    "https://clip-as-service.s3.us-east-2.amazonaws.com/models-436c69702d61732d53657276696365"
    "/onnx/ViT-B-32-laion2b-s34b-b79k/visual.onnx",
    "87f8c86517852321654a20652edd8e12524c5ac4d95ac2b34b7ecc9e895c8211",
    "clip_vit_b_32_laion2b_visual.onnx",
)
_BATCH = 8
# Size of the features of one picture: 512 numbers of 16 bits
_BYTES = 1024
_AT_ONCE = 5000
_MOST_WORDS = 6
# Tried with 4,000 photos of the COCO dataset: 84 % of the words are right, and 66 % of
# the larger things in the pictures are found.
MIN_SCORE = 0.265

_MIGRATIONS = (
    """
    CREATE TABLE model (name TEXT NOT NULL);
    -- One row for each content, by fingerprint of the file
    CREATE TABLE scan (
        sha256 TEXT PRIMARY KEY,
        -- Numbers of 16 bits
        features BLOB NOT NULL
    ) WITHOUT ROWID
    """,
)


class Describer(Protocol):
    def describe(self, images: Sequence[Image.Image]) -> "Floats":
        """One row of features with length 1 for each picture"""


def update(
    connection: sqlite3.Connection,
    config: Config,
    previews: PreviewStore,
    deadline: float | None,
) -> None:
    if not config.contents:
        return
    try:
        name, start = _load(config)
        end = time.monotonic() + config.contents.minutes * 60
        if deadline is not None:
            end = min(end, deadline)
        with closing(open_database(config.library_dir / DATABASE, _MIGRATIONS)) as store:
            only = config.helper is not None and config.helper.only
            describe_all(connection, store, previews, name, start, end, Handover(config), only)
            label(connection, store)
    except ModelError as error:
        log.error("No contents: %s", error)
    except Exception:
        # The other results of the run are still good.
        log.exception("Recognizing contents failed")


def _load(config: Config) -> tuple[str, Callable[[], Describer]]:
    """Name of the model and how to start it"""
    need_libraries()
    from picstead.nightly.contentmodel import ContentModel

    file = find(config.library_dir, MODEL)
    return MODEL.sha256, lambda: ContentModel(file)


def forget(connection: sqlite3.Connection, folder: Path) -> None:
    with transaction(connection):
        connection.execute("DELETE FROM content")
        connection.execute("DELETE FROM content_word")
    for ending in ("", "-wal", "-shm"):
        (folder / f"{DATABASE}{ending}").unlink(missing_ok=True)


def describe_all(
    connection: sqlite3.Connection,
    store: sqlite3.Connection,
    previews: PreviewStore,
    model: str,
    start: Callable[[], Describer],
    end: float,
    handed: Handover,
    only_helper: bool = False,
) -> None:
    """Describe all new photos, the newest first."""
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
    ready: dict[str, bytes] = {}
    for sha256 in waiting:
        if time.monotonic() >= end:
            break
        if result := handed.contents(sha256, model, _BYTES):
            ready[sha256] = result
    with transaction(store):
        store.executemany("INSERT INTO scan (sha256, features) VALUES (?, ?)", ready.items())
    waiting = [sha256 for sha256 in waiting if sha256 not in ready]
    if not waiting or only_helper:
        return
    describer = start()
    progress.step("contents", len(waiting))
    for first in range(0, len(waiting), _BATCH):
        progress.done(first)
        if time.monotonic() >= end:
            log.info("The contents of %s photos are not known yet", len(waiting) - first)
            return
        found = {
            sha256: _picture(tile)
            for sha256 in waiting[first : first + _BATCH]
            if (tile := previews.tile(sha256))
        }
        if not found:
            continue
        features = describer.describe(list(found.values())).astype("<f2")
        with transaction(store):
            store.executemany(
                "INSERT INTO scan (sha256, features) VALUES (?, ?)",
                [(sha256, row.tobytes()) for sha256, row in zip(found, features, strict=True)],
            )


def _picture(tile: bytes) -> Image.Image:
    with Image.open(io.BytesIO(tile)) as image:
        return image.convert("RGB")


def label(connection: sqlite3.Connection, store: sqlite3.Connection) -> None:
    """Choose the words for all photos."""
    import numpy as np

    data = resources.files("picstead").joinpath("data")
    words: list[dict[str, Any]] = json.loads(data.joinpath("words.json").read_text("utf-8"))
    with data.joinpath("words.npy").open("rb") as file:
        table = np.load(file, allow_pickle=False).astype(np.float32)
    weights, offsets = table[:, :-1], table[:, -1]

    photos: defaultdict[str, list[str]] = defaultdict(list)
    for row in connection.execute(
        """SELECT photo.id, file.sha256 FROM photo JOIN file USING (area, path)
        WHERE missing_since IS NULL AND media = 'image'"""
    ):
        photos[row["sha256"]].append(row["id"])
    found: list[tuple[str, str]] = []
    rows = store.execute("SELECT sha256, features FROM scan ORDER BY sha256")
    while part := rows.fetchmany(_AT_ONCE):
        features = np.stack([np.frombuffer(row["features"], "<f2") for row in part])
        scores = features.astype(np.float32) @ weights.T + offsets
        best = np.argsort(-scores, axis=1)[:, :_MOST_WORDS]
        for position, row in enumerate(part):
            for word in best[position]:
                if scores[position, word] >= MIN_SCORE:
                    name = words[word]["name"]
                    found += [(photo, name) for photo in photos.get(row["sha256"], ())]
    with transaction(connection):
        connection.execute("DELETE FROM content")
        connection.execute("DELETE FROM content_word")
        connection.executemany("INSERT INTO content (photo, word) VALUES (?, ?)", found)
        connection.executemany(
            "INSERT INTO content_word (name, search) VALUES (?, ?)",
            [
                (word["name"], search_text([word["name"], *word["others"], *word["english"]]))
                for word in words
            ],
        )
    log.info("%s words for %s photos", len(found), len({photo for photo, _ in found}))
