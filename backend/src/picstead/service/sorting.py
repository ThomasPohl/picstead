"""Finds out where photos would go if they were sorted into folders. Nothing is moved here.

The pattern is the one that albums.py understands: "2027/20270802_Urlaub_Hallstatt" for an
event, otherwise a folder for the month. Folders that already have a name stay as they are,
because somebody chose it. People can release such a folder, then its photos are sorted too.
If a folder has the photos of one event, it can also move to its year as a whole.
"""

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from pathlib import PurePosixPath
from typing import Any, Literal

from picstead.albums import album_of, event_folder, has_name
from picstead.library import UNDATED

Reason = Literal["album", "year", "date", "area"]
Stay = Literal["event", "named", "sorted", "undated"]

# An album such as "Die schönsten Bilder" is no event. Long journeys still are.
_LONGEST_DAYS = 60
# A few photos with a wrong date do not change what a folder is about: one of this many at
# each end.
_ODD_DATES = 20
_YEAR = re.compile(r"(?:19|20)\d\d")
# At the end of the names that the app proposes for trips: ", July 2027"
_PERIOD = re.compile(
    r",(?:[\s\d–-]|jan(?:uary|uar)|feb(?:ruary|ruar)|march|märz|april|may|mai|june|juni|july|juli"
    r"|august|september|o[ck]tober|november|de[cz]ember)+\d{4}\s*$",
    re.IGNORECASE,
)
# Not allowed in names on Windows and on network shares
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_MAX_NAME = 80
# Where new photos arrive, also from the apps of a NAS. Nobody chose these names for photos.
_INBOX = re.compile(
    r"eingang|inbox|import|uploads?|unsortiert|unsorted|mobilebackup|photolibrary", re.IGNORECASE
)
_COVERS = 4
_MOST_TARGETS = 300


@dataclass(frozen=True)
class Move:
    photo: str
    # Where the file is, and where it would be
    area: str
    path: str
    new_area: str
    new_path: str
    reason: Reason
    taken_at: str
    has_tile: bool


@dataclass
class NamedFolder:
    area: str
    path: str
    # Photos with a date. The others stay even if the folder is released.
    photos: int = 0


@dataclass
class Plan:
    moves: list[Move] = field(default_factory=list)
    # Photos that stay, by reason
    stays: Counter[Stay] = field(default_factory=Counter)
    # Files that would get a new name, because another one has it already
    renamed: int = 0
    # Folders of one event that are not in the folder of their year
    outside: int = 0
    # Folders with a name that hold photos, released or not, by number
    named: dict[str, NamedFolder] = field(default_factory=dict)


@dataclass(frozen=True)
class _Event:
    days: int
    folder: str


