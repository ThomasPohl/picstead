"""What people changed by hand, stored as a log that only grows.

The log is the truth. It names the content and path of every photo, so the entries can
be assigned again if the library with its photo numbers is ever lost. The table `edit`
holds the current values and can be rebuilt from the log at any time.
"""

import json
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from picstead.database import open_database, transaction

DATABASE = "changes.db"

# "cover" and "split" are explained in stacks.py.
# Rotation is clockwise in degrees, in addition to the one stored in the photo.
Field = Literal["favorite", "rotation", "trash", "cover", "split", "keep", "distinct"]
ALLOWED: dict[Field, tuple[int, ...]] = {
    "favorite": (0, 1),
    "rotation": (0, 90, 180, 270),
    "trash": (0, 1),
    "cover": (1,),
    "split": (0, 1),
    # Not suggested for sorting out anymore, see review.py
    "keep": (0, 1),
    # Not suggested as another version of a photo anymore, see duplicates.py
    "distinct": (0, 1),
}

MIGRATIONS = (
    """
    -- The number is the order of arrival. The last change wins, whatever the device's clock says.
    CREATE TABLE change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        field TEXT NOT NULL,
        value INTEGER NOT NULL
    );
    CREATE INDEX change_field ON change (field, number);

    CREATE TABLE edit (
        photo TEXT NOT NULL,
        field TEXT NOT NULL,
        value INTEGER NOT NULL,
        PRIMARY KEY (photo, field)
    ) WITHOUT ROWID;
    CREATE INDEX edit_value ON edit (field, value)
    """,
    """
    -- Albums made by hand. This is the log, the other two tables follow from it.
    CREATE TABLE album_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change many photos.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        album TEXT NOT NULL,
        area TEXT NOT NULL,
        action TEXT NOT NULL,
        name TEXT,
        photo TEXT,
        path TEXT,
        sha256 TEXT
    );
    CREATE INDEX album_change_id ON album_change (id);

    CREATE TABLE own_album (
        id TEXT PRIMARY KEY,
        area TEXT NOT NULL,
        name TEXT NOT NULL,
        deleted INTEGER NOT NULL DEFAULT 0
    ) WITHOUT ROWID;

    CREATE TABLE own_album_photo (
        album TEXT NOT NULL,
        photo TEXT NOT NULL,
        PRIMARY KEY (album, photo)
    ) WITHOUT ROWID;
    CREATE INDEX own_album_photo_photo ON own_album_photo (photo)
    """,
    """
    -- Dates by hand, see taken.py. This is the log, the other table follows from it.
    CREATE TABLE taken_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change many photos.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        -- NULL: the file decides again.
        value TEXT,
        UNIQUE (id, photo)
    );
    CREATE INDEX taken_change_photo ON taken_change (photo, number);

    CREATE TABLE taken (
        photo TEXT PRIMARY KEY,
        value TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    -- Tags, see tags.py. This is the log, the other table follows from it.
    CREATE TABLE tag_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change many photos.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        tag TEXT NOT NULL,
        present INTEGER NOT NULL,
        UNIQUE (id, photo)
    );

    CREATE TABLE photo_tag (
        photo TEXT NOT NULL,
        -- The tag without upper case, to compare
        key TEXT NOT NULL,
        tag TEXT NOT NULL,
        -- Like place.search in the library
        search TEXT NOT NULL,
        PRIMARY KEY (photo, key)
    ) WITHOUT ROWID;
    CREATE INDEX photo_tag_key ON photo_tag (key)
    """,
    """
    -- Who is in a photo, see people.py. This is the log, the other table follows from it.
    -- A face is a place in a photo, in parts of 10000 of its width and height.
    CREATE TABLE face_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change many faces.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        x INTEGER NOT NULL,
        y INTEGER NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        -- Whether this is about all similar faces or only about this one
        whole INTEGER NOT NULL,
        -- 0: the entry of this face is gone again.
        present INTEGER NOT NULL,
        -- NULL: nobody with a name
        name TEXT
    );
    CREATE INDEX face_change_id ON face_change (id);

    CREATE TABLE face_label (
        photo TEXT NOT NULL,
        x INTEGER NOT NULL,
        y INTEGER NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        whole INTEGER NOT NULL,
        name TEXT,
        -- Of the entry in the log. The latest one counts.
        number INTEGER NOT NULL,
        PRIMARY KEY (photo, x, y, whole)
    ) WITHOUT ROWID
    """,
    """
    -- Who took a photo, see photographers.py. The logs, and the tables that follow from them.
    CREATE TABLE by_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change many photos.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        -- NULL: the camera decides again.
        name TEXT,
        UNIQUE (id, photo)
    );
    CREATE INDEX by_change_photo ON by_change (photo, number);

    CREATE TABLE photo_by (
        photo TEXT PRIMARY KEY,
        name TEXT NOT NULL
    ) WITHOUT ROWID;

    CREATE TABLE owner_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change several areas.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        area TEXT NOT NULL,
        camera TEXT NOT NULL,
        -- All owners of the camera as JSON
        owners TEXT NOT NULL,
        UNIQUE (id, area)
    );

    CREATE TABLE camera_owner (
        area TEXT NOT NULL,
        camera TEXT NOT NULL,
        position INTEGER NOT NULL,
        name TEXT NOT NULL,
        -- First and last day, NULL without a limit
        since TEXT,
        until TEXT,
        PRIMARY KEY (area, camera, position)
    ) WITHOUT ROWID
    """,
    """
    -- Towns entered by hand, see locations.py. The log, and the tables that follow from it.
    CREATE TABLE place_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change many photos.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        -- NULL: the position decides again.
        town INTEGER,
        UNIQUE (id, photo)
    );
    CREATE INDEX place_change_photo ON place_change (photo, number);

    CREATE TABLE photo_place (
        photo TEXT PRIMARY KEY,
        town INTEGER NOT NULL
    ) WITHOUT ROWID;

    -- All towns that were ever entered. Like place in the library
    CREATE TABLE town (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        country TEXT NOT NULL,
        search TEXT NOT NULL,
        latitude REAL NOT NULL,
        longitude REAL NOT NULL
    )
    """,
    """
    -- Trips that nobody wants as an album, see trips.py. The log, and what follows from it.
    CREATE TABLE trip_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        area TEXT NOT NULL,
        first TEXT NOT NULL,
        last TEXT NOT NULL,
        refused INTEGER NOT NULL
    );
    CREATE TABLE refused_trip (
        area TEXT NOT NULL,
        first TEXT NOT NULL,
        last TEXT NOT NULL,
        PRIMARY KEY (area, first, last)
    ) WITHOUT ROWID
    """,
    """
    -- Themes that somebody does not want to see on the first page, see highlights.py
    CREATE TABLE theme_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        theme TEXT NOT NULL,
        hidden INTEGER NOT NULL
    );
    CREATE TABLE hidden_theme (
        user TEXT NOT NULL,
        theme TEXT NOT NULL,
        PRIMARY KEY (user, theme)
    ) WITHOUT ROWID
    """,
    """
    -- Photos in another area, see area_changes.py. The log, and what follows from it.
    -- "area" is the one where the file lies.
    CREATE TABLE area_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change many photos.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        target TEXT NOT NULL,
        UNIQUE (id, photo)
    );
    CREATE INDEX area_change_photo ON area_change (photo, number);

    CREATE TABLE photo_area (
        photo TEXT PRIMARY KEY,
        area TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    -- Meter readings entered by hand, see meters.py. The log, and what follows from it.
    CREATE TABLE reading_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change several copies of a photo.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        -- 0: what was read in the photo counts again.
        entered INTEGER NOT NULL,
        -- NULL: not a meter
        kind TEXT,
        value TEXT,
        register TEXT,
        meter TEXT,
        UNIQUE (id, photo)
    );
    CREATE INDEX reading_change_photo ON reading_change (photo, number);

    CREATE TABLE photo_reading (
        photo TEXT PRIMARY KEY,
        kind TEXT,
        value TEXT,
        register TEXT,
        meter TEXT
    ) WITHOUT ROWID
    """,
    """
    -- Captions written by hand, see captions.py. The log, and what follows from it.
    CREATE TABLE caption_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        -- One request may change several copies of a photo.
        id TEXT NOT NULL,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        photo TEXT NOT NULL,
        area TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        -- NULL: the one in the file counts again.
        text TEXT,
        UNIQUE (id, photo)
    );
    CREATE INDEX caption_change_photo ON caption_change (photo, number);

    CREATE TABLE photo_caption (
        photo TEXT PRIMARY KEY,
        text TEXT NOT NULL,
        -- Like place.search in the library
        search TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    -- Meters around an own place in which it also counts for other photos, see nearby.py
    ALTER TABLE town ADD COLUMN radius INTEGER;
    -- Follows from the towns and the index
    CREATE TABLE near_place (
        photo TEXT PRIMARY KEY,
        area TEXT NOT NULL,
        town INTEGER NOT NULL
    ) WITHOUT ROWID;
    CREATE TABLE near_state (state TEXT NOT NULL)
    """,
    """
    -- Requests to sort photos into folders, see sort_requests.py
    CREATE TABLE sort_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        area TEXT NOT NULL,
        action TEXT NOT NULL,
        -- The request that this one takes back
        undone TEXT,
        withdrawn INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE sort_move (
        request TEXT NOT NULL,
        number INTEGER NOT NULL,
        photo TEXT NOT NULL,
        path TEXT NOT NULL,
        new_path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        PRIMARY KEY (request, number)
    ) WITHOUT ROWID
    """,
    """
    -- Which source of a date counts more than another one, see date_rules.py. The log, and
    -- what follows from it.
    CREATE TABLE date_rule_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        area TEXT NOT NULL,
        prefer TEXT NOT NULL,
        over TEXT NOT NULL,
        active INTEGER NOT NULL
    );
    CREATE TABLE date_rule (
        area TEXT NOT NULL,
        prefer TEXT NOT NULL,
        over TEXT NOT NULL,
        PRIMARY KEY (area, prefer, over)
    ) WITHOUT ROWID;
    -- Follows from the rules and the index
    CREATE TABLE ruled_date (
        photo TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        source TEXT NOT NULL
    ) WITHOUT ROWID;
    CREATE TABLE ruled_state (state TEXT NOT NULL)
    """,
    """
    -- Requests to empty the trash, see trash_requests.py
    CREATE TABLE empty_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        area TEXT NOT NULL,
        withdrawn INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE empty_file (
        request TEXT NOT NULL,
        number INTEGER NOT NULL,
        photo TEXT NOT NULL,
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        trashed_at TEXT NOT NULL,
        PRIMARY KEY (request, number)
    ) WITHOUT ROWID
    """,
    """
    -- Confirmed imports, see import_requests.py
    CREATE TABLE import_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        area TEXT NOT NULL,
        export TEXT NOT NULL,
        digest TEXT NOT NULL,
        withdrawn INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    -- Places with a name of somebody's own, and the areas in which they count, see locations.py.
    -- They stay when the photo that they were made for is gone.
    CREATE TABLE own_place (
        town INTEGER NOT NULL,
        area TEXT NOT NULL,
        PRIMARY KEY (town, area)
    ) WITHOUT ROWID;
    INSERT OR IGNORE INTO own_place (town, area)
        SELECT place_change.town, coalesce(photo_area.area, place_change.area) FROM place_change
        JOIN photo_place ON photo_place.photo = place_change.photo
            AND photo_place.town = place_change.town
        LEFT JOIN photo_area ON photo_area.photo = place_change.photo
        WHERE place_change.town >= 1099511627776;
    -- The town around it, so that a search for the town still finds its photos
    ALTER TABLE town ADD COLUMN near TEXT NOT NULL DEFAULT '';
    CREATE TABLE own_place_change (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        id TEXT NOT NULL UNIQUE,
        made_at TEXT NOT NULL,
        user TEXT NOT NULL,
        town INTEGER NOT NULL,
        -- NULL: somebody has removed the place.
        name TEXT,
        radius INTEGER,
        -- A JSON list
        areas TEXT NOT NULL
    )
    """,
    """
    -- Marks the files next to the photos that come from this log, see nightly/entries.py.
    -- Others are those that were read back, so the run may replace them.
    CREATE TABLE origin (
        id TEXT PRIMARY KEY,
        own INTEGER NOT NULL
    ) WITHOUT ROWID;
    INSERT INTO origin (id, own) VALUES (lower(hex(randomblob(16))), 1)
    """,
    """
    -- Files can also move to another area. Without one, they stay in theirs.
    ALTER TABLE sort_change ADD COLUMN new_area TEXT
    """,
)


