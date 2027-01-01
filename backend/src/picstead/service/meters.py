"""Meter readings: what the nightly run has read in photos, corrected by hand.

The view `meter_photo` in changes.py has one row for every photo of a meter. An entry by hand
replaces all that was read. Photos that could not be read are listed too, so that somebody can
enter the number.
"""

import sqlite3
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from picstead.database import transaction
from picstead.library import UNDATED
from picstead.service.stacks import Stacks
from picstead.service.timeline import compact

Kind = Literal["power", "gas", "water"]
# Like a theme that somebody has hidden, see highlights.py
HIDDEN = "meters"


@dataclass(frozen=True)
class Entry:
    kind: Kind
    # With a point, and without zeros in front
    value: str
    register: str | None = None
    meter: str | None = None


def find(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, Any]:
    """Series of readings of the same meter, oldest first, and photos that need an entry"""
    rows = snapshot.execute(
        f"""SELECT visible.*, NULL AS place_name, found.hand, found.kind, found.value,
            found.register, found.meter, found.sure
        FROM meter_photo AS found JOIN visible USING (id)
        WHERE found.area IN ({", ".join("?" * len(areas))})
        ORDER BY visible.taken_at, visible.id""",  # noqa: S608
        areas,
    ).fetchall()
    kinds = {row["meter"]: row["kind"] for row in rows if row["meter"] and row["kind"]}
    # The only meter of its kind is also the one in photos without a readable number.
    numbers: defaultdict[str, set[str]] = defaultdict(set)
    registers: defaultdict[tuple[str, str | None], set[str]] = defaultdict(set)
    for row in rows:
        if row["kind"] and row["meter"]:
            numbers[row["kind"]].add(row["meter"])

    def meter_of(row: sqlite3.Row) -> str | None:
        known = numbers[row["kind"]]
        return row["meter"] or (next(iter(known)) if len(known) == 1 else None)

    for row in rows:
        if row["register"]:
            registers[row["kind"], meter_of(row)].add(row["register"])

    series: defaultdict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    unread = []
    seen = set()
    for row in rows:
        kind = row["kind"] or kinds.get(row["meter"])
        entry = {
            "photo": compact([row])[0],
            "kind": kind,
            "value": row["value"],
            "register": row["register"],
            "meter": row["meter"],
            "sure": bool(row["sure"]),
            "hand": bool(row["hand"]),
        }
        # With several numbers on one meter, one has to know which one this is.
        unclear = kind and not row["register"] and registers[kind, meter_of(row)]
        if kind is None or row["value"] is None or row["taken_at"] == UNDATED or unclear:
            # An entry also counts for the copies.
            if row["sha256"] not in seen:
                seen.add(row["sha256"])
                unread.append(entry)
            continue
        found = series[kind, meter_of(row) or "", row["register"] or ""]
        # Copies of a photo, or several photos of the same moment
        if found and _same(found[-1], entry):
            continue
        found.append(entry)
    for entry in unread:
        if entry["kind"] and entry["value"] and not entry["register"]:
            entry["register"] = _closest(series, entry)
    for found in series.values():
        fits = _rising([Decimal(entry["value"]) for entry in found])
        for position, entry in enumerate(found):
            entry["fits"] = position in fits
    return {
        "series": [
            {"kind": kind, "meter": meter or None, "register": register or None, "readings": found}
            for (kind, meter, register), found in sorted(series.items())
        ],
        # The newest first, because somebody may still remember them.
        "unread": unread[::-1],
    }


def _closest(
    series: Mapping[tuple[str, str, str], list[dict[str, Any]]], entry: dict[str, Any]
) -> str | None:
    """A guess which of its numbers a meter shows, for somebody to confirm"""
    distances = [
        (abs(Decimal(reading["value"]) - Decimal(entry["value"])), register)
        for (kind, meter, register), readings in series.items()
        if kind == entry["kind"] and register and entry["meter"] in (meter, None)
        for reading in readings
    ]
    return min(distances, default=(0, None))[1]


def _same(one: dict[str, Any], other: dict[str, Any]) -> bool:
    """On the same day"""
    days = [str(entry["photo"][1])[:10] for entry in (one, other)]
    return days[0] == days[1] and one["value"] == other["value"]


