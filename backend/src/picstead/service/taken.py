"""Dates that somebody entered by hand. They count more than everything a file says.

A date is only as precise as known, like those of the nightly run: "2005-08-14T15:30:00",
"2005-08-14" or "2005-08". By hand, a year is possible too: "2005-00" sorts below all
months of that year.
"""

import re
import sqlite3
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from picstead.database import transaction

_FORMAT = re.compile(r"(\d{4})-(\d\d)(?:-(\d\d)(?:T(\d\d:\d\d)(:\d\d)?)?)?")
_OLDEST = 1800
_WITH_TIME = len("2005-08-14T15:30:00")


def clean(value: str) -> str:
    """Raises ValueError if this is no plausible date."""
    match = _FORMAT.fullmatch(value)
    if not match:
        raise ValueError("Not a date")
    year, month, day, clock, seconds = match.groups()
    if not _OLDEST <= int(year) <= date.today().year + 1:
        raise ValueError("Not a plausible year")
    if month == "00" and day is None:
        return value
    datetime.fromisoformat(f"{year}-{month}-{day or '01'}T{clock or '00:00'}{seconds or ''}")
    return f"{value}:00" if clock and not seconds else value


def set_all(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    value: str | None,
) -> int:
    """The same date for all. None lets the file decide again. Returns the number of photos."""
    return _store(log, id, user, [(photo, value) for photo in photos])


def use_source(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    source: str,
) -> int:
    """Every photo gets the date that this source names. Those without one stay as they are."""
    found = []
    for photo in photos:
        claim = snapshot.execute(
            """SELECT value FROM claim
            WHERE area = ? AND path = ? AND field = 'taken_at' AND source = ?""",
            (photo["area"], photo["path"], source),
        ).fetchone()
        if claim:
            found.append((photo, claim["value"]))
    return _store(log, id, user, found)


def shift(
    log: sqlite3.Connection,
    snapshot: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    minutes: int,
) -> int:
    """For a camera whose clock was wrong. Photos without a time of day stay as they are."""
    found = []
    for photo in photos:
        row = snapshot.execute("SELECT taken_at FROM dated WHERE id = ?", (photo["id"],)).fetchone()
        if row is None or len(row["taken_at"]) != _WITH_TIME:
            continue
        try:
            moved = datetime.fromisoformat(row["taken_at"]) + timedelta(minutes=minutes)
            found.append((photo, clean(moved.isoformat(timespec="seconds"))))
        except (ValueError, OverflowError):
            continue  # would be before the first cameras, or in the future
    return _store(log, id, user, found)


def changed_by(log: sqlite3.Connection, id: str) -> list[str]:
    """The photos of an earlier change"""
    rows = log.execute("SELECT photo FROM taken_change WHERE id = ?", (id,))
    return [row["photo"] for row in rows]


def undo(
    log: sqlite3.Connection, *, id: str, user: str, photos: Sequence[sqlite3.Row], change: str
) -> int:
    """These photos get back what was entered before an earlier change, or nothing."""
    before = []
    for photo in photos:
        row = log.execute(
            """SELECT value FROM taken_change WHERE photo = ? AND number <
                (SELECT number FROM taken_change WHERE id = ? AND photo = ?)
            ORDER BY number DESC LIMIT 1""",
            (photo["id"], change, photo["id"]),
        ).fetchone()
        before.append((photo, row["value"] if row else None))
    return _store(log, id, user, before)


def _store(
    log: sqlite3.Connection, id: str, user: str, values: Sequence[tuple[sqlite3.Row, str | None]]
) -> int:
    """Log a change and apply it. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        known = log.execute("SELECT count(*) FROM taken_change WHERE id = ?", (id,)).fetchone()[0]
        if known:
            return int(known)
        log.executemany(
            """INSERT INTO taken_change (id, made_at, user, photo, area, path, sha256, value)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (id, now, user, photo["id"], photo["area"], photo["path"], photo["sha256"], value)
                for photo, value in values
            ],
        )
        log.executemany("DELETE FROM taken WHERE photo = ?", [(row["id"],) for row, _ in values])
        log.executemany(
            "INSERT INTO taken (photo, value) VALUES (?, ?)",
            [(photo["id"], value) for photo, value in values if value is not None],
        )
    return len(values)