def open_changes(folder: Path) -> sqlite3.Connection:
    return open_database(folder / DATABASE, MIGRATIONS)


def add(
    connection: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photo: sqlite3.Row,
    field: Field,
    value: int,
) -> None:
    """Log a change and apply it. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(connection):
        added = connection.execute(
            """INSERT INTO change (id, made_at, user, photo, area, path, sha256, field, value)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING""",
            (
                id,
                now,
                user,
                photo["id"],
                photo["area"],
                photo["path"],
                photo["sha256"],
                field,
                value,
            ),
        ).rowcount
        if added:
            connection.execute(
                "INSERT OR REPLACE INTO edit (photo, field, value) VALUES (?, ?, ?)",
                (photo["id"], field, value),
            )


def add_all(
    connection: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    field: Field,
    value: int,
) -> None:
    """The same change for many photos, either for all or for none."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(connection):
        if connection.execute(
            "SELECT 1 FROM change WHERE id = ?", (f"{id}-{photos[0]['id']}",)
        ).fetchone():
            return
        connection.executemany(
            """INSERT INTO change (id, made_at, user, photo, area, path, sha256, field, value)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (f"{id}-{photo['id']}", now, user, *_describe(photo), field, value)
                for photo in photos
            ],
        )
        connection.executemany(
            "INSERT OR REPLACE INTO edit (photo, field, value) VALUES (?, ?, ?)",
            [(photo["id"], field, value) for photo in photos],
        )


def _describe(photo: sqlite3.Row) -> tuple[str, str, str, str]:
    return photo["id"], photo["area"], photo["path"], photo["sha256"]


def find_photos(
    snapshot: sqlite3.Connection, areas: Sequence[str], photos: Sequence[str]
) -> list[sqlite3.Row]:
    """Like find_photo for many. Unknown ones and those in foreign areas are missing."""
    return snapshot.execute(
        f"""SELECT photo.id, photo.area, photo.path, timeline.sha256, timeline.area AS shown_in
        FROM dated AS timeline JOIN photo ON photo.id = timeline.id
        WHERE timeline.id IN (SELECT value FROM json_each(?))
            AND timeline.area IN ({", ".join("?" * len(areas))})""",  # noqa: S608
        (json.dumps(photos), *areas),
    ).fetchall()


def find_photo(
    snapshot: sqlite3.Connection, areas: Sequence[str], photo: str
) -> sqlite3.Row | None:
    """What the log needs to know about a photo. None if it is unknown or in a foreign area.

    `area` is the one with the file, `shown_in` the one it belongs to in the app.
    """
    return next(iter(find_photos(snapshot, areas, [photo])), None)


def attach(snapshot: sqlite3.Connection, folder: Path) -> None:
    """Make the current edits available to queries on a snapshot, read-only.

    Queries about photos use the view `visible`, which leaves out the trash. The view
    `dated` contains it. Both know the dates, towns and areas chosen by hand. Nothing else
    may decide who sees a photo, because the table `timeline` only knows where the file lies.
    """
    snapshot.execute("ATTACH ? AS log", (f"{(folder / DATABASE).as_uri()}?mode=ro",))
    snapshot.execute(
        """CREATE TEMP VIEW dated AS
        SELECT coalesce(photo_area.area, timeline.area) AS area,
            coalesce(taken.value, ruled_date.value, taken_at) AS taken_at, id, sha256, media,
            color, width, height, coalesce(photo_place.town, near_place.town, place) AS place,
            folders, camera,
            CASE WHEN taken.value IS NULL THEN coalesce(ruled_date.source, taken_source)
                ELSE 'hand' END AS taken_source,
            duration, path,
            CASE WHEN coalesce(photo_area.area, timeline.area) = timeline.area THEN album END
                AS album, live,
            conflict AND taken.value IS NULL AND ruled_date.value IS NULL AS conflict,
            estimated AND photo_place.town IS NULL AND near_place.town IS NULL AS estimated, artist
        FROM main.timeline LEFT JOIN log.taken ON taken.photo = timeline.id
        LEFT JOIN log.ruled_date ON ruled_date.photo = timeline.id
        LEFT JOIN log.photo_place ON photo_place.photo = timeline.id
        LEFT JOIN log.photo_area ON photo_area.photo = timeline.id
        LEFT JOIN log.near_place ON near_place.photo = timeline.id
            AND near_place.area = coalesce(photo_area.area, timeline.area)"""
    )
    # Hides the table of the library, which does not know the towns entered by hand.
    snapshot.execute(
        "CREATE TEMP TABLE place (id INTEGER PRIMARY KEY, name TEXT, country TEXT, search TEXT)"
    )
    snapshot.execute("INSERT INTO temp.place SELECT id, name, country, search FROM main.place")
    snapshot.execute(
        "INSERT OR IGNORE INTO temp.place SELECT id, name, country, search FROM log.town"
    )
    snapshot.commit()
    snapshot.execute(
        """CREATE TEMP VIEW visible AS SELECT * FROM dated WHERE id NOT IN
        (SELECT photo FROM log.edit WHERE field = 'trash' AND value = 1)"""
    )
    # One row for each photo of a meter. An entry by hand replaces all that was read.
    snapshot.execute(
        """CREATE TEMP VIEW meter_photo AS
        SELECT visible.id, visible.area, visible.taken_at, visible.sha256,
            entered.photo IS NOT NULL AS hand,
            CASE WHEN entered.photo IS NULL THEN reading.kind ELSE entered.kind END AS kind,
            CASE WHEN entered.photo IS NULL THEN reading.value ELSE entered.value END AS value,
            CASE WHEN entered.photo IS NULL THEN reading.register ELSE entered.register END
                AS register,
            CASE WHEN entered.photo IS NULL THEN reading.meter ELSE entered.meter END AS meter,
            entered.photo IS NOT NULL OR reading.sure AS sure
        FROM visible LEFT JOIN main.reading ON reading.sha256 = visible.sha256
        LEFT JOIN log.photo_reading AS entered ON entered.photo = visible.id
        WHERE visible.id IN (SELECT photo FROM log.photo_reading
                UNION ALL SELECT id FROM main.reading CROSS JOIN main.file USING (sha256)
                    JOIN main.photo USING (area, path)
                    -- Without both it was hardly a meter.
                    WHERE kind IS NOT NULL OR meter IS NOT NULL)
            -- An entry without a kind says that this is no meter.
            AND (entered.photo IS NULL OR entered.kind IS NOT NULL)"""
    )


# Every change by hand adds a row to one of these.
LOGS = (
    "change",
    "album_change",
    "taken_change",
    "tag_change",
    "face_change",
    "by_change",
    "owner_change",
    "place_change",
    "own_place_change",
    "trip_change",
    "theme_change",
    "area_change",
    "reading_change",
    "caption_change",
    "sort_change",
    "date_rule_change",
    "empty_change",
    "import_change",
)


def origins(connection: sqlite3.Connection, schema: str = "main") -> list[str]:
    """The first one is the own one."""
    rows = connection.execute(f"SELECT id FROM {schema}.origin ORDER BY own DESC, id")  # noqa: S608
    return [row["id"] for row in rows]


def entries(connection: sqlite3.Connection, schema: str = "main") -> int:
    """Grows with every change by hand."""
    return sum(
        connection.execute(
            f"SELECT coalesce(max(number), 0) FROM {schema}.{table}"  # noqa: S608
        ).fetchone()[0]
        for table in LOGS
    )


def view_version(snapshot: sqlite3.Connection) -> int:
    """Grows whenever a change by hand changes which photos a page shows, or their order."""
    row = snapshot.execute(
        """SELECT (SELECT coalesce(max(number), 0) FROM log.change
                WHERE field IN ('trash', 'cover', 'split', 'distinct'))
            + (SELECT coalesce(max(number), 0) FROM log.taken_change)
            + (SELECT coalesce(max(number), 0) FROM log.date_rule_change)
            + (SELECT coalesce(max(number), 0) FROM log.area_change)
            + (SELECT coalesce(max(number), 0) FROM log.reading_change)
            + (SELECT coalesce(max(number), 0) FROM log.theme_change WHERE theme = 'meters')"""
    ).fetchone()
    return int(row[0])


def edits(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, dict[str, int]]:
    """Favorites and rotations of all photos in these areas. Values of 0 are left out."""
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT edit.* FROM log.edit JOIN visible ON visible.id = edit.photo
        WHERE edit.field IN ('favorite', 'rotation') AND edit.value != 0
            AND visible.area IN ({marks})""",  # noqa: S608
        areas,
    )
    found: dict[str, dict[str, int]] = {}
    for row in rows:
        found.setdefault(row["photo"], {})[row["field"]] = row["value"]
    return found
