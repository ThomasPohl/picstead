"""Storage for generated previews. The nightly run writes them, the service reads them.

Files are named after the fingerprint of the original. Moves therefore cost
nothing, and exact duplicates share their previews. Access is never decided
here: the service only looks up fingerprints of photos the user may see.
"""

import os
import re
import shutil
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

FOLDER = "previews"
_SUFFIXES = (".tile.jpg", ".preview.jpg")
_FULL = ".full.jpg"
_VIDEO = ".video.mp4"
_NAME = re.compile(r"([0-9a-f]{64})\.(?:tile\.jpg|preview\.jpg|full\.jpg|video\.mp4)(?:\.new)?")


@dataclass(frozen=True)
class Images:
    """Generated images of one photo as JPEG data."""

    tile: bytes  # square, for the timeline
    preview: bytes  # whole photo, for the full-screen view
    full: bytes | None = None  # all pixels, if browsers do not know the format of the original


class PreviewStore:
    def __init__(self, library_dir: Path) -> None:
        self._folder = library_dir / FOLDER

    def _path(self, sha256: str, suffix: str) -> Path:
        # Subfolders keep directories small enough for every file system.
        return self._folder / sha256[:2] / f"{sha256}{suffix}"

    def exists(self, sha256: str) -> bool:
        return all(self._path(sha256, suffix).is_file() for suffix in _SUFFIXES)

    def save(self, sha256: str, images: Images) -> None:
        contents = {_FULL: images.full, _SUFFIXES[0]: images.tile, _SUFFIXES[1]: images.preview}
        for suffix, content in contents.items():
            if content is not None:
                with self._new(sha256, suffix) as draft:
                    draft.write_bytes(content)

    @contextmanager
    def _new(self, sha256: str, suffix: str) -> Iterator[Path]:
        """A path for writing. The file only appears under its name once it is complete."""
        path = self._path(sha256, suffix)
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_name(f"{path.name}.new")
        try:
            yield draft
            if draft.exists():
                draft.replace(path)
        finally:
            draft.unlink(missing_ok=True)

    @contextmanager
    def new_video(self, sha256: str) -> Iterator[Path]:
        """For a converted video. An empty file says that the conversion is impossible."""
        with self._new(sha256, _VIDEO) as draft:
            yield draft

    def free_space(self) -> int:
        self._folder.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(self._folder).free

    def has_video(self, sha256: str) -> bool:
        return self._path(sha256, _VIDEO).is_file()

    def video(self, sha256: str) -> Path | None:
        path = self._path(sha256, _VIDEO)
        return path if path.is_file() and path.stat().st_size else None

    def full(self, sha256: str) -> Path | None:
        path = self._path(sha256, _FULL)
        return path if path.is_file() else None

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
