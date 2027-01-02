"""Writes what people entered next to the photos, one small file for each folder.

The entries survive there even if the databases are lost, and people can read them without
Picstead. The photos themselves never change. The rules here:

- Only areas in [entries] of the configuration. The web app cannot change that.
- Only the file with our name is written, as a whole or not at all.
- A file from another installation stays as it is until somebody has read it back, see
  service/read_entries.py. Otherwise, the first run after a loss would replace the last copy.

The run cannot read the log of changes, so the service leaves the entries in a file, see
service/entries.py.
"""

import json
import logging
import os
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from picstead.config import Config
from picstead.nightly.moving import remove_made_folders
from picstead.nightly.progress import progress
from picstead.run_status import ENTRIES, ENTRIES_FILE

log = logging.getLogger(__name__)

FORMAT = 1
_ABOUT = (
    "Entries from Picstead for the photos in this folder. "
    "Picstead, a private photo library, writes this file again after changes."
)


def write_all(
    connection: sqlite3.Connection, config: Config, folders: Mapping[str, Collection[str]]
) -> None:
    """`folders` names all folders with files, by area. Areas that could not be read are missing."""
    wanted = [area for area in config.areas if area.id in config.entries and area.id in folders]
    if not wanted or config.settings_dir is None:
        return
    try:
        found = json.loads((config.settings_dir / ENTRIES).read_text(encoding="utf-8"))
        origins = {str(origin) for origin in found["origins"]}
        origin = str(found["origin"])
        areas = {str(area): dict(entries) for area, entries in found["areas"].items()}
    except FileNotFoundError:
        return  # The service has not been there yet.
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.error("Cannot read the entries for the folders: %s", error)
        return
    for area in wanted:
        if area.id not in areas:
            continue
        progress.step("entries", len(folders[area.id]), area.id)
        try:
            _write_area(
                connection, area.id, area.path, areas[area.id], folders[area.id], origin, origins
            )
        except OSError as error:
            log.error("Cannot write the entries to the folders in %s: %s", area.path, error)


def _write_area(
    connection: sqlite3.Connection,
    area: str,
    root: Path,
    entries: Mapping[str, Any],
    folders: Collection[str],
    origin: str,
    origins: Collection[str],
) -> None:
    photos = {
        row["id"]: row for row in connection.execute("SELECT * FROM photo WHERE area = ?", (area,))
    }
    unknown = sum(photo not in photos for photo in entries)
    if unknown * 2 > len(entries):
        # The index is new, and the service has not given the entries to the new numbers yet.
        log.warning("The entries in %s stay as they are, because they belong to others", root)
        return
    by_folder: defaultdict[str, dict[str, Any]] = defaultdict(dict)
    for photo, entry in entries.items():
        row = photos.get(photo)
        if row and row["missing_since"] is None:
            path = PurePosixPath(row["path"])
            by_folder[str(path.parent)][path.name] = {"sha256": row["sha256"], **entry}
    written = foreign = 0
    for number, folder in enumerate(sorted({*folders, *by_folder})):
        progress.done(number)
        file = root / folder / ENTRIES_FILE
        old = _read(file)
        if old is not None and _origin(old) not in origins:
            foreign += 1
            continue
        if not by_folder[folder]:
            if old is not None:
                file.unlink()
                remove_made_folders(connection, root, area, PurePosixPath(folder))
                written += 1
            continue
        content = {
            "about": _ABOUT,
            "format": FORMAT,
            "origin": origin,
            "photos": dict(sorted(by_folder[folder].items())),
        }
        text = json.dumps(content, ensure_ascii=False, indent=1) + "\n"
        if text != old:
            _replace(file, text)
            written += 1
    if written:
        log.info("Wrote the entries of %s folders in %s", written, root)
    if foreign:
        log.warning(
            "%s folders in %s have entries from another installation or damaged ones. They stay"
            " as they are until somebody has executed: picstead read-entries",
            foreign,
            root,
        )


def _read(file: Path) -> str | None:
    if file.is_symlink():
        return ""  # Nobody knows where it leads. Counts as foreign.
    try:
        return file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        return ""


def _origin(text: str) -> str | None:
    try:
        found = json.loads(text)
        return str(found["origin"]) if found["format"] == FORMAT else None
    except (ValueError, KeyError, TypeError, RecursionError):
        return None


def _replace(file: Path, text: str) -> None:
    draft = file.with_name(f"{ENTRIES_FILE}.new")
    draft.unlink(missing_ok=True)  # from an interrupted run, and never through a link
    with draft.open("x", encoding="utf-8", newline="\n") as target:
        target.write(text)
        target.flush()
        os.fsync(target.fileno())
    draft.replace(file)
