"""Checks whether files brought back from a backup are the same as in the library.

Only a trial shows that a backup works. This compares checksums with those of the index, so it
reads neither the library nor the backup itself, only the folder with the restored files.
"""

import json
import logging
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from picstead.areas import with_current_areas
from picstead.config import Config
from picstead.library import open_snapshot
from picstead.nightly.scan import Listing, fingerprint, list_area
from picstead.run_status import RESTORE_TEST

log = logging.getLogger(__name__)

_REPORT_EVERY = 200

# Area, folder in the area, and the folder among the restored files that corresponds to it
_Match = tuple[str, str, str]


class CheckError(Exception):
    """The check is not possible."""


@dataclass
class Report:
    files: int = 0
    bytes: int = 0
    same: int = 0
    # In the library, a file with this name has other contents.
    different: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    # Neither the name nor the contents are in the library.
    unknown: list[str] = field(default_factory=list)
    # In the library next to the restored files, but not restored
    missing: list[str] = field(default_factory=list)
    areas: list[str] = field(default_factory=list)
    # Folders of the library that the restored files belong to
    folders: list[str] = field(default_factory=list)
    # The latest run has not read all files of the library.
    incomplete: bool = False

    @property
    def passed(self) -> bool:
        """Only without any open question, because moving originals will rely on it"""
        open_questions = self.different or self.unreadable or self.unknown or self.missing
        return bool(self.same) and not open_questions


def check(config: Config, folder: Path) -> Report:
    """Compares the folder with the index and keeps the result for the web app."""
    config = with_current_areas(config)
    folder = folder.resolve()
    if not folder.is_dir():
        raise CheckError(f"{folder} is no folder")
    for area in config.areas:
        root = area.path.resolve()
        if folder.is_relative_to(root) or root.is_relative_to(folder):
            raise CheckError(f"{folder} belongs to the area {area.name}. Restore somewhere else")
    with open_snapshot(config.library_dir) as snapshot:
        if snapshot is None:
            raise CheckError("Nothing to compare with yet. First start: picstead run")
        areas = {area.id for area in config.areas}
        library = {
            (row["area"], row["path"]): row["sha256"]
            for row in snapshot.execute(
                "SELECT area, path, sha256 FROM photo WHERE missing_since IS NULL"
            )
            if row["area"] in areas
        }
        state = snapshot.execute("SELECT state FROM run ORDER BY id DESC LIMIT 1").fetchone()
    try:
        listing = list_area(folder)
    except OSError as error:
        raise CheckError(f"Cannot read {folder}: {error}") from error
    restored, unreadable = _fingerprints(folder, listing)
    report = _compare(library, restored)
    report.files = len(listing.found)
    report.bytes = sum(file.size for file in listing.found)
    report.unreadable = unreadable
    report.incomplete = state is not None and state["state"] != "ok"
    if report.files:
        _save(config.library_dir, report)
    return report


def _fingerprints(folder: Path, listing: Listing) -> tuple[dict[str, str], list[str]]:
    restored = {}
    unreadable = []
    for number, file in enumerate(listing.found):
        if number and number % _REPORT_EVERY == 0:
            log.info("%s of %s files checked", number, len(listing.found))
        try:
            restored[file.path] = fingerprint(folder / file.path)
        except OSError:
            unreadable.append(file.path)
    return restored, unreadable


def _compare(library: Mapping[tuple[str, str], str], restored: Mapping[str, str]) -> Report:
    report = Report()
    places: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for place, sha256 in library.items():
        places[sha256].append(place)
    open_files = dict(restored)
    missing = set()
    for (area, there, here), files in _matches(places, restored):
        if area not in report.areas:
            report.areas.append(area)
        # Only part of the folder may have been restored, for example one year.
        scope = _join(there, _common_folder(files))
        if (shown := _join(area, scope)) not in report.folders:
            report.folders.append(shown)
        for (other, path), sha256 in library.items():
            if other != area or not _is_below(path, scope):
                continue
            name = _join(here, path.removeprefix(there).lstrip("/"))
            if name not in restored:
                missing.add(f"{area}/{path}")
            elif name in open_files:
                del open_files[name]
                if restored[name] == sha256:
                    report.same += 1
                else:
                    report.different.append(name)
    for name, sha256 in open_files.items():
        # Somebody may have moved or renamed it after the backup.
        if sha256 in places:
            report.same += 1
        else:
            report.unknown.append(name)
    brought_back = set(restored.values())
    report.missing = sorted(name for name in missing if library[_split(name)] not in brought_back)
    report.different.sort()
    report.areas.sort()
    return report