def _rising(values: Sequence[Decimal]) -> set[int]:
    """Positions of the longest part that never goes down. All others must be wrong.

    Of several with the same length, the one that grows least: a wrong number is usually
    far off, because a digit is missing or misread.
    """
    # For every position as the end: length, value at the start, and the one before
    best: list[tuple[int, Decimal, int | None]] = []
    for position, value in enumerate(values):
        longest: tuple[int, Decimal, int | None] = (1, value, None)
        for earlier in range(position):
            if values[earlier] <= value:
                length, start, _ = best[earlier]
                if (length + 1, start) > longest[:2]:
                    longest = (length + 1, start, earlier)
        best.append(longest)
    found: set[int] = set()
    current = max(
        range(len(values)),
        key=lambda position: (best[position][0], best[position][1] - values[position]),
        default=None,
    )
    while current is not None:
        found.add(current)
        current = best[current][2]
    return found


def of_photo(snapshot: sqlite3.Connection, photo: str) -> dict[str, Any] | None:
    row = snapshot.execute(
        "SELECT kind, value, register, meter, sure, hand FROM meter_photo WHERE id = ?", (photo,)
    ).fetchone()
    return {**dict(row), "sure": bool(row["sure"]), "hand": bool(row["hand"])} if row else None


def photos(snapshot: sqlite3.Connection) -> dict[str, tuple[str, str]]:
    """Area and month of all photos whose number is known. Others may show anything."""
    rows = snapshot.execute(
        "SELECT id, area, taken_at FROM meter_photo WHERE kind IS NOT NULL AND value IS NOT NULL"
    )
    return {row["id"]: (row["area"], row["taken_at"][:7]) for row in rows}


def without(stacks: Stacks, meters: dict[str, tuple[str, str]]) -> Stacks:
    """The same stacks, for a timeline without these photos"""
    hidden = {
        photo
        for photo in meters
        if photo not in stacks.hidden
        # A stack with other photos stays.
        and all(member in meters for member in stacks.members.get(photo, ()))
    }
    months = stacks.months.copy()
    months.update(meters[photo] for photo in hidden)
    return Stacks(stacks.hidden | hidden, months, stacks.members, stacks.cover_of)


def is_hidden(snapshot: sqlite3.Connection, user: str) -> bool:
    found = snapshot.execute(
        "SELECT 1 FROM log.hidden_theme WHERE user = ? AND theme = ?", (user, HIDDEN)
    ).fetchone()
    return found is not None


def enter(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    photos: Sequence[sqlite3.Row],
    entry: Entry | None,
) -> None:
    """None says that these photos show no meter."""
    row = (1, entry.kind, entry.value, entry.register, entry.meter) if entry else _NO_METER
    _store(log, id, user, [(photo, row) for photo in photos])


def changed_by(log: sqlite3.Connection, id: str) -> list[str]:
    """The photos of an earlier change"""
    rows = log.execute("SELECT photo FROM reading_change WHERE id = ?", (id,))
    return [row["photo"] for row in rows]


def undo(
    log: sqlite3.Connection, *, id: str, user: str, photos: Sequence[sqlite3.Row], change: str
) -> None:
    """These photos get back what was entered before an earlier change, or what was read."""
    before = []
    for photo in photos:
        row = log.execute(
            """SELECT entered, kind, value, register, meter FROM reading_change
            WHERE photo = ? AND number <
                (SELECT number FROM reading_change WHERE id = ? AND photo = ?)
            ORDER BY number DESC LIMIT 1""",
            (photo["id"], change, photo["id"]),
        ).fetchone()
        before.append((photo, tuple(row) if row else _AS_READ))
    _store(log, id, user, before)


_Columns = tuple[int, str | None, str | None, str | None, str | None]
_NO_METER: _Columns = (1, None, None, None, None)
_AS_READ: _Columns = (0, None, None, None, None)


def _store(
    log: sqlite3.Connection, id: str, user: str, entries: Collection[tuple[sqlite3.Row, _Columns]]
) -> None:
    """Log a change and apply it. Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        if log.execute("SELECT 1 FROM reading_change WHERE id = ?", (id,)).fetchone():
            return
        log.executemany(
            """INSERT INTO reading_change (id, made_at, user, photo, area, path, sha256,
                entered, kind, value, register, meter)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (id, now, user, photo["id"], photo["area"], photo["path"], photo["sha256"], *entry)
                for photo, entry in entries
            ],
        )
        log.executemany(
            "DELETE FROM photo_reading WHERE photo = ?", [(photo["id"],) for photo, _ in entries]
        )
        log.executemany(
            """INSERT INTO photo_reading (photo, kind, value, register, meter)
            VALUES (?, ?, ?, ?, ?)""",
            [(photo["id"], *entry[1:]) for photo, entry in entries if entry[0]],
        )
