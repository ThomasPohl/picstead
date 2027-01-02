"""Compares a folder, for example an export from a cloud, with the library.

Answers what an import would bring. Only reads: neither the folder nor the library changes.
"""

import logging
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from typing import Any, Literal

from PIL import Image

from picstead.areas import with_current_areas
from picstead.config import Config
from picstead.library import open_snapshot
from picstead.nightly.scan import fingerprint, list_area
from picstead.nightly.stacks import look
from picstead.nightly.versions import MAX_BITS, PARTS, may_match, same_shrunk, shrink
from picstead.nightly.worker import ImageWorker
from picstead.previews import PreviewStore

log = logging.getLogger(__name__)

_REPORT_EVERY = 200
# Many photos with the same bits are mostly dark or empty ones.
_MOST_ALIKE = 2000

Result = Literal["known", "repeated", "version", "better", "new", "unreadable"]
MEANING: dict[Result, str] = {
    "known": "already there, exactly the same file",
    "repeated": "more than once in this folder",
    "version": "already there, in the same or a better quality",
    "better": "already there, but smaller than in this folder",
    "new": "new",
    "unreadable": "not readable",
}


class PreviewError(Exception):
    """The comparison is not possible."""


@dataclass(frozen=True)
class Checked:
    path: str
    size: int
    result: Result
    # The photo that it was found to be the same as, with its area or "." for the folder itself
    same_as: str = ""


@dataclass(frozen=True)
class Picture:
    """A photo of the library, or one of the folder that is new"""

    name: str
    look: int
    facts: dict[str, Any]
    # Photos of the library are in the preview store instead.
    shrunk: Callable[[], bytes] | None = None


class Pictures:
    """Finds pictures that look the same."""

    def __init__(self, previews: PreviewStore) -> None:
        self._masks = [
            sum(((1 << size) - 1) << start for start, size in parts)
            for parts in combinations(PARTS, 2)
        ]
        self._alike: dict[tuple[int, int], list[Picture]] = defaultdict(list)
        self._tile = lru_cache(maxsize=1000)(previews.tile)

    def add(self, picture: Picture) -> None:
        for mask in self._masks:
            self._alike[mask, picture.look & mask].append(picture)

    def find(self, look: int, facts: dict[str, Any], shrunk: Image.Image) -> Picture | None:
        """The best version, if there are several"""
        seen: set[str] = set()
        found = []
        for mask in self._masks:
            group = self._alike.get((mask, look & mask), ())
            if len(group) > _MOST_ALIKE:
                continue
            for other in group:
                if other.name in seen:
                    continue
                seen.add(other.name)
                if (
                    (look ^ other.look).bit_count() <= MAX_BITS
                    and may_match(facts, other.facts)
                    and (picture := self._open(other, shrunk.size))
                    and same_shrunk(shrunk, picture)
                ):
                    found.append(other)
        return max(found, key=lambda one: pixels(one.facts), default=None)

    def _open(self, picture: Picture, size: tuple[int, int]) -> Image.Image | None:
        if picture.shrunk is not None:
            return Image.frombytes("L", size, picture.shrunk())
        tile = self._tile(picture.facts["sha256"])
        return shrink(tile) if tile else None


def compare(config: Config, folder: Path) -> Iterator[Checked]:
    """Compares every photo and video below the folder with all areas."""
    config = with_current_areas(config)
    folder = folder.resolve()
    if not folder.is_dir():
        raise PreviewError(f"{folder} is no folder")
    for area in config.areas:
        root = area.path.resolve()
        if folder.is_relative_to(root) or root.is_relative_to(folder):
            raise PreviewError(f"{folder} belongs to the area {area.name}")
    previews = PreviewStore(config.library_dir)
    with open_snapshot(config.library_dir) as snapshot:
        if snapshot is None:
            raise PreviewError("Nothing to compare with yet. First start: picstead run")
        areas = {area.id for area in config.areas}
        known = _contents(snapshot, areas)
        pictures = library_pictures(snapshot, areas, previews)
    return _compare(folder, known, pictures, config.image_timeout_seconds)


