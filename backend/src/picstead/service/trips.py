"""Suggests albums for trips, also for those with several places like a cruise, and outings.

A trip is a time away from the places where somebody takes photos all year round. These
everyday places are found anew for each year, so moving house does no harm. Days at sea
without a town or without any photo do not end a trip, but a day back home does.

Nothing is changed by a suggestion. Who accepts it gets an ordinary album made by hand.
"""

import hashlib
import itertools
import math
import sqlite3
import threading
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import fmean, median
from typing import Any, Literal

from picstead.database import transaction
from picstead.service.search import SPOTS

Point = tuple[float, float]
Kind = Literal["cruise", "tour", "stay"]

_AWAY_KM = 60
# Towns this close are one stop.
_STOP_KM = 15
_FAR_KM = 300
# Days without a photo that do not end a trip
_PAUSE, _FAR_PAUSE = 2, 4
_LEAST_PHOTOS = 10
# A single day needs more, because a few photos from elsewhere are no outing yet.
_LEAST_FOR_A_DAY = 15
# A place is part of everyday life if there are photos from this many weeks of a year ...
_HOME_WEEKS = 4
# ... and further places with more weeks, such as that of the grandparents
_MORE_WEEKS = 8
_CELLS_PER_DEGREE = 4
# A folder or album that is nearly the same as the trip
_SAME = 0.6
_COVERS = 4


@dataclass(frozen=True)
class Shot:
    id: str
    area: str
    taken_at: str
    # Where it was taken, if known
    point: Point | None
    town: str | None
    country: str | None
    # Photos that somebody sent have no camera.
    own: bool

    @property
    def day(self) -> date:
        return date.fromisoformat(self.taken_at[:10])


@dataclass(frozen=True)
class Stop:
    name: str
    country: str
    point: Point
    photos: tuple[str, ...]


@dataclass(frozen=True)
class Trip:
    id: str
    area: str
    first: date
    last: date
    kind: Kind
    stops: tuple[Stop, ...]
    photos: tuple[str, ...]


class Cache:
    """Looking through all photos takes a moment, so trips are kept until something changes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._known: dict[tuple[str, ...], tuple[str, list[Trip]]] = {}

    def get(self, snapshot: sqlite3.Connection, state: str, areas: Sequence[str]) -> list[Trip]:
        numbers = snapshot.execute(
            """SELECT (SELECT max(number) FROM log.place_change),
                (SELECT max(number) FROM log.own_place_change)"""
        ).fetchone()
        state = f"{state}/{numbers[0]}/{numbers[1]}"
        key = tuple(areas)
        with self._lock:
            known = self._known.get(key)
            if known is None or known[0] != state:
                known = (state, find(_load(snapshot, areas)))
                self._known[key] = known
            return known[1]


def suggested(
    snapshot: sqlite3.Connection, trips: Sequence[Trip], today: date
) -> list[dict[str, Any]]:
    """Trips that are over and neither an album yet nor refused, the latest first"""
    members = defaultdict(set)
    sizes: Counter[str] = Counter()
    for row in snapshot.execute(
        """SELECT album, id FROM main.timeline WHERE album IS NOT NULL
        UNION ALL
        SELECT album, photo FROM log.own_album_photo JOIN log.own_album ON own_album.id = album
        WHERE deleted = 0"""
    ):
        members[row["id"]].add(row["album"])
        sizes[row["album"]] += 1
    refused = [
        (row["area"], date.fromisoformat(row["first"]), date.fromisoformat(row["last"]))
        for row in snapshot.execute("SELECT area, first, last FROM log.refused_trip")
    ]
    found = []
    for trip in sorted(trips, key=lambda trip: trip.first, reverse=True):
        # The rest may still be on a phone.
        if (today - trip.last).days < 2:
            continue
        albums = Counter(album for photo in trip.photos for album in members.get(photo, ()))
        if any(
            count >= _SAME * len(trip.photos) and count >= _SAME * sizes[album]
            for album, count in albums.items()
        ):
            continue
        # More photos may have changed the first or last day since then.
        if any(
            area == trip.area and first <= trip.last and last >= trip.first
            for area, first, last in refused
        ):
            continue
        found.append(
            {
                "id": trip.id,
                "area": trip.area,
                "first": trip.first.isoformat(),
                "last": trip.last.isoformat(),
                "kind": trip.kind,
                "stops": [[stop.name, stop.country] for stop in trip.stops],
                "photos": len(trip.photos),
                "covers": _covers(trip),
            }
        )
    return found


def _covers(trip: Trip) -> list[str]:
    """One photo from each stop, or several if there are only few stops"""
    if len(trip.stops) >= _COVERS:
        step = math.ceil(len(trip.stops) / _COVERS)
        return [stop.photos[len(stop.photos) // 2] for stop in trip.stops[::step]]
    return [trip.photos[(2 * n + 1) * len(trip.photos) // (2 * _COVERS)] for n in range(_COVERS)]


def refuse(log: sqlite3.Connection, *, id: str, user: str, trip: Trip, value: bool) -> None:
    """Do not suggest a trip anymore, for everybody in the area, or do so again"""
    dates = (trip.area, trip.first.isoformat(), trip.last.isoformat())
    with transaction(log):
        if log.execute("SELECT 1 FROM trip_change WHERE id = ?", (id,)).fetchone():
            return
        log.execute(
            """INSERT INTO trip_change (id, made_at, user, area, first, last, refused)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (id, datetime.now(UTC).isoformat(timespec="seconds"), user, *dates, value),
        )
        log.execute("DELETE FROM refused_trip WHERE area = ? AND first = ? AND last = ?", dates)
        if value:
            log.execute("INSERT INTO refused_trip (area, first, last) VALUES (?, ?, ?)", dates)


