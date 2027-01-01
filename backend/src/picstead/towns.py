"""All towns in a small database, so that the service can offer them without loading the data.

The nightly run writes it once, see nightly/places.py.
"""

import math
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import Any

from picstead.text import fold, spellings

DATABASE = "towns.db"
# Raise this if the content changes.
VERSION = 1

_TABLES = """
    CREATE TABLE town (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        country TEXT NOT NULL,
        -- A large town close by, if the country has several towns with this name
        near TEXT,
        -- The name in the data, often the English one
        original TEXT NOT NULL,
        population INTEGER NOT NULL,
        latitude REAL NOT NULL,
        longitude REAL NOT NULL
    );
    CREATE TABLE spelling (
        text TEXT NOT NULL,
        town INTEGER NOT NULL,
        PRIMARY KEY (text, town)
    ) WITHOUT ROWID;
"""
COLUMNS = "id, name, country, near, original, population, latitude, longitude"


def is_current(folder: Path) -> bool:
    try:
        with closing(_open(folder)) as connection:
            return bool(connection.execute("PRAGMA user_version").fetchone()[0] == VERSION)
    except sqlite3.DatabaseError:  # missing or damaged
        return False


def write(folder: Path, towns: Iterable[tuple[Any, ...]], names: Iterable[tuple[str, int]]) -> None:
    """Towns as in COLUMNS, and every name that should find one"""
    draft = folder / f"{DATABASE}.new"
    draft.unlink(missing_ok=True)
    with closing(sqlite3.connect(draft)) as connection:
        connection.executescript(_TABLES)
        connection.executemany("INSERT INTO town VALUES (?, ?, ?, ?, ?, ?, ?, ?)", towns)
        connection.executemany(
            "INSERT OR IGNORE INTO spelling VALUES (?, ?)",
            ((text, town) for name, town in names for text in spellings([name])),
        )
        connection.execute(f"PRAGMA user_version = {VERSION}")
        connection.commit()
    draft.replace(folder / DATABASE)


def find(folder: Path, query: str, limit: int = 12) -> list[dict[str, Any]]:
    """Towns with a name that starts with the query, exact names and large towns first"""
    text = fold(query)
    if not text:
        return []
    try:
        with closing(_open(folder)) as connection:
            rows = connection.execute(
                """SELECT id, name, country, near FROM town JOIN
                    (SELECT town, max(text = ?) AS exact FROM spelling
                    WHERE text >= ? AND text < ? GROUP BY town) ON town = id
                ORDER BY exact DESC, population DESC, id LIMIT ?""",
                (text, text, f"{text}\U0010ffff", limit),
            )
            return [dict(row) for row in rows]
    except sqlite3.OperationalError:
        return []  # No run has written it yet.


def get(folder: Path, number: int) -> sqlite3.Row | None:
    try:
        with closing(_open(folder)) as connection:
            row: sqlite3.Row | None = connection.execute(
                f"SELECT {COLUMNS} FROM town WHERE id = ?",  # noqa: S608
                (number,),
            ).fetchone()
            return row
    except sqlite3.OperationalError:
        return None


def closest(folder: Path, latitude: float, longitude: float) -> sqlite3.Row | None:
    """The closest town, if there is one within about 200 km"""
    width = max(0.05, math.cos(math.radians(latitude)))
    try:
        with closing(_open(folder)) as connection:
            row: sqlite3.Row | None = connection.execute(
                f"""SELECT {COLUMNS} FROM town
                WHERE latitude BETWEEN ? - 2 AND ? + 2 AND abs(longitude - ?) < 2 / ?
                ORDER BY pow2(latitude - ?) + pow2((longitude - ?) * ?) LIMIT 1""",  # noqa: S608
                (latitude, latitude, longitude, width, latitude, longitude, width),
            ).fetchone()
            return row
    except sqlite3.OperationalError:
        return None


def _open(folder: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"{(folder / DATABASE).as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.create_function("pow2", 1, lambda value: value * value, deterministic=True)
    return connection
