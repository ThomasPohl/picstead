"""Own places also count for photos that were taken around them.

The nightly run cannot read what people enter, so the service looks for these photos itself:
once after every run and every change that matters.
"""

import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from typing import Any

from picstead.database import transaction
from picstead.service.changes import DATABASE

_METERS_PER_DEGREE = 111_195


def update(snapshot: sqlite3.Connection, folder: Path) -> None:
    """Brings the table `near_place` up to date. Nearly always there is nothing to do."""
    state = snapshot.execute(
        """SELECT (SELECT coalesce(max(id), 0) FROM main.run)
            || '-' || (SELECT coalesce(max(number), 0) FROM log.place_change)
            || '-' || (SELECT coalesce(max(number), 0) FROM log.own_place_change)
            || '-' || (SELECT coalesce(max(number), 0) FROM log.area_change)"""
    ).fetchone()[0]
    known = snapshot.execute("SELECT state FROM log.near_state").fetchone()
    if known and known[0] == state:
        return
    found = _find(snapshot)
    connection = sqlite3.connect(folder / DATABASE, timeout=10, isolation_level=None)
    with closing(connection) as log, transaction(log):
        log.execute("DELETE FROM near_place")
        log.executemany("INSERT INTO near_place (photo, area, town) VALUES (?, ?, ?)", found)
        log.execute("DELETE FROM near_state")
        log.execute("INSERT INTO near_state (state) VALUES (?)", (state,))


def _find(snapshot: sqlite3.Connection) -> list[tuple[str, str, int]]:
    """Photos with their area and the closest own place around them"""
    # A place only counts in the areas where somebody wants it to. In other areas,
    # people who do not know it would otherwise read its name.
    areas: defaultdict[int, set[str]] = defaultdict(set)
    towns: dict[int, sqlite3.Row] = {}
    for row in snapshot.execute(
        """SELECT town.id, latitude, longitude, radius, own_place.area
        FROM log.town JOIN log.own_place ON own_place.town = town.id WHERE radius IS NOT NULL"""
    ):
        towns[row["id"]] = row
        areas[row["id"]].add(row["area"])
    around: defaultdict[str, list[tuple[float, int]]] = defaultdict(list)
    for id, town in towns.items():
        reach = town["radius"] / _METERS_PER_DEGREE
        spots = snapshot.execute(
            """SELECT photo.id, latitude, longitude
            FROM main.file CROSS JOIN main.photo USING (area, path)
            WHERE latitude BETWEEN ? AND ?""",
            (town["latitude"] - reach, town["latitude"] + reach),
        )
        for photo in spots:
            distance = _meters(town, photo)
            if distance <= town["radius"]:
                around[photo["id"]].append((distance, id))
    homes: dict[str, str] = {}
    if around:
        homes = dict(snapshot.execute("SELECT id, area FROM dated").fetchall())
    found = []
    for photo, near in around.items():
        area = homes.get(photo, "")
        if fitting := [entry for entry in near if area in areas[entry[1]]]:
            found.append((photo, area, min(fitting)[1]))
    return found


def _meters(one: Any, other: Any) -> float:
    """Exact enough for short distances, also across the date line"""
    east = (one["longitude"] - other["longitude"] + 180) % 360 - 180
    east *= math.cos(math.radians(one["latitude"]))
    return math.hypot(one["latitude"] - other["latitude"], east) * _METERS_PER_DEGREE
