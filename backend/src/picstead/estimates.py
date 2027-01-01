"""Guesses the town of photos without a position from others that belong to them.

Only photos of the same area count, so that nothing from a private area shows elsewhere.
The guess is marked in the timeline and made anew by every run:

1. The same camera was in this town within three hours before or after.
2. Photos of the same event were taken there, on the same day if there are any.

Without a clear majority for one town there is no guess.
"""

import sqlite3
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta

_NEAR = timedelta(hours=3)
# Folders over a longer time are collections and not an event.
_LONGEST_EVENT = timedelta(days=31)
_MAJORITY = 0.8
# One photo says little about a whole event.
_LEAST = 2
# Files that were sent or copied have the time of that in their name, not that of the photo.
_CAMERA_TIME = ("exif", "video", "gps")


def estimate_places(connection: sqlite3.Connection) -> int:
    """Fill the gaps in the timeline. Returns their number."""
    rows = connection.execute(
        "SELECT id, area, album, camera, taken_at, taken_source, place FROM timeline"
    ).fetchall()
    cameras: defaultdict[tuple[str, str], list[tuple[datetime, int]]] = defaultdict(list)
    days: defaultdict[tuple[str, str], Counter[int]] = defaultdict(Counter)
    span: dict[str, tuple[date, date]] = {}
    for row in rows:
        day = _day(row["taken_at"])
        if row["album"] and day:
            first, last = span.get(row["album"], (day, day))
            span[row["album"]] = min(first, day), max(last, day)
        if row["place"] is None:
            continue
        if row["album"]:
            days[row["album"], row["taken_at"][:10] if day else ""][row["place"]] += 1
        time = _time(row)
        if time and row["camera"]:
            cameras[row["area"], row["camera"]].append((time, row["place"]))
    for spots in cameras.values():
        spots.sort()
    events: defaultdict[str, Counter[int]] = defaultdict(Counter)
    for (album, _), places in days.items():
        events[album].update(places)

    found = []
    for row in rows:
        if row["place"] is not None:
            continue
        place, time = None, _time(row)
        if time and row["camera"]:
            spots = cameras[row["area"], row["camera"]]
            start = bisect_left(spots, (time - _NEAR, -1))
            end = bisect_right(spots, time + _NEAR, key=lambda spot: spot[0])
            place = _clear(Counter(spot[1] for spot in spots[start:end]).items(), 1)
        first, last = span.get(row["album"], (date.min, date.max))
        if not place and row["album"] and last - first <= _LONGEST_EVENT:
            same_day = days.get((row["album"], row["taken_at"][:10]))
            place = _clear((same_day or events[row["album"]]).items(), _LEAST)
        if place:
            found.append((place, row["id"]))
    connection.executemany("UPDATE timeline SET place = ?, estimated = 1 WHERE id = ?", found)
    return len(found)


def _clear(places: Iterable[tuple[int, int]], least: int) -> int | None:
    """The town of nearly all photos. 0 stands for positions far from any town."""
    counts = dict(places)
    if not counts:
        return None
    place = max(counts, key=lambda place: counts[place])
    total = sum(counts.values())
    return place if total >= least and counts[place] >= _MAJORITY * total else None


def _day(taken_at: str) -> date | None:
    try:
        return date.fromisoformat(taken_at[:10]) if len(taken_at) >= 10 else None
    except ValueError:
        return None


def _time(row: sqlite3.Row) -> datetime | None:
    if row["taken_source"] not in _CAMERA_TIME or len(row["taken_at"]) < 16:
        return None
    return datetime.fromisoformat(row["taken_at"]).replace(tzinfo=None)
