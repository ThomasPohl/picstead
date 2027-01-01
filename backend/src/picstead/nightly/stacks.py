"""Finds photos of the same moment that look almost alike, such as a series.

The app shows them as one stack. Looks alone are not enough: two views of the same beach
look alike as well, so the photos must also come from one camera and follow each other
within seconds.

An edited version forms a stack with its original too. Phones and programs tell by the
name: "IMG_E1234.JPG" belongs to "IMG_1234.HEIC", "Zoo-bearbeitet.jpg" to "Zoo.jpg".
"""

import io
import logging
import re
import sqlite3
from collections import defaultdict
from datetime import datetime
from itertools import groupby
from pathlib import PurePosixPath

from PIL import Image

from picstead.database import transaction
from picstead.previews import PreviewStore

log = logging.getLogger(__name__)

_BATCH = 500
_MAX_GAP = 20  # seconds between two photos
# Differing bits of 64. Slow panning must not chain views that have nothing in common,
# so each photo is also compared with the first one.
_NEAR_PREVIOUS = 14
_NEAR_FIRST = 20
_MAX_COLOR = 40  # difference of the average color per channel, of 255

_EDITED_BY_PHONE = re.compile(r"(img_)e(\d{4,}.*)")
_EDITED = re.compile(
    r"(.+?)(?:[-_ ]\(?(?:bearbeitet|edited|edit|cropped|zugeschnitten)\)?(?:-?\(?\d+\)?)?|~\d+)"
)


def build(connection: sqlite3.Connection, previews: PreviewStore) -> None:
    _describe(connection, previews)
    # The date of a file or folder says nothing about the order of photos.
    rows = connection.execute(
        """SELECT photo.id, area, camera, taken_at, look, color
        FROM photo JOIN file USING (area, path)
        WHERE missing_since IS NULL AND look IS NOT NULL
            AND taken_source IN ('exif', 'filename') AND length(taken_at) > 10
        ORDER BY area, camera, taken_at, path"""
    )
    found: list[tuple[str, str]] = []
    for _, photos in groupby(rows, key=lambda row: (row["area"], row["camera"])):
        # Several, because two series may alternate or have the same second.
        recent: list[list[sqlite3.Row]] = []
        for photo in photos:
            for old in [stack for stack in recent if _seconds(stack[-1], photo) > _MAX_GAP]:
                found += _members(old)
                recent.remove(old)
            for stack in recent:
                # One photo in between may differ more, for example if it is upright.
                if _alike(stack[0], photo, _NEAR_FIRST) and any(
                    _alike(member, photo, _NEAR_PREVIOUS) for member in stack[-3:]
                ):
                    stack.append(photo)
                    break
            else:
                recent.append([photo])
        for stack in recent:
            found += _members(stack)
    ranks = _add_edited(connection, stack_of := dict(found))
    with transaction(connection):
        connection.execute("DELETE FROM stack")
        connection.executemany(
            "INSERT INTO stack (photo, stack, rank) VALUES (?, ?, ?)",
            [(photo, stack, ranks.get(photo, 0)) for photo, stack in stack_of.items()],
        )
    log.info("%s photos are part of a stack", len(stack_of))


def _add_edited(connection: sqlite3.Connection, stack_of: dict[str, str]) -> dict[str, int]:
    """Put edited versions on the stack of their original. Returns their ranks."""
    rows = connection.execute(
        """SELECT photo.id, area, path, taken_at, taken_source
        FROM photo JOIN file USING (area, path)
        WHERE missing_since IS NULL AND media = 'image' AND color IS NOT NULL
        ORDER BY area, path"""
    ).fetchall()
    photos: defaultdict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        photos[row["area"], _name(row)].append(row)
    ranks = {}
    for row in rows:
        name = original_name(PurePosixPath(_name(row)).name)
        if not name:
            continue
        folder = PurePosixPath(_name(row)).parent
        others = photos.get((row["area"], str(folder / name)), [])
        original = next((other for other in others if _may_belong(other, row)), None)
        if original is None:
            continue
        stack = stack_of.setdefault(original["id"], original["id"])
        if (old := stack_of.get(row["id"])) not in (None, stack):
            # A series of edited photos follows its first member.
            for photo in [photo for photo, other in stack_of.items() if other == old]:
                stack_of[photo] = stack
        stack_of[row["id"]] = stack
        # On top, but not if the photo would then move to another day.
        same_day = (row["taken_at"] or "")[:10] == (original["taken_at"] or "")[:10]
        ranks[row["id"]] = 1 if same_day else -1
    return ranks


def original_name(name: str) -> str | None:
    """The name before editing, both without ending and in lower case"""
    if match := _EDITED_BY_PHONE.fullmatch(name):
        return match[1] + match[2]
    match = _EDITED.fullmatch(name)
    return match[1] if match else None


def _name(row: sqlite3.Row) -> str:
    return str(PurePosixPath(row["path"]).with_suffix("")).casefold()


def _may_belong(first: sqlite3.Row, second: sqlite3.Row) -> bool:
    if first["taken_source"] != "exif" or second["taken_source"] != "exif":
        return True
    return bool(first["taken_at"] == second["taken_at"])


def look(tile: bytes) -> str:
    """64 bits that say where the picture gets brighter from left to right."""
    with Image.open(io.BytesIO(tile)) as image:
        small = image.convert("L").resize((9, 8), Image.Resampling.BOX).tobytes()
    bits = 0
    for row in range(8):
        for column in range(8):
            left = small[row * 9 + column]
            bits = bits << 1 | (small[row * 9 + column + 1] > left)
    return f"{bits:016x}"


def _describe(connection: sqlite3.Connection, previews: PreviewStore) -> None:
    """Uses the tiles, so that no original has to be read again."""
    wanted = """SELECT DISTINCT sha256 FROM file
        WHERE media = 'image' AND color IS NOT NULL AND look IS NULL"""
    contents = [row["sha256"] for row in connection.execute(wanted)]
    for start in range(0, len(contents), _BATCH):
        looks = [
            (look(tile), sha256)
            for sha256 in contents[start : start + _BATCH]
            if (tile := previews.tile(sha256))
        ]
        with transaction(connection):
            connection.executemany("UPDATE file SET look = ? WHERE sha256 = ?", looks)


def _members(stack: list[sqlite3.Row]) -> list[tuple[str, str]]:
    return [(photo["id"], stack[0]["id"]) for photo in stack] if len(stack) > 1 else []


def _seconds(first: sqlite3.Row, second: sqlite3.Row) -> float:
    start, end = (datetime.fromisoformat(row["taken_at"]) for row in (first, second))
    return (end - start).total_seconds()


def _alike(first: sqlite3.Row, second: sqlite3.Row, bits: int) -> bool:
    if (int(first["look"], 16) ^ int(second["look"], 16)).bit_count() > bits:
        return False
    colors = zip(bytes.fromhex(first["color"]), bytes.fromhex(second["color"]), strict=True)
    return all(abs(one - other) <= _MAX_COLOR for one, other in colors)