def _contents(snapshot: sqlite3.Connection, areas: set[str]) -> dict[str, str]:
    rows = snapshot.execute(
        "SELECT area, path, sha256 FROM photo WHERE missing_since IS NULL ORDER BY path DESC"
    )
    return {row["sha256"]: f"{row['area']}/{row['path']}" for row in rows if row["area"] in areas}


def library_pictures(
    snapshot: sqlite3.Connection, areas: set[str], previews: PreviewStore
) -> Pictures:
    pictures = Pictures(previews)
    rows = snapshot.execute(
        """SELECT area, path, file.sha256, look, width, height,
            CASE taken_source WHEN 'exif' THEN taken_at END AS taken_at
        FROM photo JOIN file USING (area, path)
        WHERE missing_since IS NULL AND media = 'image' AND look IS NOT NULL
            AND width > 0 AND height > 0"""
    )
    seen = set()
    for row in rows:
        if row["area"] in areas and row["sha256"] not in seen:
            seen.add(row["sha256"])
            facts = {key: row[key] for key in ("sha256", "width", "height", "taken_at")}
            pictures.add(Picture(f"{row['area']}/{row['path']}", int(row["look"], 16), facts))
    return pictures


def _compare(
    folder: Path, known: dict[str, str], pictures: Pictures, timeout: float
) -> Iterator[Checked]:
    try:
        files = list_area(folder).found
    except OSError as error:
        raise PreviewError(f"Cannot read {folder}: {error}") from error
    here: dict[str, str] = {}
    with ImageWorker(timeout) as worker:
        for number, file in enumerate(files):
            if number and number % _REPORT_EVERY == 0:
                log.info("%s of %s files compared", number, len(files))
            # A name could look like a formula to a spreadsheet, but not with this in front.
            name = f"./{file.path}"
            path = folder / file.path
            try:
                sha256 = fingerprint(path)
            except OSError:
                yield Checked(name, file.size, "unreadable")
                continue
            if sha256 in known:
                yield Checked(name, file.size, "known", known[sha256])
                continue
            if sha256 in here:
                yield Checked(name, file.size, "repeated", here[sha256])
                continue
            here[sha256] = name
            if file.media == "video":
                # Only exact copies of videos are recognized.
                yield Checked(name, file.size, "new")
                continue
            facts = worker.analyze(path)
            if facts.images is None or not facts.width or not facts.height:
                yield Checked(name, file.size, "unreadable")
                continue
            shape = {
                "width": facts.width,
                "height": facts.height,
                "taken_at": facts.claims.get(("taken_at", "exif")),
            }
            bits = int(look(facts.images.tile), 16)
            shrunk = shrink(facts.images.tile)
            same = pictures.find(bits, shape, shrunk)
            if same is None or pixels(shape) > pixels(same.facts):
                pictures.add(Picture(name, bits, shape, shrunk.tobytes))
            if same is None:
                yield Checked(name, file.size, "new")
            elif same.shrunk is not None:
                yield Checked(name, file.size, "repeated", same.name)
            else:
                better = pixels(shape) > pixels(same.facts)
                yield Checked(name, file.size, "better" if better else "version", same.name)


def pixels(facts: dict[str, Any]) -> int:
    return int(facts["width"] * facts["height"])


def summary(checked: list[Checked]) -> str:
    """One line for each result that occurs"""
    counts = Counter(one.result for one in checked)
    sizes: Counter[str] = Counter()
    for one in checked:
        sizes[one.result] += one.size
    if not checked:
        return "There are no photos or videos in this folder."
    return "\n".join(
        f"{counts[result]:>7}  {meaning} ({sizes[result] / 1e9:.1f} GB)"
        for result, meaning in MEANING.items()
        if counts[result]
    )
