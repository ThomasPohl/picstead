"""The library: main database of the nightly run and its published snapshots.

Only the nightly run writes here. The service never opens the main database. It
reads a snapshot, which is a complete copy that becomes visible in one step.
"""

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from picstead.albums import Album, album_of
from picstead.conflicts import contradict
from picstead.database import open_database, transaction
from picstead.estimates import estimate_places
from picstead.text import folder_text

DATABASE = "library.db"
SNAPSHOTS = "published"
POINTER = "current.json"
# Stands for the time of photos without one. Sorts below every real date.
UNDATED = "0000-00"
# Order of the timeline. Photos without a date come last. Those with the same date but without
# a time are sorted folder by folder.
NEWEST_FIRST = "taken_at DESC, CASE WHEN length(taken_at) < 11 THEN path END, timeline.id DESC"
_KEEP_SNAPSHOTS = 2

MIGRATIONS = (
    """
    -- What the last scan found at a path. Can be rebuilt from the files at any time.
    CREATE TABLE file (
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        analyzer INTEGER NOT NULL,
        media TEXT NOT NULL CHECK (media IN ('image', 'video')),
        width INTEGER,
        height INTEGER,
        taken_at TEXT,
        taken_source TEXT,
        latitude REAL,
        longitude REAL,
        camera TEXT,
        error TEXT,
        PRIMARY KEY (area, path)
    ) WITHOUT ROWID;

    -- Every statement about a file together with its source, so that the app can
    -- show contradictions instead of hiding them.
    CREATE TABLE claim (
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        field TEXT NOT NULL,
        source TEXT NOT NULL,
        value TEXT NOT NULL,
        PRIMARY KEY (area, path, field, source),
        FOREIGN KEY (area, path) REFERENCES file (area, path) ON DELETE CASCADE
    ) WITHOUT ROWID;

    -- The permanent identity of a photo. Fingerprint and path only describe it:
    -- exact duplicates share a fingerprint, and paths change.
    CREATE TABLE photo (
        id TEXT PRIMARY KEY,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        first_seen TEXT NOT NULL,
        missing_since TEXT
    ) WITHOUT ROWID;
    CREATE INDEX photo_path ON photo (area, path);

    CREATE TABLE run (
        id INTEGER PRIMARY KEY,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        state TEXT NOT NULL CHECK (state IN ('running', 'ok', 'partial', 'failed')),
        report TEXT
    )
    """,
    """
    -- Average color, shown until the tile is loaded. Set exactly if there are previews.
    ALTER TABLE file ADD COLUMN color TEXT;
    CREATE INDEX file_content ON file (sha256);

    -- All visible photos in display order. Rebuilt by every run, so that the
    -- service can answer from one table without sorting.
    CREATE TABLE timeline (
        area TEXT NOT NULL,
        taken_at TEXT NOT NULL,
        id TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        media TEXT NOT NULL,
        color TEXT,
        PRIMARY KEY (area, taken_at, id)
    ) WITHOUT ROWID
    """,
    """
    -- The size lets the app reserve the right frame before a photo is loaded.
    ALTER TABLE timeline ADD COLUMN width INTEGER;
    ALTER TABLE timeline ADD COLUMN height INTEGER;
    CREATE INDEX timeline_id ON timeline (id)
    """,
    """
    -- Towns with at least one photo. The number is the one of GeoNames.
    CREATE TABLE place (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        country TEXT NOT NULL,
        search TEXT NOT NULL
    );
    -- NULL: not looked up yet, 0: no town nearby.
    ALTER TABLE file ADD COLUMN place INTEGER;
    ALTER TABLE timeline ADD COLUMN place INTEGER;
    -- Folder names, prepared for the search like place.search.
    ALTER TABLE timeline ADD COLUMN folders TEXT NOT NULL DEFAULT ''
    """,
    """
    ALTER TABLE timeline ADD COLUMN camera TEXT;
    -- Where the time comes from.
    ALTER TABLE timeline ADD COLUMN taken_source TEXT;
    -- Finds exact duplicates.
    CREATE INDEX timeline_content ON timeline (area, sha256)
    """,
    """
    ALTER TABLE file ADD COLUMN duration REAL;
    -- Only for videos: 0 if browsers do not know the format.
    ALTER TABLE file ADD COLUMN playable INTEGER;
    ALTER TABLE timeline ADD COLUMN duration REAL
    """,
    """
    -- Rough shape of an image as 64 bits, to find similar ones. See nightly/stacks.py.
    ALTER TABLE file ADD COLUMN look TEXT;
    -- Photos of the same moment. A stack is named after its first photo.
    CREATE TABLE stack (
        photo TEXT PRIMARY KEY,
        stack TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    -- The date of a file is often the day it was copied, so it no longer counts.
    UPDATE file SET taken_at = NULL, taken_source = NULL WHERE taken_source = 'file';
    -- Orders photos without a date.
    ALTER TABLE timeline ADD COLUMN path TEXT NOT NULL DEFAULT ''
    """,
    """
    -- See nightly/sharpness.py. NULL: not measured yet, or too small.
    ALTER TABLE file ADD COLUMN sharpness REAL
    """,
    """
    -- Whether two contents show the same picture. See nightly/versions.py.
    CREATE TABLE comparison (
        first TEXT NOT NULL,
        second TEXT NOT NULL,
        same INTEGER NOT NULL,
        PRIMARY KEY (first, second)
    ) WITHOUT ROWID;
    -- Photos that exist in several versions. The original is the largest one and has a row too.
    CREATE TABLE version (
        photo TEXT PRIMARY KEY,
        original TEXT NOT NULL
    ) WITHOUT ROWID;
    CREATE INDEX version_original ON version (original)
    """,
    """
    -- Rebuilt by every run together with the timeline. See albums.py.
    CREATE TABLE album (
        id TEXT PRIMARY KEY,
        area TEXT NOT NULL,
        folder TEXT NOT NULL,
        name TEXT NOT NULL,
        date TEXT
    ) WITHOUT ROWID;
    ALTER TABLE timeline ADD COLUMN album TEXT;
    CREATE INDEX timeline_album ON timeline (album)
    """,
    """
    -- Picture and video of a Live Photo, both as numbers of photos. See nightly/live.py.
    CREATE TABLE live (
        photo TEXT PRIMARY KEY,
        video TEXT NOT NULL UNIQUE
    ) WITHOUT ROWID;
    -- The video of a Live Photo has no entry of its own.
    ALTER TABLE timeline ADD COLUMN live TEXT
    """,
    """
    -- Whether the sources of the date contradict each other. See conflicts.py.
    ALTER TABLE timeline ADD COLUMN conflict INTEGER NOT NULL DEFAULT 0
    """,
    """
    -- Faces in photos, see nightly/faces.py. Places are parts of 10000 of width and height.
    -- Each group belongs to one area. Its number is only valid until the next run.
    CREATE TABLE face (
        photo TEXT NOT NULL,
        x INTEGER NOT NULL,
        y INTEGER NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        quality REAL NOT NULL,
        number INTEGER NOT NULL,
        PRIMARY KEY (photo, x, y)
    ) WITHOUT ROWID;
    CREATE TABLE similar_group (
        number INTEGER NOT NULL,
        other INTEGER NOT NULL,
        similarity REAL NOT NULL,
        PRIMARY KEY (number, other)
    ) WITHOUT ROWID
    """,
    """
    -- Whether the place is only a guess, see estimates.py.
    ALTER TABLE timeline ADD COLUMN estimated INTEGER NOT NULL DEFAULT 0
    """,
    """
    -- Who took the photo, according to the file
    ALTER TABLE timeline ADD COLUMN artist TEXT
    """,
    """
    -- The photo with the highest number is the cover, unless somebody chose another.
    ALTER TABLE stack ADD COLUMN rank INTEGER NOT NULL DEFAULT 0
    """,
    """
    -- What photos show, see nightly/contents.py.
    CREATE TABLE content (
        photo TEXT NOT NULL,
        word TEXT NOT NULL,
        PRIMARY KEY (photo, word)
    ) WITHOUT ROWID;
    CREATE INDEX content_word_photo ON content (word);
    -- All known words, with others for the same thing. Like place.search
    CREATE TABLE content_word (
        name TEXT PRIMARY KEY,
        search TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    -- What photos of meters show, by fingerprint of the file. See nightly/meters.py.
    CREATE TABLE reading (
        sha256 TEXT PRIMARY KEY,
        version INTEGER NOT NULL,
        -- NULL: not recognized, for all of these
        kind TEXT,
        value TEXT,
        register TEXT,
        meter TEXT,
        sure INTEGER NOT NULL
    ) WITHOUT ROWID
    """,
    """
    -- Texts in the files, see nightly/captions.py. One row for each file somebody looked into.
    CREATE TABLE caption (
        sha256 TEXT PRIMARY KEY,
        version INTEGER NOT NULL,
        text TEXT,
        -- Like place.search, also with keywords
        search TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    -- Requests to sort photos into folders, and every single file. See nightly/moving.py.
    CREATE TABLE sort_request (
        number INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        area TEXT NOT NULL,
        -- Why the rest has to wait
        blocked TEXT,
        finished_at TEXT
    );
    CREATE TABLE sort_move (
        request TEXT NOT NULL,
        number INTEGER NOT NULL,
        -- Files with the same photo move together.
        photo TEXT NOT NULL,
        path TEXT NOT NULL,
        new_path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('planned', 'done', 'failed')),
        problem TEXT,
        PRIMARY KEY (request, number)
    ) WITHOUT ROWID;
    -- Folders that sorting has made. Empty ones go away again.
    CREATE TABLE made_folder (
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        PRIMARY KEY (area, path)
    ) WITHOUT ROWID
    """,
    """
    -- Requests to delete files in the trash, and every single file. See nightly/emptying.py.
    CREATE TABLE trash_request (
        number INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        area TEXT NOT NULL,
        -- Why the rest has to wait
        blocked TEXT,
        finished_at TEXT
    );
    CREATE TABLE trash_file (
        request TEXT NOT NULL,
        number INTEGER NOT NULL,
        photo TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('planned', 'deleting', 'done', 'failed')),
        problem TEXT,
        PRIMARY KEY (request, number)
    ) WITHOUT ROWID;
    CREATE INDEX trash_file_photo ON trash_file (photo)
    """,
    """
    -- Exports from a cloud, see nightly/import_check.py
    CREATE TABLE import_export (
        area TEXT NOT NULL,
        name TEXT NOT NULL,
        -- Photos and videos, and how many of them the run has read so far
        total INTEGER NOT NULL,
        checked INTEGER NOT NULL,
        -- Archives that nobody has unpacked yet
        packed INTEGER NOT NULL,
        -- Number of files in other formats, by their ending. They are not copied.
        unknown TEXT NOT NULL DEFAULT '{}',
        -- Stands for everything an import would bring. Empty until all files are read.
        digest TEXT NOT NULL DEFAULT '',
        -- What the results are based on
        state TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (area, name)
    ) WITHOUT ROWID;
    CREATE TABLE import_file (
        number INTEGER PRIMARY KEY,
        area TEXT NOT NULL,
        export TEXT NOT NULL,
        path TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        result TEXT NOT NULL,
        -- The smaller photo in the library, if this one is better
        same_as TEXT,
        -- Where it would go. Another name is used if that one is taken.
        target TEXT,
        state TEXT NOT NULL CHECK (state IN ('checked', 'planned', 'copying', 'copied', 'done')),
        new_path TEXT,
        request TEXT,
        UNIQUE (area, export, path)
    );
    CREATE INDEX import_file_request ON import_file (request, state);
    CREATE TABLE import_request (
        number INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        area TEXT NOT NULL,
        export TEXT NOT NULL,
        files INTEGER NOT NULL DEFAULT 0,
        copied INTEGER NOT NULL DEFAULT 0,
        -- Number of files that were not copied, by reason
        problems TEXT NOT NULL DEFAULT '{}',
        blocked TEXT,
        finished_at TEXT
    );
    -- What an export says about a photo besides what is in the photo itself
    CREATE TABLE told (
        area TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        taken_at TEXT,
        latitude REAL,
        longitude REAL,
        PRIMARY KEY (area, sha256)
    ) WITHOUT ROWID;
    -- Helps to recognize smaller versions of photos that were deleted for good
    CREATE TABLE deleted_look (
        area TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        look TEXT NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        taken_at TEXT NOT NULL,
        PRIMARY KEY (area, sha256)
    ) WITHOUT ROWID
    """,
    """
    -- Faces with a correction by hand that made the run divide a group, by the new group.
    -- Its name is the one of these faces.
    CREATE TABLE taught_face (
        number INTEGER NOT NULL,
        photo TEXT NOT NULL,
        x INTEGER NOT NULL,
        y INTEGER NOT NULL,
        PRIMARY KEY (number, photo, x, y)
    ) WITHOUT ROWID
    """,
    """
    -- Sorting can also bring files to another area. Without one, they stay in theirs.
    ALTER TABLE sort_request ADD COLUMN new_area TEXT;
    -- Renaming was not possible, so the file is there twice for a moment. See moving.py.
    ALTER TABLE sort_move ADD COLUMN copying INTEGER NOT NULL DEFAULT 0
    """,
    """
    -- Why a face is in its group. Only for the expert mode, see service/raw.py.
    CREATE TABLE face_raw (
        photo TEXT NOT NULL,
        x INTEGER NOT NULL,
        y INTEGER NOT NULL,
        -- How sure the model is that this is a face, and its longer edge in pixels
        score REAL NOT NULL,
        size REAL NOT NULL,
        -- Average similarity to the other faces of the group. NULL if there are none
        likeness REAL,
        -- The most similar other groups as JSON: [[number, similarity], ...]
        near TEXT NOT NULL,
        PRIMARY KEY (photo, x, y)
    ) WITHOUT ROWID;
    -- The model that compares faces, and the similarity from which they count as the same
    CREATE TABLE face_model (name TEXT NOT NULL, same REAL NOT NULL)
    """,
)


