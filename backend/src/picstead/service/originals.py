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
from picstead.service import albums, tags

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
    snapshot: sqlite3.Connection,
    previews: PreviewStore,
    areas: Sequence[Area],
    photo: str,
    *,
    live: bool = False,
) -> Source | None:
    """The file of a photo, or the video of a Live Photo.

    None if the photo is unknown, in a foreign area, or in a format browsers cannot show.
    """
    row = (_live_row if live else _row)(snapshot, areas, photo)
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
    return Source(_reach(areas, row), kind)


def untouched(snapshot: sqlite3.Connection, areas: Sequence[Area], photo: str) -> Path | None:
    """The file exactly as it lies on the storage, in any format."""
    row = _row(snapshot, areas, photo)
    return None if row is None else _reach(areas, row)


def _reach(areas: Sequence[Area], row: sqlite3.Row) -> Path:
    folder = next(area.path for area in areas if area.id == row["area"])
    try:
        expected: Path = folder.resolve(strict=True) / row["path"]
        path = expected.resolve(strict=True)
        size = path.stat().st_size
    except OSError as error:
        raise Unreachable from error
    # A link could lead out of the area. A different size means another file took the place.
    if path != expected or size != row["size"]:
        raise Unreachable
    return path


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
    if row["taken_source"] == "hand":
        by_hand = [{"field": "taken_at", "source": "hand", "value": row["taken_at"]}]
    else:
        by_hand = []
    path = PurePosixPath(row["path"])
    return {
        "area": next(area.name for area in areas if area.id == row["area"]),
        "folder": "" if path.parent == PurePosixPath() else str(path.parent),
        "name": path.name,
        "sha256": row["sha256"],
        "size": row["size"],
        "width": row["width"],
        "height": row["height"],
        "duration": row["duration"],
        "place": row["place_name"],
        "country": row["country"],
        "estimated": bool(row["estimated"]),
        "placeByHand": bool(
            snapshot.execute("SELECT 1 FROM log.photo_place WHERE photo = ?", (photo,)).fetchone()
        ),
        "takenSource": row["taken_source"],
        "albums": albums.of_photo(snapshot, [area.id for area in areas], photo),
        "tags": tags.of_photo(snapshot, photo),
        "contents": [
            row["word"]
            for row in snapshot.execute(
                "SELECT word FROM content WHERE photo = ? ORDER BY word", (photo,)
            )
        ],
        "claims": [*by_hand, *(dict(claim) for claim in claims)],
    }


def _live_row(
    snapshot: sqlite3.Connection, areas: Sequence[Area], photo: str
) -> sqlite3.Row | None:
    row: sqlite3.Row | None = snapshot.execute(
        f"""SELECT file.* FROM timeline JOIN photo ON photo.id = timeline.live
        JOIN file ON file.area = photo.area AND file.path = photo.path
        WHERE timeline.id = ? AND timeline.area IN ({", ".join("?" * len(areas))})""",  # noqa: S608
        (photo, *(area.id for area in areas)),
    ).fetchone()
    return row


def _row(snapshot: sqlite3.Connection, areas: Sequence[Area], photo: str) -> sqlite3.Row | None:
    marks = ", ".join("?" * len(areas))
    row: sqlite3.Row | None = snapshot.execute(
        f"""SELECT timeline.*, file.path, file.size, file.playable,
            place.name AS place_name, place.country
        FROM dated AS timeline JOIN photo ON photo.id = timeline.id
        JOIN file ON file.area = photo.area AND file.path = photo.path
        LEFT JOIN place ON place.id = timeline.place
        WHERE timeline.id = ? AND timeline.area IN ({marks})""",  # noqa: S608
        (photo, *(area.id for area in areas)),
    ).fetchone()
    return row
