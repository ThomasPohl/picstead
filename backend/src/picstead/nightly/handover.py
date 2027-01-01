"""Work that another computer did in advance, for example a PC.

The other computer makes a run of its own (`picstead assist`) and puts the results into a
folder that this device can only read. There is one file for each content, named after its
fingerprint, so results can never end up with the wrong photo. Where nothing is there, the
run does the work itself.

The folder is another way in, so everything from it is checked like a photo of a stranger.
"""

import base64
import io
import json
import logging
import math
import os
import re
import sqlite3
import time
import zipfile
from collections.abc import Iterator
from contextlib import closing
from functools import cached_property
from pathlib import Path
from typing import Any

from PIL import Image

from picstead.config import Config
from picstead.database import open_database, transaction
from picstead.library import open_library
from picstead.nightly import analyzer
from picstead.nightly.analyzer import PREVIEW_EDGE, TILE_EDGE, Facts, clean_text
from picstead.nightly.progress import progress
from picstead.previews import Images, PreviewStore

log = logging.getLogger(__name__)

SENT = "handed-over.db"
_NAME = re.compile(r"([0-9a-f]{64})\.(zip|mp4)(\.new)?")
_COLOR = re.compile(r"[0-9a-f]{6}")
_DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")
_CLAIMS = frozenset(
    {
        *(("taken_at", source) for source in ("exif", "video", "container")),
        *(("camera", source) for source in ("exif", "video")),
        ("utc_offset", "exif"),
        ("photographer", "exif"),
        ("position", "gps"),
    }
)
_MOST_JSON = 5_000_000
_MOST_IMAGE = 100_000_000
_MOST_FACES = 500
_MOST_ENTRIES = 2000
# Long enough for the device to pick everything up, even after a holiday
_KEEP_SECONDS = 30 * 86400

_MIGRATIONS = (
    """
    -- What is in the folder or was there, by fingerprint
    CREATE TABLE sent (sha256 TEXT PRIMARY KEY, parts TEXT NOT NULL) WITHOUT ROWID
    """,
)

FaceRow = tuple[int, int, int, int, float, float, bytes]


class Handover:
    """The results that are ready, as the nightly run sees them"""

    def __init__(self, config: Config) -> None:
        self._folder = config.helper.folder if config.helper else None

    @cached_property
    def _ready(self) -> dict[str, set[str]]:
        ready: dict[str, set[str]] = {"zip": set(), "mp4": set()}
        if self._folder is None:
            return ready
        try:
            for entry in _entries(self._folder):
                name = _NAME.fullmatch(entry.name)
                if name and not name[3] and entry.is_file(follow_symlinks=False):
                    ready[name[2]].add(name[1])
        except OSError as error:
            log.warning("The folder of the helper is not available: %s", error.strerror)
        return ready

    def bundle(self, sha256: str) -> Path | None:
        return self._find(sha256, "zip")

    def video(self, sha256: str) -> Path | None:
        return self._find(sha256, "mp4")

    def _find(self, sha256: str, kind: str) -> Path | None:
        if self._folder is None or sha256 not in self._ready[kind]:
            return None
        return _place(self._folder, sha256, kind)

    def faces(self, sha256: str, model: str) -> list[FaceRow] | None:
        """Nothing if there is no usable result of this model"""
        found = self._part(sha256, "faces.json")
        try:
            if found is None or found["model"] != model:
                return None
            return [_face(row) for row in found["faces"][:_MOST_FACES]]
        except (ValueError, KeyError, TypeError) as error:
            self._refuse(sha256, error)
            return None

    def contents(self, sha256: str, model: str, size: int) -> bytes | None:
        """Features of the picture. `size` is their number of bytes."""
        found = self._part(sha256, "contents.json")
        try:
            if found is None or found["model"] != model:
                return None
            return _features(found["features"], "<f2", size)
        except (ValueError, KeyError, TypeError) as error:
            self._refuse(sha256, error)
            return None

    def metadata(self, sha256: str, version: int) -> list[tuple[str, str, str]] | None:
        found = self._part(sha256, "metadata.json")
        try:
            if found is None or found["version"] != version:
                return None
            entries = []
            for section, name, value in found["entries"][:_MOST_ENTRIES]:
                entries.append((str(section)[:200], str(name)[:200], str(value)[:5000]))
            return entries
        except (ValueError, KeyError, TypeError) as error:
            self._refuse(sha256, error)
            return None

    def _part(self, sha256: str, name: str) -> Any:
        path = self.bundle(sha256)
        if path is None:
            return None
        try:
            with zipfile.ZipFile(path) as bundle:
                return _json(bundle, name)
        except (OSError, ValueError, zipfile.BadZipFile, RecursionError) as error:
            self._refuse(sha256, error)
            return None

    def _refuse(self, sha256: str, error: Exception) -> None:
        log.warning("Result %s of the helper is not usable: %s", sha256[:12], type(error).__name__)