def _load(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[Shot]:
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT visible.id, area, taken_at, visible.place, place.name, place.country,
            spot.latitude, spot.longitude, camera IS NOT NULL AS own
        FROM visible LEFT JOIN place ON place.id = visible.place
        LEFT JOIN ({SPOTS}) AS spot ON spot.id = visible.id
        WHERE area IN ({marks}) AND length(taken_at) >= 10 AND color IS NOT NULL
        ORDER BY taken_at, visible.id""",  # noqa: S608
        areas,
    ).fetchall()
    # Towns that were guessed have no position of their own.
    spots: defaultdict[int, list[Point]] = defaultdict(list)
    for row in rows:
        if row["place"] and row["latitude"] is not None:
            spots[row["place"]].append((row["latitude"], row["longitude"]))
    towns = {town: _middle(points) for town, points in spots.items()}
    shots = []
    for row in rows:
        try:
            date.fromisoformat(row["taken_at"][:10])
        except ValueError:
            continue
        point = (
            towns.get(row["place"])
            if row["latitude"] is None
            else (row["latitude"], row["longitude"])
        )
        shots.append(
            Shot(
                row["id"],
                row["area"],
                row["taken_at"],
                point,
                row["name"],
                row["country"],
                bool(row["own"]),
            )
        )
    return shots


def find(shots: Sequence[Shot]) -> list[Trip]:
    """All trips in photos that are sorted by time. Home counts for all areas together."""
    homes = _homes(shots)
    areas: defaultdict[str, list[Shot]] = defaultdict(list)
    for shot in shots:
        areas[shot.area].append(shot)
    trips = []
    for own in areas.values():
        for start, end in _periods(own, homes):
            if trip := _trip(own[start:end], homes):
                trips.append(trip)
    return trips


Homes = dict[int, list[Point]]


def _homes(shots: Iterable[Shot]) -> Homes:
    """Everyday places by year"""
    weeks: defaultdict[int, defaultdict[tuple[int, int], set[int]]] = defaultdict(
        lambda: defaultdict(set)
    )
    points: defaultdict[tuple[int, int], list[Point]] = defaultdict(list)
    for shot in shots:
        if shot.point is None:
            continue
        cell = (
            round(shot.point[0] * _CELLS_PER_DEGREE),
            round(shot.point[1] * _CELLS_PER_DEGREE),
        )
        weeks[shot.day.year][cell].add(shot.day.isocalendar().week)
        points[cell].append(shot.point)
    homes: Homes = {}
    for year, cells in weeks.items():
        most = max(cells, key=lambda cell: (len(cells[cell]), len(points[cell])))
        if len(cells[most]) >= _HOME_WEEKS:
            others = [cell for cell in cells if len(cells[cell]) >= _MORE_WEEKS]
            homes[year] = [_middle(points[cell]) for cell in {most, *others}]
    return homes


def _home(homes: Homes, year: int) -> list[Point]:
    """A year with few photos says little, so the closest other one counts."""
    return homes[min(homes, key=lambda other: abs(other - year))]


def _distance_home(shot: Shot, homes: Homes) -> float | None:
    if shot.point is None:
        return None
    return min(_km(shot.point, home) for home in _home(homes, shot.day.year))


def _periods(shots: Sequence[Shot], homes: Homes) -> Iterable[tuple[int, int]]:
    """Positions of the first photo away and after the last one, for each time away"""
    if not homes:
        return
    start: int | None = None
    last, pause = 0, _PAUSE
    for index, shot in enumerate(shots):
        distance = _distance_home(shot, homes)
        if distance is None:
            continue
        away = distance > _AWAY_KM
        if start is not None and (not away or (shot.day - shots[last].day).days > pause + 1):
            # A single photo from home may have been sent by somebody, or its clock was wrong.
            if not away and shot.day == shots[last].day and _goes_on(shots, index, homes):
                continue
            yield start, last + 1
            start = None
        if away:
            if start is None:
                start, pause = index, _PAUSE
            last = index
            if distance > _FAR_KM:
                pause = _FAR_PAUSE
    if start is not None:
        yield start, last + 1


def _goes_on(shots: Sequence[Shot], index: int, homes: Homes) -> bool:
    """Whether the next day with known places is away again"""
    day = shots[index].day
    for shot in shots[index + 1 :]:
        distance = _distance_home(shot, homes)
        if shot.day > day + timedelta(days=_FAR_PAUSE):
            return False
        if shot.day > day and distance is not None:
            return distance > _AWAY_KM
    return False


def _trip(shots: Sequence[Shot], homes: Homes) -> Trip | None:
    shots = [
        shot
        for shot in shots
        if (shot.own if shot.point is None else (_distance_home(shot, homes) or 0) > _AWAY_KM)
    ]
    first, last = shots[0].day, shots[-1].day
    if len(shots) < (_LEAST_FOR_A_DAY if first == last else _LEAST_PHOTOS):
        return None
    stops = _stops(shots)
    if not stops:
        return None
    area = shots[0].area
    number = hashlib.sha256(f"{area}\0{first}\0{last}".encode()).hexdigest()[:16]
    photos = tuple(shot.id for shot in shots)
    return Trip(number, area, first, last, _kind(shots, stops), stops, photos)


def _stops(shots: Sequence[Shot]) -> tuple[Stop, ...]:
    """In the order of the first visit, each one named after the town with most photos"""
    groups: list[tuple[Point, list[Shot]]] = []
    for shot in shots:
        if shot.point is None or shot.town is None:
            continue
        near = next((group for group in groups if _km(group[0], shot.point) <= _STOP_KM), None)
        if near:
            near[1].append(shot)
        else:
            groups.append((shot.point, [shot]))
    # Not every stop at a motorway is a stop of the trip.
    least = min(3, max((len(members) for _, members in groups), default=0))
    stops = []
    for point, members in groups:
        if len(members) >= least:
            [((name, country), _)] = Counter(
                (shot.town or "", shot.country or "") for shot in members
            ).most_common(1)
            stops.append(Stop(name, country, point, tuple(shot.id for shot in members)))
    return tuple(stops)


def _kind(shots: Sequence[Shot], stops: Sequence[Stop]) -> Kind:
    ways = [_km(one.point, other.point) for one, other in itertools.pairwise(stops)]
    if not ways or max(ways) < 2 * _STOP_KM:
        return "stay"
    at_sea = sum(shot.point is not None and shot.town is None for shot in shots)
    # Between ports there is nothing but water. A guess, so the app only proposes a name.
    if len(stops) >= 3 and at_sea and median(ways) >= 2 * _AWAY_KM:
        return "cruise"
    return "tour"


def _middle(points: Sequence[Point]) -> Point:
    # Wrong at the date line, where nobody has to be found exactly.
    return fmean(point[0] for point in points), fmean(point[1] for point in points)


def _km(first: Point, second: Point) -> float:
    """Distance on the globe"""
    one, other = math.radians(first[0]), math.radians(second[0])
    east = math.radians(second[1] - first[1])
    half = (
        math.sin((other - one) / 2) ** 2 + math.cos(one) * math.cos(other) * math.sin(east / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(min(1, half)))
