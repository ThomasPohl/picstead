"""Storage for generated previews. The nightly run writes them, the service reads them.

Files are named after the fingerprint of the original. Moves therefore cost
nothing, and exact duplicates share their previews. Access is never decided
here: the service only looks up fingerprints of photos the user may see.
"""

import os
import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

FOLDER = "previews"
_SUFFIXES = (".tile.jpg", ".preview.jpg")
_NAME = re.compile(r"([0-9a-f]{64})\.(?:tile|preview)\.jpg(?:\.new)?")


@dataclass(frozen=True)
class Images:
    """Generated images of one photo as JPEG data."""

    tile: bytes  # square, for the timeline
    preview: bytes  # whole photo, for the full-screen view


class PreviewStore:
    def __init__(self, library_dir: Path) -> None:
        self._folder = library_dir / FOLDER

    def _path(self, sha256: str, suffix: str) -> Path:
        # Subfolders keep directories small enough for every file system.
        return self._folder / sha256[:2] / f"{sha256}{suffix}"

    def exists(self, sha256: str) -> bool:
        return all(self._path(sha256, suffix).is_file() for suffix in _SUFFIXES)

    def save(self, sha256: str, images: Images) -> None:
        for suffix, content in zip(_SUFFIXES, (images.tile, images.preview), strict=True):
            path = self._path(sha256, suffix)
            path.parent.mkdir(parents=True, exist_ok=True)
            draft = path.with_name(f"{path.name}.new")
            draft.write_bytes(content)
            draft.replace(path)

    def tile(self, sha256: str) -> bytes:
        """The tile, or nothing if there is none."""
        return self._read(sha256, _SUFFIXES[0])

    def preview(self, sha256: str) -> bytes:
        """The large preview, or nothing if there is none."""
        return self._read(sha256, _SUFFIXES[1])

    def _read(self, sha256: str, suffix: str) -> bytes:
        try:
            return self._path(sha256, suffix).read_bytes()
        except FileNotFoundError:
            return b""

    def remove_except(self, needed: Collection[str]) -> int:
        """Delete previews of photos that no longer exist. Leaves foreign files alone."""
        removed = 0
        if not self._folder.is_dir():
            return removed
        for folder in self._folder.iterdir():
            if not folder.is_dir():
                continue
            for entry in list(os.scandir(folder)):
                name = _NAME.fullmatch(entry.name)
                if name and (name[1] not in needed or entry.name.endswith(".new")):
                    try:
                        Path(entry.path).unlink()
                    except PermissionError:
                        continue  # Windows: still being read, the next run retries
                    removed += 1
        return removed
