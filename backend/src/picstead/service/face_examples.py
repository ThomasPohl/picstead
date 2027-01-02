"""Tells the run which faces people have named or corrected.

The run cannot read the change log. It gets a file with places in photos, and with numbers
in place of names, because it only has to know which faces show the same person.
"""

import json
import logging
import sqlite3
import threading
from contextlib import suppress
from pathlib import Path

from picstead.run_status import FACE_EXAMPLES
from picstead.service.tags import key_of

log = logging.getLogger(__name__)
_writing = threading.Lock()


def export(changes: sqlite3.Connection, settings: Path | None) -> None:
    """Never fails. The names are safe in the log, and the next change tries again."""
    if settings is None:
        return
    with _writing:
        persons: dict[str, int] = {}
        faces = [
            {
                "photo": row["photo"],
                "box": [row["x"], row["y"], row["width"], row["height"]],
                "whole": bool(row["whole"]),
                "person": None
                if row["name"] is None
                else persons.setdefault(key_of(row["name"]), len(persons)),
            }
            # What people say about a photo in another area must not have an effect in this one.
            for row in changes.execute(
                """SELECT * FROM face_label WHERE photo NOT IN (SELECT photo FROM photo_area)
                ORDER BY number"""
            )
        ]
        file = settings / FACE_EXAMPLES
        draft = file.with_suffix(".new")
        try:
            if not faces and not file.exists():
                return
            draft.write_text(json.dumps({"faces": faces}), encoding="utf-8")
            with suppress(OSError):
                draft.chmod(0o640)  # The run belongs to the same group.
            draft.replace(file)
        except OSError as error:
            log.warning("The run does not hear of corrected faces: %s", error)
