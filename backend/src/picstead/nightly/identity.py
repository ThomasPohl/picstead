"""Decides which known photo a file belongs to, so that numbers survive moves."""

from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath


@dataclass(frozen=True)
class Known:
    id: str
    path: str
    sha256: str
    missing: bool


@dataclass
class Matches:
    unchanged: list[Known] = field(default_factory=list)
    moved: list[tuple[Known, str]] = field(default_factory=list)  # photo, new path
    changed: list[Known] = field(default_factory=list)  # same path, new content
    added: list[str] = field(default_factory=list)
    missing: list[Known] = field(default_factory=list)


def match(
    photos: Collection[Known], files: Mapping[str, str], undecided: Collection[str] = ()
) -> Matches:
    """Match photos with files (path -> fingerprint) of one area.

    `undecided` paths exist but were not read this time. Their photos stay as they are.
    """
    result = Matches()
    free_files = dict(files)
    free_photos: dict[str, Known] = {}
    waiting = set(undecided)

    # Prefer photos that are present: a missing one may share path and content with them.
    for photo in sorted(photos, key=lambda item: (item.missing, item.path, item.id)):
        if photo.path in waiting and not photo.missing:
            continue
        if free_files.get(photo.path) == photo.sha256:
            del free_files[photo.path]
            result.unchanged.append(photo)
        else:
            free_photos[photo.id] = photo

    by_content: defaultdict[str, list[Known]] = defaultdict(list)
    for photo in free_photos.values():
        by_content[photo.sha256].append(photo)
    for path in sorted(free_files):
        if candidates := by_content.get(free_files[path]):
            name = PurePosixPath(path).name
            # Photos that were there until now are more likely than those long gone.
            best = min(
                candidates, key=lambda item: (item.missing, PurePosixPath(item.path).name != name)
            )
            candidates.remove(best)
            del free_photos[best.id], free_files[path]
            result.moved.append((best, path))

    by_path = {photo.path: photo for photo in free_photos.values() if not photo.missing}
    for path in sorted(free_files):
        if edited := by_path.get(path):
            del free_photos[edited.id]
            result.changed.append(edited)
        else:
            result.added.append(path)

    result.missing = [photo for photo in free_photos.values() if not photo.missing]
    return result
