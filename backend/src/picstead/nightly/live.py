"""Joins the picture and the video of a Live Photo, so that the app shows them as one.

A phone saves both with the same name in the same folder. A long video or one from another
moment is something else, for example if two cameras count alike.
"""

import logging
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import PurePosixPath

from picstead.database import transaction

log = logging.getLogger(__name__)

_LONGEST = 5  # seconds. Phones record about three.
_MAX_GAP = 5  # seconds between the times that both files name
# Some programs add this to the video.
_VIDEO_ENDING = "_hevc"
_FROM_CAMERA = (".heic", ".heif")


def join(connection: sqlite3.Connection) -> None:
    rows = connection.execute(
        """SELECT photo.id, area, path, media, duration, taken_at, taken_source
        FROM photo JOIN file USING (area, path)
        WHERE missing_since IS NULL AND color IS NOT NULL
            AND (media = 'image' OR duration <= ?)
        ORDER BY area, path""",
        (_LONGEST,),
    )
    images: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    films: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        name = str(PurePosixPath(row["path"]).with_suffix("")).casefold()
        if row["media"] == "image":
            images[row["area"], name].append(row)
        else:
            films[row["area"], name.removesuffix(_VIDEO_ENDING)].append(row)
    found = []
    for key, videos in films.items():
        # A converted JPEG may lie next to the file of the camera.
        pictures = (
            sorted(images[key], key=lambda row: not _is_from_camera(row)) if key in images else []
        )
        pair = next(
            ((picture, video) for picture in pictures for video in videos if _fit(picture, video)),
            None,
        )
        if pair:
            found.append((pair[0]["id"], pair[1]["id"]))
    with transaction(connection):
        connection.execute("DELETE FROM live")
        connection.executemany("INSERT INTO live (photo, video) VALUES (?, ?)", found)
    log.info("%s Live Photos", len(found))


def _is_from_camera(row: sqlite3.Row) -> bool:
    return str(row["path"]).lower().endswith(_FROM_CAMERA)


def _fit(picture: sqlite3.Row, video: sqlite3.Row) -> bool:
    """Only times that both files state as local time can contradict each other."""
    if picture["taken_source"] != "exif" or video["taken_source"] != "video":
        return True
    times = (datetime.fromisoformat(row["taken_at"]) for row in (picture, video))
    return abs((next(times) - next(times)).total_seconds()) <= _MAX_GAP
