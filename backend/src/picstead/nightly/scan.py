"""Finds photos and videos below an area folder. Only reads, never changes anything."""

import hashlib
import os
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from picstead.run_status import ENTRIES_FILE

IMAGES = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".dng"})
VIDEOS = frozenset(
    {".mp4", ".mov", ".m4v", ".avi", ".mpg", ".mpeg", ".mts", ".m2ts", ".wmv", ".3gp", ".mkv"}
)
# Service folders of NAS systems and operating systems. Hidden folders are skipped as well.
_SKIPPED_FOLDERS = frozenset({"@eadir", "#recycle", "$recycle.bin", "system volume information"})


@dataclass(frozen=True)
class Found:
    path: str  # relative to the area, always with forward slashes
    media: str
    size: int
    mtime_ns: int


@dataclass
class Listing:
    found: list[Found] = field(default_factory=list)
    # Files that are neither photo nor video, counted by extension. They stay untouched.
    others: Counter[str] = field(default_factory=Counter)
    # Paths that exist but cannot be stored, for example with broken encoding.
    unusable: int = 0
    # Those with any file, relative to the area
    folders: set[str] = field(default_factory=set)


def list_area(root: Path) -> Listing:
    """List all files. Raises OSError if any folder is unreadable.

    A partial listing would make photos look deleted, so there is none.
    """
    listing = Listing()
    for entry in _walk(root):
        path = Path(entry.path).relative_to(root).as_posix()
        listing.folders.add(Path(path).parent.as_posix())
        if entry.name == ENTRIES_FILE:
            continue  # our own, see entries.py
        extension = Path(entry.name).suffix.lower()
        media = "image" if extension in IMAGES else "video" if extension in VIDEOS else None
        if media is None or entry.name.startswith("."):
            listing.others[extension.encode("utf-8", "replace").decode()] += 1
            continue
        try:
            path.encode("utf-8")
        except UnicodeEncodeError:
            listing.unusable += 1
            continue
        stat = entry.stat(follow_symlinks=False)
        listing.found.append(Found(path, media, stat.st_size, stat.st_mtime_ns))
    listing.found.sort(key=lambda item: item.path)
    return listing


def _walk(folder: Path | str) -> Iterator[os.DirEntry[str]]:
    with os.scandir(folder) as entries:
        for entry in entries:
            # Links could lead out of the area, for example into someone's private photos.
            if entry.is_symlink() or _is_junction(entry):
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name.lower() not in _SKIPPED_FOLDERS and not entry.name.startswith("."):
                    yield from _walk(entry.path)
            elif entry.is_file(follow_symlinks=False):
                yield entry


def _is_junction(entry: os.DirEntry[str]) -> bool:
    """Windows junctions act like links but are not reported as symlinks."""
    if os.name != "nt":
        return False
    # st_reparse_tag exists on Windows only. 0xA0000003 is IO_REPARSE_TAG_MOUNT_POINT.
    return getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) == 0xA0000003


def fingerprint(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
