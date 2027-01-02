"""Albums that come from folder names. The nightly run finds them, the service shows them.

"2027/20270802_Urlaub_Hallstatt" becomes the album "Urlaub Hallstatt" of August 2, 2027.
Folders within such an event folder belong to it. Everywhere else the closest folder with
a name counts, but not folders for years and months or those that cameras create.
"""

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath

_YEAR = r"(?:19|20)\d\d"
_EVENT = re.compile(rf"{_YEAR}\d{{4}}[_ -]+(?=.*[^\W\d_])")
# At the start of a name: 20270802, 2027-08-02, 2027-08 or 2027, also twice for a period
_DATE = re.compile(rf"({_YEAR})(?:([-_.]?)(\d\d)(?:\2(\d\d))?)?(?!\d)[-_. ]*")
_CAMERA = re.compile(
    r"DCIM|Camera( Uploads| Roll)?|\d{3}(_?[A-Z0-9_]{5}|_\d{4}|MEDIA)", re.IGNORECASE
)
_MONTH = re.compile(
    r"[\d\W_]*(jan(uary?)?|feb(ruary?)?|märz|mrz|mar(ch)?|apr(il)?|mai|may|june?|juni|july?|juli"
    r"|aug(ust)?|sept?(ember)?|o[kc]t(ober)?|nov(ember)?|de[zc](ember)?)[\d\W_]*",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Album:
    id: str
    folder: str
    name: str
    # As precise as the folder name: "2027-08-02", "2027-08", "2027" or None
    date: str | None


def album_of(area: str, path: str) -> Album | None:
    """The album of the photo at this path."""
    folders = PurePosixPath(path).parts[:-1]
    events = [depth for depth, folder in enumerate(folders) if _EVENT.match(folder)]
    others = [depth for depth, folder in enumerate(folders) if has_name(folder)]
    if not events and not others:
        return None
    depth = events[0] if events else others[-1]
    folder = "/".join(folders[: depth + 1])
    # Stays the same as long as the folder does, so that addresses keep working.
    number = hashlib.sha256(f"{area}\0{folder}".encode()).hexdigest()[:16]
    name, taken = _split(folders[depth])
    return Album(number, folder, name, taken)


def event_folder(path: str) -> tuple[str, int] | None:
    """The folder of an event such as "20270802_Urlaub", and how many folders it lies in"""
    for depth, folder in enumerate(PurePosixPath(path).parts[:-1]):
        if _EVENT.match(folder):
            return folder, depth
    return None


def has_name(folder: str) -> bool:
    """Whether somebody chose the name, unlike those for years, months and cameras"""
    if _CAMERA.fullmatch(folder) or _MONTH.fullmatch(folder):
        return False
    return any(letter.isalpha() for letter in _split(folder)[0])


def _split(folder: str) -> tuple[str, str | None]:
    """Name and date of a folder."""
    first = _DATE.match(folder)
    rest = folder
    while match := _DATE.match(rest):
        rest = rest[match.end() :]
    name = " ".join(rest.replace("_", " ").split())
    return name, _iso(first[1], first[3], first[4]) if first else None


def _iso(year: str, month: str | None, day: str | None) -> str:
    """Leaves out parts that cannot be true, such as month 13 or day 0."""
    if not month or not 1 <= int(month) <= 12:
        return year
    try:
        return date(int(year), int(month), int(day or 0)).isoformat()
    except ValueError:
        return f"{year}-{month}"
