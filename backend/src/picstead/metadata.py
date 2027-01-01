"""All metadata of the files. The nightly run writes it, see nightly/metadata.py."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

DATABASE = "metadata.db"
# Raise this if the run finds more than before. It then reads all files again.
VERSION = 1

SCHEMA = """
    CREATE TABLE IF NOT EXISTS metadata (
        sha256 TEXT PRIMARY KEY,
        version INTEGER NOT NULL,
        -- A list of [section, name, value]
        entries TEXT NOT NULL
    ) WITHOUT ROWID
"""


def find(folder: Path, sha256: str) -> list[list[str]] | None:
    """None if nobody has looked into the file yet"""
    try:
        with closing(
            sqlite3.connect(f"{(folder / DATABASE).as_uri()}?mode=ro", uri=True, timeout=1)
        ) as connection:
            row = connection.execute(
                "SELECT entries FROM metadata WHERE sha256 = ?", (sha256,)
            ).fetchone()
    except sqlite3.Error:
        return None  # not written yet, or just being written
    found: list[list[str]] | None = json.loads(row[0]) if row else None
    return found
