"""Finds the file behind a photo: the original or a version that browsers can show.

The service may only read the originals. The app asks with a photo number, never a path.
"""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from picstead.config import Area
from picstead.previews import PreviewStore

_IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
# Without FFmpeg only the name tells what browsers may play. MOV is the same container as MP4,
# and more browsers accept this type.
_LIKELY_PLAYABLE = frozenset({".mp4", ".mov", ".m4v"})


class Unreachable(Exception):
    """The storage with the originals does not answer or has changed since the last run."""


@dataclass(frozen=True)
class Source:
    path: Path
    type: str


def find(
    snapshot: sqlite3.Connection, previews: PreviewStore, areas: Sequence[Area], photo: str
) -> Source | None:
    """None if the photo is unknown, in a foreign area, or in a format browsers cannot show."""
    row = _row(snapshot, areas, photo)
    if row is None:
        return None
    if row["media"] == "video" and (converted := previews.video(row["sha256"])):
        return Source(converted, "video/mp4")
    if row["media"] == "image" and (full := previews.full(row["sha256"])):
        return Source(full, "image/jpeg")
    suffix = PurePosixPath(row["path"]).suffix.lower()
    if row["media"] == "image":
        kind = _IMAGE_TYPES.get(suffix)
    else:
        playable = suffix in _LIKELY_PLAYABLE if row["playable"] is None else row["playable"]
        kind = "video/mp4" if playable else None
    if kind is None:
        return None
    folder = next(area.path for area in areas if area.id == row["area"])
    try:
        expected = folder.resolve(strict=True) / row["path"]
        path = expected.resolve(strict=True)
        size = path.stat().st_size
    except OSError as error:
        raise Unreachable from error
    # A link could lead out of the area. A different size means another file took the place.
    if path != expected or size != row["size"]:
        raise Unreachable
    return Source(path, kind)


def describe(
    snapshot: sqlite3.Connection, areas: Sequence[Area], photo: str
) -> dict[str, Any] | None:
    """Everything known about a photo, each statement with its source."""
    row = _row(snapshot, areas, photo)
    if row is None:
        return None
    claims = snapshot.execute(
        "SELECT field, source, value FROM claim WHERE area = ? AND path = ? ORDER BY field, source",
        (row["area"], row["path"]),
    )
    path = PurePosixPath(row["path"])
    return {
        "area": next(area.name for area in areas if area.id == row["area"]),
        "folder": "" if path.parent == PurePosixPath() else str(path.parent),
        "name": path.name,
        "size": row["size"],
        "width": row["width"],
        "height": row["height"],
        "duration": row["duration"],
        "place": row["place_name"],
        "country": row["country"],
        "takenSource": row["taken_source"],
        "album": row["album"] and {"id": row["album"], "name": row["album_name"]},
        "claims": [dict(claim) for claim in claims],
    }


def _row(snapshot: sqlite3.Connection, areas: Sequence[Area], photo: str) -> sqlite3.Row | None:
    marks = ", ".join("?" * len(areas))
    row: sqlite3.Row | None = snapshot.execute(
        f"""SELECT timeline.*, file.path, file.size, file.playable,
            place.name AS place_name, place.country,
            album.name AS album_name
        FROM timeline JOIN photo ON photo.id = timeline.id
        JOIN file ON file.area = photo.area AND file.path = photo.path
        LEFT JOIN place ON place.id = timeline.place
        LEFT JOIN album ON album.id = timeline.album
        WHERE timeline.id = ? AND timeline.area IN ({marks})""",  # noqa: S608
        (photo, *(area.id for area in areas)),
    ).fetchone()
    return row
