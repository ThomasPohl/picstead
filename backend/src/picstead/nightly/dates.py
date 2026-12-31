"""Dates found in file and folder names.

Dates are ISO strings in local time and only as precise as their source:
"2027-08-14T09:30:00", "2027-08-14" or "2027-08".
"""

import re
from datetime import datetime
from pathlib import PurePosixPath

_FILE_NAME = re.compile(
    r"(?<!\d)((?:19|20)\d\d)[-_]?(\d\d)[-_]?(\d\d)(?:[-_ T]?(\d\d)[-_.]?(\d\d)[-_.]?(\d\d))?(?!\d)"
)
_EVENT_FOLDER = re.compile(r"((?:19|20)\d\d)(\d\d)(\d\d)(?:_.*)?")
_MONTH_FOLDER = re.compile(r"((?:19|20)\d\d)-(\d\d)")


def _iso(year: str, month: str, day: str, *clock: str | None) -> str | None:
    text = f"{year}-{month}-{day}"
    if clock and None not in clock:
        text += "T" + ":".join(part or "" for part in clock)
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return None
    return text


def from_file_name(path: PurePosixPath) -> str | None:
    match = _FILE_NAME.search(path.stem)
    return _iso(*match.groups()) if match else None


def from_folder(path: PurePosixPath) -> str | None:
    """Date of the closest event folder (20270802_Name) or month folder (2027-08)."""
    for folder in path.parents:
        if match := _EVENT_FOLDER.fullmatch(folder.name):
            return _iso(*match.groups())
        if match := _MONTH_FOLDER.fullmatch(folder.name):
            day = _iso(match[1], match[2], "01")
            return day[:7] if day else None
    return None