def open_library(folder: Path) -> sqlite3.Connection:
    return open_database(folder / DATABASE, MIGRATIONS)


def publish(connection: sqlite3.Connection, folder: Path, run_id: int) -> None:
    """Copy the database and make the copy the current snapshot."""
    connection.create_function("folder_text", 1, folder_text, deterministic=True)
    albums: dict[str, tuple[str, Album]] = {}

    def album_id(area: str, path: str) -> str | None:
        album = album_of(area, path)
        if album:
            albums[album.id] = (area, album)
        return album.id if album else None

    connection.create_function("album_id", 2, album_id, deterministic=True)
    connection.create_function("contradict", 4, contradict, deterministic=True)
    with transaction(connection):
        connection.execute("DELETE FROM timeline")
        connection.execute("DELETE FROM album")
        connection.execute(
            """INSERT INTO timeline (area, taken_at, id, sha256, media, color, width, height,
                place, folders, camera, taken_source, duration, path, album, live,
                conflict, artist)
            SELECT area, coalesce(taken_at, ?), id, file.sha256, media, color, width, height,
                place, folder_text(path), camera, taken_source, duration, path,
                album_id(area, path), live.video,
                EXISTS (SELECT 1 FROM claim WHERE claim.area = file.area
                    AND claim.path = file.path AND field = 'taken_at'
                    AND source NOT IN ('file', taken_source)
                    AND contradict(value, source, taken_at, taken_source)),
                (SELECT value FROM claim WHERE claim.area = file.area
                    AND claim.path = file.path AND field = 'photographer')
            FROM photo JOIN file USING (area, path) LEFT JOIN live ON live.photo = photo.id
            WHERE missing_since IS NULL AND id NOT IN (SELECT video FROM live)""",
            (UNDATED,),
        )
        estimate_places(connection)
        connection.executemany(
            "INSERT INTO album (id, area, folder, name, date) VALUES (?, ?, ?, ?, ?)",
            [
                (album.id, area, album.folder, album.name, album.date)
                for area, album in albums.values()
            ],
        )
    snapshots = folder / SNAPSHOTS
    snapshots.mkdir(parents=True, exist_ok=True)
    name = f"library-{run_id:08d}.db"
    target = snapshots / name
    target.unlink(missing_ok=True)
    connection.execute("VACUUM INTO ?", (str(target),))

    pointer = snapshots / POINTER
    draft = snapshots / f"{POINTER}.new"
    draft.write_text(json.dumps({"snapshot": name}), encoding="utf-8")
    _replace(draft, pointer)

    for old in sorted(snapshots.glob("library-*.db"))[:-_KEEP_SNAPSHOTS]:
        try:
            old.unlink()
        except PermissionError:
            # Windows refuses while a reader still has it open. The next run retries.
            continue


def _replace(source: Path, target: Path) -> None:
    for _ in range(20):
        try:
            source.replace(target)
            return
        except PermissionError:
            # Windows: the service is reading the pointer at this very moment.
            time.sleep(0.05)
    source.replace(target)


@contextmanager
def open_snapshot(folder: Path) -> Iterator[sqlite3.Connection | None]:
    """Open the current snapshot read-only, or yield None if there is none for this version."""
    connection = _connect_snapshot(folder / SNAPSHOTS)
    try:
        yield connection
    finally:
        if connection is not None:
            connection.close()


def _connect_snapshot(snapshots: Path) -> sqlite3.Connection | None:
    try:
        pointer = (snapshots / POINTER).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    target = snapshots / json.loads(pointer)["snapshot"]
    connection = sqlite3.connect(
        f"{target.as_uri()}?mode=ro&immutable=1",
        uri=True,
        check_same_thread=False,  # FastAPI may finish a request in another thread
    )
    if connection.execute("PRAGMA user_version").fetchone()[0] != len(MIGRATIONS):
        connection.close()  # Picstead was updated. The next run publishes a snapshot that fits.
        return None
    connection.row_factory = sqlite3.Row
    return connection
