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
from picstead.service import albums, captions, tags
from picstead.service.locations import FIRST_OWN

_IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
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
    homes: Sequence[Area],
    *,
    live: bool = False,
) -> Source | None:
    """The file of a photo, or the video of a Live Photo.

    The areas are those of the account. The file may lie in any other one, see area_changes.py.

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
    return Source(_reach(homes, row), kind)


def untouched(
    snapshot: sqlite3.Connection, areas: Sequence[Area], photo: str, homes: Sequence[Area]
) -> Path | None:
    """The file exactly as it lies on the storage, in any format."""
    row = _row(snapshot, areas, photo)
    return None if row is None else _reach(homes, row)


def _reach(homes: Sequence[Area], row: sqlite3.Row) -> Path:
    folder = next((area.path for area in homes if area.id == row["home"]), None)
    if folder is None:
        raise Unreachable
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
        (row["home"], row["path"]),
    )
    if row["taken_source"] == "hand":
        by_hand = [{"field": "taken_at", "source": "hand", "value": row["taken_at"]}]
    else:
        by_hand = []
    path = PurePosixPath(row["path"])
    home = next((area.name for area in areas if area.id == row["home"]), None)
    return {
        "area": next(area.name for area in areas if area.id == row["area"]),
        # Where the file lies, if somebody moved the photo to another area
        "home": None if home is None or row["home"] == row["area"] else home,
        # The folders of an area are only for its members.
        "folder": "" if home is None or path.parent == PurePosixPath() else str(path.parent),
        "name": path.name,
        "sha256": row["sha256"],
        "size": row["size"],
        "width": row["width"],
        "height": row["height"],
        "duration": row["duration"],
        "place": row["place_name"],
        "country": row["country"],
        # The town around an own place
        "placeNear": row["place_near"] or None,
        "placeOwn": (row["place"] or 0) >= FIRST_OWN,
        "estimated": bool(row["estimated"]),
        "placeByHand": bool(
            snapshot.execute("SELECT 1 FROM log.photo_place WHERE photo = ?", (photo,)).fetchone()
        ),
        # An own place close by, see nearby.py
        "placeNearby": bool(
            snapshot.execute(
                """SELECT 1 FROM log.near_place WHERE photo = ? AND area = ?
                    AND photo NOT IN (SELECT photo FROM log.photo_place)""",
                (photo, row["area"]),
            ).fetchone()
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
        "caption": captions.of_photo(snapshot, photo),
        "claims": [*by_hand, *(dict(claim) for claim in claims)],
    }


def _live_row(
    snapshot: sqlite3.Connection, areas: Sequence[Area], photo: str
) -> sqlite3.Row | None:
    row: sqlite3.Row | None = snapshot.execute(
        f"""SELECT file.*, file.area AS home
        FROM dated AS timeline JOIN photo ON photo.id = timeline.live
        JOIN file ON file.area = photo.area AND file.path = photo.path
        WHERE timeline.id = ? AND timeline.area IN ({", ".join("?" * len(areas))})""",  # noqa: S608
        (photo, *(area.id for area in areas)),
    ).fetchone()
    return row


def _row(snapshot: sqlite3.Connection, areas: Sequence[Area], photo: str) -> sqlite3.Row | None:
    marks = ", ".join("?" * len(areas))
    row: sqlite3.Row | None = snapshot.execute(
        f"""SELECT timeline.*, file.path, file.size, file.playable,
            place.name AS place_name, place.country, photo.area AS home,
            (SELECT near FROM log.town WHERE id = timeline.place) AS place_near
        FROM dated AS timeline JOIN photo ON photo.id = timeline.id
        JOIN file ON file.area = photo.area AND file.path = photo.path
        LEFT JOIN place ON place.id = timeline.place
        WHERE timeline.id = ? AND timeline.area IN ({marks})""",  # noqa: S608
        (photo, *(area.id for area in areas)),
    ).fetchone()
    return row