def _matches(
    places: Mapping[str, list[tuple[str, str]]], restored: Mapping[str, str]
) -> Iterable[tuple[_Match, list[str]]]:
    """Which folders correspond to each other, and the files that show it

    The restored files may lie deeper or less deep than in the area. Copies in other folders
    would match as well, so the match with the most files goes first and keeps them.
    """
    votes: dict[_Match, list[str]] = defaultdict(list)
    for name, sha256 in restored.items():
        for area, path in places.get(sha256, ()):
            ours, theirs = path.split("/"), name.split("/")
            equal = 0
            while equal < min(len(ours), len(theirs)) and ours[-1 - equal] == theirs[-1 - equal]:
                equal += 1
            if equal:
                match = (
                    area,
                    "/".join(ours[: len(ours) - equal]),
                    "/".join(theirs[: len(theirs) - equal]),
                )
                votes[match].append("/".join(theirs[len(theirs) - equal :]))
    done: set[str] = set()
    for match, files in sorted(votes.items(), key=lambda item: (-len(item[1]), item[0])):
        names = {_join(match[2], file) for file in files}
        if not names <= done:
            yield match, [file for file in files if _join(match[2], file) not in done]
            done |= names


def _common_folder(files: Iterable[str]) -> str:
    folders = [PurePosixPath(file).parts[:-1] for file in files]
    common = []
    for parts in zip(*folders, strict=False):
        if len(set(parts)) > 1:
            break
        common.append(parts[0])
    return "/".join(common)


def _join(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder and name else folder or name


def _split(name: str) -> tuple[str, str]:
    area, _, path = name.partition("/")
    return area, path


def _is_below(path: str, folder: str) -> bool:
    return not folder or path.startswith(f"{folder}/")


def _save(folder: Path, report: Report) -> None:
    """Without names of files, because the web app also shows it to members of other areas."""
    entry: dict[str, Any] = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": report.files,
        "bytes": report.bytes,
        "same": report.same,
        "different": len(report.different),
        "unreadable": len(report.unreadable),
        "unknown": len(report.unknown),
        "missing": len(report.missing),
        "areas": report.areas,
    }
    draft = folder / f"{RESTORE_TEST}.new"
    draft.write_text(json.dumps(entry), encoding="utf-8")
    draft.replace(folder / RESTORE_TEST)


_NAMES = 10


def summary(report: Report, names_shown: int | None = _NAMES) -> str:
    """With None, all names are in the text."""
    if not report.files:
        return "There are no photos or videos in this folder."
    lines = [f"Compared with {_printable(folder)}" for folder in report.folders]
    lines.append(f"{report.same:>7}  the same as in the library")
    for names, meaning in (
        (report.different, "different from the file in the library"),
        (report.unreadable, "not readable"),
        (report.unknown, "not in the library"),
        (report.missing, "in the same folders of the library, but not restored"),
    ):
        if names:
            lines.append(f"{len(names):>7}  {meaning}")
            lines += [f"         {_printable(name)}" for name in names[:names_shown]]
            if names_shown is not None and len(names) > names_shown:
                lines.append("         ...")
    if report.incomplete and (report.unknown or report.different):
        lines.append(
            "The latest run has not read all files yet. Start picstead run, then try again."
        )
    if report.passed:
        lines.append("Passed: the restored folder is complete and the same as in the library.")
    elif report.same and not (report.different or report.unreadable):
        lines.append(
            "Not passed: the files found are the same, but the folder does not match the library."
        )
    else:
        lines.append("Not passed: this is no proof that the backup works.")
    return "\n".join(lines)


def _printable(name: str) -> str:
    """A name of a file could control the terminal."""
    return "".join(char if char.isprintable() else "?" for char in name)
