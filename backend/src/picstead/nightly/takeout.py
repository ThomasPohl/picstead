"""Reads the small JSON files that Google Photos puts next to each photo of an export.

They know dates and places that somebody entered there or that got lost in the photo itself.
The names follow no documented rule: they are cut off after about 46 characters, and a number
such as "(1)" moves from one place to another.
"""

import json
import re
from collections import defaultdict
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

_ENDING = ".supplemental-metadata"
_CUT = 45  # names at least this long may be cut off
_NUMBER = re.compile(r"\((\d+)\)")
_EDITED = re.compile(r"-(edited|bearbeitet)$", re.IGNORECASE)
_MOST_BYTES = 1_000_000

# Folders that only structure the export, and those with everything of a year
_ROOT = re.compile(
    r"takeout[- \d()]*|google[ _]?(fotos|photos)|icloud[- ]?(fotos|photos).*|fotos|photos",
    re.IGNORECASE,
)
_YEAR = re.compile(r"(?:photos from|fotos (?:von|aus)) ((?:19|20)\d\d)", re.IGNORECASE)


@dataclass(frozen=True)
class Told:
    taken_at: str | None
    position: tuple[float, float] | None


class Sidecars:
    """Finds the JSON file of each photo below a folder."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._folder: Path | None = None
        # By number in the name, usually none
        self._names: dict[str, list[tuple[str, str]]] = {}

    def find(self, path: str) -> Told | None:
        file = self._root / path
        if file.parent != self._folder:
            self._folder = file.parent
            self._names = _list(file.parent)
        for name in _candidates(file.name):
            if sidecar := _match(name, self._names):
                return read(file.parent / sidecar)
        return None


def _list(folder: Path) -> dict[str, list[tuple[str, str]]]:
    found: defaultdict[str, list[tuple[str, str]]] = defaultdict(list)
    for entry in folder.iterdir():
        if entry.suffix.lower() == ".json" and not entry.name.startswith("."):
            key, number = _split(entry.name[: -len(".json")])
            found[number].append((key, entry.name))
    return found


def _split(name: str) -> tuple[str, str]:
    """ "a.jpg(1)" and "a(1).jpg" both become "a.jpg" and "1"."""
    numbers = list(_NUMBER.finditer(name))
    if not numbers:
        return name.lower(), ""
    last = numbers[-1]
    return (name[: last.start()] + name[last.end() :]).lower(), last[1]


def _candidates(name: str) -> list[str]:
    path = PurePosixPath(name)
    names = [name]
    if (plain := _EDITED.sub("", path.stem)) != path.stem:
        names.append(plain + path.suffix)
    if path.suffix.lower() in (".mp4", ".mov"):  # the video of a Live Photo
        names += [path.stem + ending for ending in (".HEIC", ".JPG", ".JPEG")]
    return names


def _match(name: str, names: dict[str, list[tuple[str, str]]]) -> str | None:
    wanted, number = _split(name)
    full = wanted + _ENDING
    found = [
        sidecar
        for key, sidecar in names.get(number, ())
        if full.startswith(key) and (len(key) >= len(wanted) or len(key) >= _CUT)
    ]
    # If two would fit, nobody knows which one is right.
    return found[0] if len(found) == 1 else None


def read(file: Path) -> Told | None:
    """None if it says nothing useful"""
    try:
        if file.is_symlink() or file.stat().st_size > _MOST_BYTES:
            return None
        content = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(content, dict):
        return None
    taken_at = _moment(content.get("photoTakenTime"))
    position = _position(content.get("geoData")) or _position(content.get("geoDataExif"))
    return Told(taken_at, position) if taken_at or position else None


def _moment(value: Any) -> str | None:
    """In local time, like the dates of other sources"""
    try:
        seconds = int(value["timestamp"])
        if seconds == 0:
            return None
        moment = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=seconds)
        if not 1800 <= moment.year <= datetime.now(UTC).year + 1:
            return None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    with suppress(OSError, OverflowError, ValueError):  # Windows knows no zones before 1970.
        moment = moment.astimezone()
    return moment.replace(tzinfo=None).isoformat(timespec="seconds")


def _position(value: Any) -> tuple[float, float] | None:
    try:
        latitude, longitude = float(value["latitude"]), float(value["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if (latitude, longitude) == (0, 0) or not (abs(latitude) <= 90 and abs(longitude) <= 180):
        return None
    return latitude, longitude


def album_folders(path: str) -> tuple[str, ...]:
    """The folders worth keeping: "Takeout/Google Fotos/Zoo/a.jpg" was in the album "Zoo"."""
    folders = [part for part in PurePosixPath(path).parts[:-1] if not _ROOT.fullmatch(part)]
    return tuple(year[1] if (year := _YEAR.fullmatch(part)) else part for part in folders)


def is_year(path: str) -> bool:
    """Whether the photo lies in a folder with everything of a year, not in an album"""
    return any(_YEAR.fullmatch(part) for part in PurePosixPath(path).parts[:-1])