def plan(
    snapshot: sqlite3.Connection,
    areas: Sequence[str],
    *,
    years: bool,
    release: Collection[str] = (),
) -> Plan:
    """With `years`, whole folders of one event would move into the folder of their year.

    `release` has the numbers of named folders whose photos are sorted like all others.
    """
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT visible.id, photo.area, visible.area AS new_area, photo.path, visible.taken_at,
            video.path AS video, visible.color IS NOT NULL AS has_tile
        FROM visible JOIN photo ON photo.id = visible.id
        LEFT JOIN photo AS video ON video.id = visible.live
        WHERE visible.area IN ({marks}) AND photo.area IN ({marks})
        ORDER BY visible.taken_at, photo.path""",  # noqa: S608
        (*areas, *areas),
    ).fetchall()
    events = _events(snapshot, areas)
    whole = _whole_folders(rows)
    result = Plan()
    outside: set[tuple[str, ...]] = {(area, folder) for area, folder in whole}
    wanted: list[tuple[sqlite3.Row, str, Reason]] = []
    # Names on network shares differ in more than upper and lower case.
    taken: set[tuple[str, str]] = set()
    for row in rows:
        event = event_folder(row["path"])
        if event and event[0][:4] != PurePosixPath(row["path"]).parts[max(event[1] - 1, 0)]:
            outside.add((row["area"], *PurePosixPath(row["path"]).parts[: event[1] + 1]))
        own = events.get(row["id"])
        named = None if event or own else _named(row["area"], row["path"])
        if named:
            number = _number(row["area"], named)
            if row["taken_at"] != UNDATED:
                known = result.named.setdefault(number, NamedFolder(row["area"], named))
                known.photos += 1
            if number in release:
                named = None
        target = _target(row, event, own, named, years)
        if target == "named" and years and (moved := _with_folder(row, whole)):
            target = moved, "year"
        if target in ("event", "named", "sorted", "undated") and row["area"] == row["new_area"]:
            result.stays[target] += 1
            for path in filter(None, (row["path"], row["video"])):
                taken.add((row["area"], path.lower()))
        elif isinstance(target, tuple):
            wanted.append((row, *target))
        else:
            # Only the area changes.
            folder = str(PurePosixPath(row["path"]).parent)
            wanted.append((row, "" if folder == "." else folder, "area"))
    # Other files that are not shown, for example in the trash, keep their place as well.
    moving = {(row["area"], row["path"].lower()) for row, _, _ in wanted}
    moving |= {(row["area"], row["video"].lower()) for row, _, _ in wanted if row["video"]}
    for row in snapshot.execute("SELECT area, path FROM photo WHERE missing_since IS NULL"):
        if (place := (row["area"], row["path"].lower())) not in moving:
            taken.add(place)
    for row, folder, reason in wanted:
        paths = [row["path"], *([row["video"]] if row["video"] else [])]
        names, renamed = _free(row["new_area"], folder, paths, taken)
        result.renamed += len(names) if renamed else 0
        result.moves += [
            Move(
                row["id"],
                row["area"],
                path,
                row["new_area"],
                name,
                reason,
                row["taken_at"],
                bool(row["has_tile"]),
            )
            for path, name in zip(paths, names, strict=True)
        ]
    result.outside = len(outside)
    return result


def summary(plan: Plan) -> dict[str, Any]:
    """For the app: one entry for each new folder, the latest first"""
    groups: defaultdict[tuple[str, str, str], list[Move]] = defaultdict(list)
    for move in plan.moves:
        groups[move.area, move.new_area, folder_of(move.new_path)].append(move)
    targets = []
    for (source, area, folder), moves in groups.items():
        sources = Counter(folder_of(move.path) for move in moves)
        photos = list(dict.fromkeys(move.photo for move in moves if move.has_tile))
        step = max(1, len(photos) // _COVERS)
        targets.append(
            {
                # The area where the files are now
                "source": source,
                "area": area,
                "folder": folder,
                "reason": moves[0].reason,
                "photos": len({move.photo for move in moves}),
                "from": [name for name, _ in sources.most_common(3)],
                "sources": len(sources),
                "covers": photos[::step][:_COVERS],
                "latest": max(move.taken_at for move in moves),
            }
        )
    targets.sort(key=lambda target: (target["latest"], target["folder"]), reverse=True)
    return {
        "photos": len({move.photo for move in plan.moves}),
        "total": len(targets),
        "targets": targets[:_MOST_TARGETS],
        "stays": dict(plan.stays),
        "renamed": plan.renamed,
        "outside": plan.outside,
        "named": [
            {"id": number, "area": folder.area, "folder": folder.path, "photos": folder.photos}
            for number, folder in sorted(
                plan.named.items(), key=lambda item: (-item[1].photos, item[1].path)
            )
        ],
    }


def table(plan: Plan) -> Iterator[tuple[str, str, str, str]]:
    """Every file: area and path now, area and path then"""
    # A name could look like a formula to a spreadsheet, but not with this in front.
    for move in plan.moves:
        yield move.area, f"./{move.path}", move.new_area, f"./{move.new_path}"


def _target(
    row: sqlite3.Row,
    event: tuple[str, int] | None,
    own: _Event | None,
    named: str | None,
    years: bool,
) -> tuple[str, Reason] | Stay:
    """A new folder, or why the photo stays in its own"""
    parts = PurePosixPath(row["path"]).parts[:-1]
    if event:
        folder, depth = event
        # Folders within an event stay together.
        new = (folder[:4], *parts[depth:])
        return ("/".join(new), "year") if years and new != parts else "event"
    if own:
        return own.folder, "album"
    if named:
        return "named"
    taken_at = row["taken_at"]
    if taken_at == UNDATED:
        return "undated"
    year, month = taken_at[:4], taken_at[5:7]
    folder = year if month == "00" else f"{year}/{year}-{month}"
    return "sorted" if folder == "/".join(parts) else (folder, "date")


def _whole_folders(rows: Sequence[sqlite3.Row]) -> dict[tuple[str, str], str]:
    """Where folders with a name would be in the folder of their year, if all is one event.

    The outermost folder counts, so that the folders within it stay together.
    """
    days: defaultdict[tuple[str, str], list[str]] = defaultdict(list)
    photos: Counter[tuple[str, str]] = Counter()
    # Folders with a name directly within another one, and whether that has photos of its own
    within: defaultdict[tuple[str, str], set[str]] = defaultdict(set)
    direct = set()
    mixed = set()
    known = set()
    for row in rows:
        area, path = row["area"], row["path"]
        folders = PurePosixPath(path).parts[:-1]
        known |= {(area, "/".join(folders[: depth + 1]).lower()) for depth in range(len(folders))}
        names = _names_above(path)
        if event_folder(path):
            mixed |= {(area, name) for name in names}
            continue
        if not names or _named(area, path) is None:
            continue
        for name, inner in zip(names, [*names[1:], None], strict=True):
            photos[area, name] += 1
            if len(row["taken_at"]) >= 10 and row["taken_at"] != UNDATED:
                days[area, name].append(row["taken_at"][:10])
            if inner:
                within[area, name].add(inner)
            else:
                direct.add((area, name))
    found: dict[tuple[str, str], str] = {}
    for place in sorted(photos):
        area, name = place
        dated = sorted(days[place])
        outer = PurePosixPath(name).parents
        if (
            place in mixed
            or 2 * len(dated) < photos[place]
            or any((area, str(folder)) in found for folder in outer)
            # Only a cover for the folder that matters, such as "Trips"
            or (place not in direct and len(within[place]) == 1)
        ):
            continue
        odd = len(dated) // _ODD_DATES
        first, last = dated[odd], dated[-1 - odd]
        if (date.fromisoformat(last) - date.fromisoformat(first)).days > _LONGEST_DAYS:
            continue
        number = 1
        base = target = f"{first[:4]}/{PurePosixPath(name).name}"
        # Two folders called "Beach" are not the same event.
        while (area, target.lower()) in known:
            number += 1
            target = f"{base}_{number}"
        known.add((area, target.lower()))
        found[place] = target
    return found


def _names_above(path: str) -> list[str]:
    """Folders with a name around a photo, the outermost first. None if they are in a year."""
    parts = PurePosixPath(path).parts[:-1]
    start = 2 if parts[:1] == ("Import",) else 0
    if any(map(_YEAR.fullmatch, parts[start:])):
        return []
    event = event_folder(path)
    end = event[1] if event else len(parts)
    return ["/".join(parts[: n + 1]) for n in range(start, end) if has_name(parts[n])]


def _with_folder(row: sqlite3.Row, whole: dict[tuple[str, str], str]) -> str | None:
    """The new folder of a photo that moves together with everything around it"""
    parts = PurePosixPath(row["path"]).parts[:-1]
    for depth in range(1, len(parts) + 1):
        if target := whole.get((row["area"], "/".join(parts[:depth]))):
            return "/".join((target, *parts[depth:]))
    return None


def _named(area: str, path: str) -> str | None:
    """The folder whose name somebody chose, if the photo is in one"""
    parts = PurePosixPath(path).parts[:-1]
    # An import keeps the albums of the cloud: Import/<export>/<album>
    start = 2 if parts[:1] == ("Import",) else 0
    folders = parts[start:]
    album = album_of(area, "/".join((*folders, "photo")))
    if album is None or any(map(_INBOX.fullmatch, folders)):
        return None
    return "/".join((*parts[:start], album.folder))


def _number(area: str, folder: str) -> str:
    """Short enough to send many of them in an address"""
    return sha256(f"{area}\0{folder}".encode()).hexdigest()[:16]


def _events(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, _Event]:
    """Albums made by hand that cover a few days, by photo. The shortest one counts."""
    marks = ", ".join("?" * len(areas))
    members: defaultdict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    for row in snapshot.execute(
        f"""SELECT own_album.id AS album, name, visible.id, taken_at
        FROM log.own_album JOIN log.own_album_photo AS member ON member.album = own_album.id
        JOIN visible ON visible.id = member.photo AND visible.area = own_album.area
        WHERE deleted = 0 AND own_album.area IN ({marks}) ORDER BY own_album.id, visible.id""",  # noqa: S608
        areas,
    ):
        members[row["album"], row["name"]].append(row)
    found: dict[str, _Event] = {}
    for (_, name), rows in members.items():
        days = sorted(row["taken_at"][:10] for row in rows if len(row["taken_at"]) >= 10)
        # The folder starts with the date already.
        name = clean(_PERIOD.sub("", name)) or clean(name)
        if not days or not name:
            continue
        first = date.fromisoformat(days[0])
        length = (date.fromisoformat(days[-1]) - first).days
        if length > _LONGEST_DAYS:
            continue
        event = _Event(length, f"{first:%Y}/{first:%Y%m%d}_{name}")
        for row in rows:
            known = found.get(row["id"])
            if known is None or (event.days, event.folder) < (known.days, known.folder):
                found[row["id"]] = event
    return found


def clean(name: str) -> str:
    """A name for a folder on every system: "Urlaub: Hallstatt " becomes "Urlaub_Hallstatt"."""
    name = "_".join(_FORBIDDEN.sub(" ", name).split())
    return name[:_MAX_NAME].strip("._ ")


def _free(
    area: str, folder: str, paths: Sequence[str], taken: set[tuple[str, str]]
) -> tuple[list[str], bool]:
    """New paths for files that belong together. They keep their names if possible."""
    files = [PurePosixPath(path) for path in paths]
    number = 1
    while True:
        end = f"_{number}" if number > 1 else ""
        names = [str(PurePosixPath(folder, f"{file.stem}{end}{file.suffix}")) for file in files]
        places = {(area, name.lower()) for name in names}
        if not places & taken:
            taken |= places
            return names, number > 1
        number += 1


def folder_of(path: str) -> str:
    folder = str(PurePosixPath(path).parent)
    return "" if folder == "." else folder
