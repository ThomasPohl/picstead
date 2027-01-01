"""Dates found in file and folder names.

Dates are ISO strings in local time and only as precise as their source:
"2027-08-14T09:30:00", "2027-08-14" or "2027-08".
"""

import re
from datetime import datetime, timedelta
from pathlib import PurePosixPath

# Either six digits, or parts with separators. Without seconds, "12-15" could also be a number,
# so such a time needs a separator that only times have, or a word in front.
_CLOCK = r"""(?:
    [-_\ T]?(?P<time>\d{6})(?:\d{3})?
    | (?:[-_\ T]|[-_\ ]*(?:at|um)[-_\ ])
        (?P<hour>\d\d?)[-_.:](?P<minute>\d\d)[-_.:](?P<second>\d\d)
        (?:\s?(?P<half>[AP]M))?
    | (?:[-_\ T]|[-_\ ]*(?:at|um)[-_\ ])
        (?P<short_hour>\d\d?)[.:h](?P<short_minute>\d\d)
        (?:\s?(?P<short_half>[AP]M))?
    )?(?!\d)"""
_YEAR_FIRST = re.compile(
    r"(?<!\d)(?P<year>(?:19|20)\d\d)(?P<gap>[-_.\ ]?)(?P<month>\d\d)(?P=gap)(?P<day>\d\d)" + _CLOCK,
    re.VERBOSE | re.IGNORECASE,
)
_YEAR_LAST = re.compile(
    r"(?<!\d)(?P<day>\d\d?)(?P<gap>[-_.\ ])(?P<month>\d\d?)(?P=gap)(?P<year>(?:19|20)\d\d)"
    + _CLOCK,
    re.VERBOSE | re.IGNORECASE,
)
# Milliseconds since 1970, as some apps name their pictures
_MOMENT = re.compile(r"(?<!\d)1\d{12}(?!\d)")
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
    name = path.stem
    for pattern in (_YEAR_FIRST, _YEAR_LAST):
        for match in pattern.finditer(name):
            if found := _from_match(match):
                # These phones name their photos in UTC, so the time would be wrong.
                return found[:10] if name.startswith("PXL_") else found
    for moment in _MOMENT.findall(name):
        taken = datetime.fromtimestamp(int(moment) / 1000)
        if taken <= datetime.now() + timedelta(days=1):
            return taken.isoformat(timespec="seconds")
    return None


def _from_match(match: re.Match[str]) -> str | None:
    year, month, day = match["year"], match["month"].zfill(2), match["day"].zfill(2)
    if int(month) > 12 and match.re is _YEAR_LAST and match["gap"] != ".":
        month, day = day, month  # American order
    clock = _clock(match)
    # Digits that are no time may be a counter.
    return (clock and _iso(year, month, day, *clock)) or _iso(year, month, day)


def _clock(match: re.Match[str]) -> tuple[str, str, str] | None:
    if digits := match["time"]:
        return digits[:2], digits[2:4], digits[4:]
    hour = match["hour"] or match["short_hour"]
    if not hour:
        return None
    half = (match["half"] or match["short_half"] or "").upper()
    if half:
        if not 1 <= int(hour) <= 12:
            return None
        hour = str(int(hour) % 12 + (12 if half == "PM" else 0))
    return hour.zfill(2), match["minute"] or match["short_minute"], match["second"] or "00"


def from_folder(path: PurePosixPath) -> str | None:
    """Date of the closest event folder (20270802_Name) or month folder (2027-08)."""
    for folder in path.parents:
        if match := _EVENT_FOLDER.fullmatch(folder.name):
            return _iso(*match.groups())
        if match := _MONTH_FOLDER.fullmatch(folder.name):
            day = _iso(match[1], match[2], "01")
            return day[:7] if day else None
    return None