def read_bundle(path: Path) -> Facts | None:
    """Facts and previews. Runs in the image worker, because it opens the pictures."""
    with zipfile.ZipFile(path) as bundle:
        raw = _json(bundle, "facts.json")
        if raw is None or raw["analyzer"] != analyzer.VERSION:
            return None
        facts = _facts(raw)
        full = _member(bundle, "full.jpg", _MOST_IMAGE)
        facts.images = Images(
            _picture(_member(bundle, "tile.jpg", _MOST_IMAGE), TILE_EDGE),
            _picture(_member(bundle, "preview.jpg", _MOST_IMAGE), PREVIEW_EDGE),
            full and _picture(full, None),
        )
        return facts


def _json(bundle: zipfile.ZipFile, name: str) -> Any:
    content = _member(bundle, name, _MOST_JSON)
    return None if content is None else json.loads(content)


def _member(bundle: zipfile.ZipFile, name: str, limit: int) -> bytes | None:
    try:
        entry = bundle.getinfo(name)
    except KeyError:
        return None
    # Our own bundles are never compressed, so small files cannot grow without limit.
    if entry.compress_type != zipfile.ZIP_STORED or entry.file_size > limit:
        raise ValueError(f"{name} is not as expected")
    return bundle.read(entry)


def _picture(content: bytes | None, edge: int | None) -> bytes:
    if content is None:
        raise ValueError("A picture is missing")
    with Image.open(io.BytesIO(content), formats=("JPEG",)) as image:
        if edge:
            if max(image.size) > edge:
                raise ValueError("A picture is too large")
            image.load()
    return content


def _facts(raw: dict[str, Any]) -> Facts:
    facts = Facts(
        width=_number(raw["width"], 1, 1_000_000, int),
        height=_number(raw["height"], 1, 1_000_000, int),
        latitude=_number(raw["latitude"], -90, 90, float),
        longitude=_number(raw["longitude"], -180, 180, float),
        duration=_number(raw["duration"], 0, 1_000_000, float),
        playable=raw["playable"] if raw["playable"] is None else bool(raw["playable"]),
        color=str(raw["color"]),
    )
    if not _COLOR.fullmatch(facts.color or ""):
        raise ValueError("The color is not valid")
    if (facts.latitude is None) != (facts.longitude is None):
        raise ValueError("The position is not complete")
    for name, source, text in raw["claims"]:
        value = clean_text(text)
        if (name, source) not in _CLAIMS or value is None:
            raise ValueError("A claim is not known")
        if name == "taken_at" and not _DATE.fullmatch(value):
            raise ValueError("A date is not valid")
        facts.claims[name, source] = value
    return facts


def _number(value: Any, least: float, most: float, kind: type) -> Any:
    if value is None:
        return None
    number = kind(value)
    if not least <= number <= most:  # also refuses NaN
        raise ValueError("A number is out of range")
    return number


def _face(row: Any) -> FaceRow:
    from picstead.nightly.faces import UNIT

    x, y, width, height, size, score, features = row
    return (
        _number(int(x), -UNIT, 2 * UNIT, int),
        _number(int(y), -UNIT, 2 * UNIT, int),
        _number(int(width), 1, 2 * UNIT, int),
        _number(int(height), 1, 2 * UNIT, int),
        _number(float(size), 0, 1e6, float),
        _number(float(score), 0, 1.01, float),
        _features(features, "<f4", None),
    )


def _features(text: str, kind: str, size: int | None) -> bytes:
    import numpy as np

    content = base64.b64decode(text, validate=True)
    if len(content) != size if size else not 256 <= len(content) <= 16384:
        raise ValueError("The features have another size")
    length = float(np.linalg.norm(np.frombuffer(content, kind).astype(np.float32)))
    if not math.isclose(length, 1, abs_tol=0.02):
        raise ValueError("The features are not valid")
    return content


def hand_over(config: Config, *, again: bool = False) -> int:
    """On the other computer: put all new results into the folder. Returns their number."""
    assert config.helper  # noqa: S101
    folder = config.helper.folder
    with (
        closing(open_library(config.library_dir)) as library,
        closing(open_database(config.library_dir / SENT, _MIGRATIONS)) as store,
        closing(_Results(config, library)) as results,
    ):
        if again:
            store.execute("DELETE FROM sent")
        sent = {row["sha256"]: row["parts"] for row in store.execute("SELECT * FROM sent")}
        rows = library.execute(
            """SELECT * FROM file WHERE analyzer = ? AND error IS NULL AND color IS NOT NULL
            GROUP BY sha256 ORDER BY max(taken_at) DESC""",
            (analyzer.VERSION,),
        ).fetchall()
        new = 0
        progress.step("hand-over", len(rows))
        for number, row in enumerate(rows):
            progress.done(number)
            sha256 = row["sha256"]
            parts = results.parts(row)
            if parts and sent.get(sha256) != parts:
                results.write(row, folder)
                with transaction(store):
                    store.execute("INSERT OR REPLACE INTO sent VALUES (?, ?)", (sha256, parts))
                new += 1
    _clean(folder)
    log.info("Handed over the results for %s files", new)
    return new


