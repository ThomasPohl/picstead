"""Finds captions and keywords among the metadata, so that the search knows them.

Programs such as Lightroom or Windows write them into the files. Many cameras misuse the same
fields for their own name, which nobody wants to read under a photo.
"""

import json
import re
import sqlite3
from collections.abc import Iterable, Sequence
from contextlib import closing
from pathlib import Path

from picstead.database import transaction
from picstead.metadata import DATABASE
from picstead.text import fold, search_text

# Grows when other texts are chosen, so that all are chosen again.
VERSION = 1
# The first ones are shown if there are several.
_CAPTIONS = (
    ("IPTC", "Caption-Abstract"),
    ("XMP", "description"),
    ("EXIF", "ImageDescription"),
    ("EXIF", "XPComment"),
    ("EXIF", "XPTitle"),
    ("XMP", "title"),
    ("IPTC", "Headline"),
    ("IPTC", "ObjectName"),
    ("EXIF", "XPSubject"),
    ("PNG", "Description"),
    ("PNG", "Title"),
)
_KEYWORDS = (("IPTC", "Keywords"), ("XMP", "subject"), ("EXIF", "XPKeywords"))
_CAMERA = re.compile(
    r"digital camera|digital still camera|^sony dsc|exif[ _]jpeg|^dcim\b|kenox|^samsung\b"
    r"|^(dig|picture|image|default|untitled|ohne titel|screenshot)$"
    # Names of files: "IMG_1234", "dsc01234.jpg"
    r"|^[a-z_]{0,5}[-_ ]?\d+(\.\w{3,4})?$",
    re.IGNORECASE,
)


def update(connection: sqlite3.Connection, folder: Path) -> bool:
    """Take over what the metadata has in addition. Returns whether the search finds more now."""
    if not (folder / DATABASE).is_file():
        return False
    connection.execute("DELETE FROM caption WHERE sha256 NOT IN (SELECT sha256 FROM file)")
    done = {
        row["sha256"]
        for row in connection.execute("SELECT sha256 FROM caption WHERE version = ?", (VERSION,))
    }
    address = f"{(folder / DATABASE).as_uri()}?mode=ro"
    found = []
    with closing(sqlite3.connect(address, uri=True, timeout=10)) as store:
        for sha256, entries in store.execute("SELECT sha256, entries FROM metadata"):
            if sha256 not in done:
                text, keywords = choose(json.loads(entries))
                search = search_text([text or "", *keywords])
                found.append((sha256, VERSION, text, search))
    with transaction(connection):
        connection.executemany(
            """INSERT OR REPLACE INTO caption (sha256, version, text, search)
            SELECT ?1, ?2, ?3, ?4 WHERE EXISTS (SELECT 1 FROM file WHERE sha256 = ?1)""",
            found,
        )
    return any(search for *_, search in found)


def choose(entries: Iterable[Sequence[str]]) -> tuple[str | None, list[str]]:
    """The caption of a file, and all other texts that describe it"""
    values = {(section, name): value for section, name, value in entries}
    texts = [
        value
        for field in _CAPTIONS
        if (value := values.get(field)) and fold(value) and not _CAMERA.search(value)
    ]
    keywords = [values[field] for field in _KEYWORDS if field in values]
    return (texts[0] if texts else None), [*texts[1:], *keywords]
