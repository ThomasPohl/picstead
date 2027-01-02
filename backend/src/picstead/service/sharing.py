"""Links to single albums for people without an account.

Guests never reach this service. It copies the previews of a shared album into a folder, and
`picstead share` shows only what is there, see guests.py. It is the only part that may be
reachable from the internet, and it can read nothing but this folder.
"""

import hashlib
import json
import logging
import secrets
import shutil
import sqlite3
import struct
import threading
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from picstead.areas import AreaStore
from picstead.config import Config, ConfigError, Sharing
from picstead.library import UNDATED, open_snapshot
from picstead.previews import PreviewStore
from picstead.service import accounts, albums, changes

log = logging.getLogger(__name__)

_INTERVAL = 60  # seconds
MOST_PHOTOS = 2000
MIN_PASSWORD = 6
# The run and the databases need space as well.
_FREE_SPACE = 1 << 30
# Turned clockwise, as the value of the field "Orientation"
_ORIENTATION = {90: 6, 180: 3, 270: 8}


class NothingToShare(Exception):
    """The album has no photos that could be shown."""


class NoSpace(Exception):
    """The previews do not fit on the disk."""


def key_of(token: str) -> str:
    """The name of a link in the folder. Whoever reads the folder does not learn the link."""
    return hashlib.sha256(token.encode()).hexdigest()[:32]