class _Results:
    def __init__(self, config: Config, library: sqlite3.Connection) -> None:
        from picstead import metadata
        from picstead.nightly import contents, faces

        self._library = library
        self._previews = PreviewStore(config.library_dir)
        self._faces = _database(config.library_dir / faces.DATABASE)
        self._contents = _database(config.library_dir / contents.DATABASE)
        self._metadata = _database(config.library_dir / metadata.DATABASE)
        self._versions = (_model(self._faces), _model(self._contents), str(metadata.VERSION))

    def close(self) -> None:
        for store in (self._faces, self._contents, self._metadata):
            if store:
                store.close()

    def parts(self, row: sqlite3.Row) -> str:
        """Names what there is, so that a later and more complete result is sent again"""
        sha256 = row["sha256"]
        if not self._previews.exists(sha256):
            return ""
        known = [f"facts {analyzer.VERSION}"]
        for name, store, table, version in (
            ("faces", self._faces, "scan", self._versions[0]),
            ("contents", self._contents, "scan", self._versions[1]),
            ("metadata", self._metadata, "metadata", self._versions[2]),
        ):
            if store and _one(store, table, sha256):
                known.append(f"{name} {version}")
        if row["playable"] == 0 and self._previews.video(sha256):
            known.append("video")
        return ", ".join(known)

    def write(self, row: sqlite3.Row, folder: Path) -> None:
        sha256 = row["sha256"]
        claims = self._library.execute(
            "SELECT field, source, value FROM claim WHERE area = ? AND path = ?",
            (row["area"], row["path"]),
        )
        facts = {
            "analyzer": row["analyzer"],
            **{
                name: row[name]
                for name in (
                    *("width", "height", "latitude", "longitude", "color", "duration"),
                    "playable",
                )
            },
            "claims": [list(claim) for claim in claims if tuple(claim)[:2] in _CLAIMS],
        }
        files: dict[str, bytes] = {
            "facts.json": _dump(facts),
            "tile.jpg": self._previews.tile(sha256),
            "preview.jpg": self._previews.preview(sha256),
        }
        if full := self._previews.full(sha256):
            files["full.jpg"] = full.read_bytes()
        if self._faces and _one(self._faces, "scan", sha256):
            found = self._faces.execute("SELECT * FROM face WHERE sha256 = ?", (sha256,))
            rows = [
                [
                    *(face[name] for name in ("x", "y", "width", "height", "size", "score")),
                    base64.b64encode(face["features"]).decode(),
                ]
                for face in found
            ]
            files["faces.json"] = _dump({"model": self._versions[0], "faces": rows})
        if self._contents and (one := _one(self._contents, "scan", sha256)):
            features = base64.b64encode(one["features"]).decode()
            files["contents.json"] = _dump({"model": self._versions[1], "features": features})
        if self._metadata and (one := _one(self._metadata, "metadata", sha256)):
            entries = {"version": one["version"], "entries": json.loads(one["entries"])}
            files["metadata.json"] = _dump(entries)
        content = io.BytesIO()
        with zipfile.ZipFile(content, "w", zipfile.ZIP_STORED) as bundle:
            for name, data in files.items():
                bundle.writestr(name, data)
        if row["playable"] == 0 and (video := self._previews.video(sha256)):
            _put(_place(folder, sha256, "mp4"), video)
        _put(_place(folder, sha256, "zip"), content.getvalue())


def _put(target: Path, content: bytes | Path) -> None:
    """The file appears under its name only once it is complete."""
    target.parent.mkdir(exist_ok=True)
    draft = target.with_name(f"{target.name}.new")
    try:
        if isinstance(content, bytes):
            draft.write_bytes(content)
        else:
            with content.open("rb") as source, draft.open("wb") as file:
                while part := source.read(1 << 20):
                    file.write(part)
        draft.replace(target)
    finally:
        draft.unlink(missing_ok=True)


def _clean(folder: Path) -> None:
    """Only files with our names, and only old ones"""
    oldest = time.time() - _KEEP_SECONDS
    for entry in _entries(folder):
        if _NAME.fullmatch(entry.name) and entry.stat().st_mtime < oldest:
            Path(entry.path).unlink(missing_ok=True)


def _entries(folder: Path) -> Iterator[os.DirEntry[str]]:
    for part in list(os.scandir(folder)):
        if re.fullmatch(r"[0-9a-f]{2}", part.name) and part.is_dir(follow_symlinks=False):
            yield from list(os.scandir(part.path))


def _place(folder: Path, sha256: str, kind: str) -> Path:
    return folder / sha256[:2] / f"{sha256}.{kind}"


def _database(path: Path) -> sqlite3.Connection | None:
    if not path.exists():
        return None
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def _model(store: sqlite3.Connection | None) -> str:
    row = store and store.execute("SELECT name FROM model").fetchone()
    return str(row["name"]) if row else ""


def _one(store: sqlite3.Connection, table: str, sha256: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = store.execute(
        f"SELECT * FROM {table} WHERE sha256 = ?",  # noqa: S608
        (sha256,),
    ).fetchone()
    return row


def _dump(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode()
