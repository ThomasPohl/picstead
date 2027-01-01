"""Finds photos whose sources name very different dates.

Usually a camera had the wrong clock, or a program wrote the day of a copy into the photo.
"""

from calendar import monthrange
from datetime import date

# Folders are often named after the first or last day of a longer journey.
_TOLERANCE = 31
# These name the day itself. One day may be lost between time zones.
_EXACT = frozenset({"exif", "video", "filename"})
_EXACT_TOLERANCE = 1


def contradict(first: str, first_source: str, second: str, second_source: str) -> bool:
    """Whether two dates, each only as precise as its source, are too far apart."""
    a, b = _days(first), _days(second)
    exact = first_source in _EXACT and second_source in _EXACT
    return max(a[0] - b[1], b[0] - a[1]) > (_EXACT_TOLERANCE if exact else _TOLERANCE)


def _days(value: str) -> tuple[int, int]:
    """The first and the last day that a date may mean"""
    year, month = int(value[:4]), int(value[5:7])
    if len(value) >= 10:
        day = date.fromisoformat(value[:10]).toordinal()
        return day, day
    last = monthrange(year, month)[1]
    return date(year, month, 1).toordinal(), date(year, month, last).toordinal()