def find(
    connection: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    areas: Sequence[str],
    settings: Sharing,
) -> list[dict[str, Any]]:
    """All links to albums of these areas, whoever made them"""
    known = {album["id"]: album for album in albums.find(snapshot, areas)}
    rows = connection.execute("SELECT * FROM share ORDER BY created_at DESC, id").fetchall()
    return [
        {
            "id": row["id"],
            "album": row["album"],
            "name": known[row["album"]]["name"],
            "user": row["user"],
            "until": row["until"],
            "password": row["password"] is not None,
            "details": bool(row["details"]),
            "address": f"{settings.address}/s/{row['token']}",
        }
        for row in rows
        if row["album"] in known and row["until"] > _now()
    ]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def turned(image: bytes, rotation: int) -> bytes:
    """Says in a JPEG without metadata how browsers have to turn it. The pixels stay."""
    value = _ORIENTATION.get(rotation)
    if value is None or image[:2] != b"\xff\xd8":
        return image
    # One directory with one entry: orientation, a single number of 16 bits
    exif = b"Exif\0\0MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, value, 0, 0)
    return image[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + image[2:]


class Sharer:
    """Keeps the folder for guests up to date."""

    def __init__(self, config: Config, settings: Sharing, areas: AreaStore) -> None:
        self._config = config
        self._folder = settings.folder
        self._areas = areas
        self._previews = PreviewStore(config.library_dir)
        self._lock = threading.Lock()
        self._failed = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._work, name="sharing", daemon=True)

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
        """Photos that somebody has added or removed since. Ends links whose time is over."""
        try:
            with closing(accounts.open_accounts(self._config.service_dir)) as connection:
                connection.execute("DELETE FROM share WHERE until <= ?", (_now(),))
                with self._lock:
                    self._write_all(connection)
            self._failed = False
        except (OSError, sqlite3.Error, ConfigError, NoSpace) as error:
            if not self._failed:
                log.warning("Cannot update the shared albums: %s", error)
            self._failed = True

    def add(
        self,
        connection: sqlite3.Connection,
        *,
        id: str,
        user: str,
        album: str,
        days: int,
        password: str | None,
        details: bool,
    ) -> None:
        """Sending the same again has no effect."""
        if connection.execute("SELECT 1 FROM share WHERE id = ?", (id,)).fetchone():
            return
        until = datetime.now(UTC) + timedelta(days=days)
        row = {
            "id": id,
            "token": secrets.token_urlsafe(24),
            "user": user,
            "album": album,
            "created_at": _now(),
            "until": until.isoformat(timespec="seconds"),
            "password": accounts.hash_password(password) if password else None,
            "details": details,
            "secret": secrets.token_hex(32),
        }
        key = key_of(str(row["token"]))
        with self._lock:
            try:
                with self._snapshot() as snapshot:
                    if snapshot is None or not self._write(snapshot, row, self._allowed(user)):
                        raise NothingToShare
                # Last, so that a link in the list always works
                connection.execute(
                    """INSERT INTO share (id, token, user, album, created_at, until, password,
                        details, secret)
                    VALUES (:id, :token, :user, :album, :created_at, :until, :password, :details,
                        :secret)""",
                    row,
                )
            except BaseException:
                self._remove(key)
                raise

    def end(self, connection: sqlite3.Connection, id: str) -> None:
        with self._lock:
            row = connection.execute("SELECT token FROM share WHERE id = ?", (id,)).fetchone()
            if row:
                connection.execute("DELETE FROM share WHERE id = ?", (id,))
                self._remove(key_of(row["token"]))

    @contextmanager
    def _snapshot(self) -> Iterator[sqlite3.Connection | None]:
        with open_snapshot(self._config.library_dir) as snapshot:
            if snapshot is not None:
                changes.attach(snapshot, self._config.service_dir)
            yield snapshot

    def _allowed(self, user: str) -> list[str]:
        return [area.id for area in self._areas.for_user(user)]

    def _write_all(self, connection: sqlite3.Connection) -> None:
        # Somebody who may no longer change or see an area does not share it either.
        rows = connection.execute(
            "SELECT share.* FROM share JOIN user ON user.name = share.user WHERE user.edits = 1"
        ).fetchall()
        written = set()
        if rows:
            with self._snapshot() as snapshot:
                if snapshot is None:
                    return
                for row in rows:
                    if self._write(snapshot, row, self._allowed(row["user"])):
                        written.add(key_of(row["token"]))
        if self._folder.is_dir():
            for key in {file.name[:32] for file in self._folder.iterdir()} - written:
                self._remove(key)

    def _remove(self, key: str) -> None:
        # The list first. Without it, nobody gets the rest any more.
        (self._folder / f"{key}.json").unlink(missing_ok=True)
        for file in self._folder.glob(f"{key}*"):
            file.unlink(missing_ok=True)

    def _write(self, snapshot: sqlite3.Connection, share: Any, areas: Sequence[str]) -> bool:
        """Returns whether there is anything to see."""
        album = next(iter(albums.find(snapshot, areas, share["album"])), None)
        if album is None:
            return False
        self._folder.mkdir(parents=True, exist_ok=True)
        key = key_of(share["token"])
        known = {file.name for file in self._folder.glob(f"{key}-*.jpg")}
        files: set[str] = set()
        photos = []
        for photo in albums.images(snapshot, areas, share["album"])[:MOST_PHOTOS]:
            # Does not tell which original it is, and changes whenever the picture does.
            source = f"{share['secret']}/{photo['sha256']}/{photo['rotation']}"
            name = hashlib.sha256(source.encode()).hexdigest()[:32]
            pair = (f"{key}-{name}-small.jpg", f"{key}-{name}.jpg")
            if pair[0] in files:
                continue  # an exact duplicate
            if not known.issuperset(pair):
                contents = (
                    self._previews.tile(photo["sha256"]),
                    self._previews.preview(photo["sha256"]),
                )
                if not all(contents):
                    continue
                for file, content in zip(pair, contents, strict=True):
                    self._save(file, turned(content, photo["rotation"]))
            files.update(pair)
            size = [photo["width"], photo["height"]]
            entry = {
                "name": name,
                "size": size[::-1] if photo["rotation"] % 180 else size,
                "color": photo["color"],
            }
            if share["details"]:
                dated = photo["taken_at"] != UNDATED
                entry["date"] = photo["taken_at"] if dated else None
                entry["text"] = photo["text"]
            photos.append(entry)
        if not photos:
            return False
        content = json.dumps(
            {
                "name": album["name"],
                "until": share["until"],
                "password": share["password"],
                "secret": share["secret"],
                "photos": photos,
            }
        ).encode()
        listing = self._folder / f"{key}.json"
        if not listing.is_file() or listing.read_bytes() != content:
            self._save(listing.name, content)
        for old in known - files:
            (self._folder / old).unlink(missing_ok=True)
        return True

    def _save(self, name: str, content: bytes) -> None:
        if shutil.disk_usage(self._folder).free < _FREE_SPACE:
            raise NoSpace("The disk is almost full")
        file: Path = self._folder / name
        draft = file.with_name(f"{name}.new")
        draft.write_bytes(content)
        # The program for guests runs as another user, whose group owns the folder.
        draft.chmod(0o640)
        draft.replace(file)
