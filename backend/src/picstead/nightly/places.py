"""Finds the town for a position, without asking any service on the internet.

Town data: GeoNames (https://www.geonames.org), CC BY 4.0, from the package geonamescache.
"""

import json
import logging
import math
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from picstead import towns
from picstead.database import transaction
from picstead.text import fold, search_text

log = logging.getLogger(__name__)

_MAX_DISTANCE_KM = 40
# Assumed density of large towns. It turns a population into the size of the town.
_PEOPLE_PER_KM2 = 2500
_KM_PER_DEGREE = 111.2
# People in a town that helps to tell others with the same name apart, and its distance
_LARGE = 100_000
_MAX_NEAR_KM = 150
_CELLS_PER_DEGREE = 2


@dataclass(frozen=True)
class Place:
    id: int
    name: str
    country: str
    search: str


class Gazetteer:
    """All towns with at least 500 people. Needs several hundred MB, so keep it short."""

    def __init__(self) -> None:
        import geonamescache

        source = geonamescache.GeonamesCache(min_city_population=500)
        german = json.loads(
            resources.files("picstead").joinpath("data/names_de.json").read_text("utf-8")
        )
        self._city_names: dict[str, str] = german["cities"]
        self._country_names: dict[str, str] = german["countries"]
        self._countries: dict[str, Any] = source.get_countries()
        self._cells: defaultdict[tuple[int, int], list[Any]] = defaultdict(list)
        for city in source.get_cities().values():
            self._cells[_cell(city["latitude"], city["longitude"])].append(city)

    def find(self, latitude: float, longitude: float) -> Place | None:
        """The largest town the position lies in, otherwise the closest one."""
        nearby = [
            (_distance_km(latitude, longitude, city["latitude"], city["longitude"]), city)
            for cell in _cells_around(latitude, longitude)
            for city in self._cells.get(cell, ())
        ]
        nearby = [(distance, city) for distance, city in nearby if distance <= _MAX_DISTANCE_KM]
        if not nearby:
            return None
        # Districts are towns of their own in the data, but people look for the city.
        inside = [city for distance, city in nearby if distance <= _radius_km(city["population"])]
        if inside:
            return self._place(max(inside, key=lambda city: int(city["population"])))
        return self._place(min(nearby, key=lambda item: item[0])[1])

    def write(self, folder: Path) -> None:
        """All towns for the service, see towns.py"""
        cities = [city for cell in self._cells.values() for city in cell]
        same = Counter((city["name"], city["countrycode"]) for city in cities)
        large: defaultdict[tuple[int, int], list[Any]] = defaultdict(list)
        for city in cities:
            if city["population"] >= _LARGE:
                large[_cell(city["latitude"], city["longitude"])].append(city)

        def near(city: Any) -> str | None:
            if same[city["name"], city["countrycode"]] == 1:
                return None
            spot = city["latitude"], city["longitude"]
            others = [
                (_distance_km(*spot, other["latitude"], other["longitude"]), other)
                for cell in _cells_around(*spot, _MAX_NEAR_KM)
                for other in large.get(cell, ())
                if other is not city
            ]
            if not others:
                return None
            return self._name(min(others, key=lambda item: item[0])[1])

        towns.write(
            folder,
            (
                (
                    city["geonameid"],
                    self._name(city),
                    self._country(city)[0],
                    near(city),
                    city["name"],
                    city["population"],
                    city["latitude"],
                    city["longitude"],
                )
                for city in cities
            ),
            (
                (name, city["geonameid"])
                for city in cities
                for name in {city["name"], self._name(city)}
            ),
        )

    def _name(self, city: Any) -> str:
        return self._city_names.get(str(city["geonameid"]), city["name"])

    def _country(self, city: Any) -> tuple[str, str]:
        """In German and in English"""
        english = self._countries.get(city["countrycode"], {}).get("name", city["countrycode"])
        return self._country_names.get(city["countrycode"], english), english

    def _place(self, city: Any) -> Place:
        name = self._name(city)
        country, english = self._country(city)
        # Short codes and other scripts would only cause surprising results.
        others = [other for other in city["alternatenames"] if len(other) > 3 and _is_latin(other)]
        return Place(
            id=city["geonameid"],
            name=name,
            country=country,
            search=search_text([name, city["name"], country, english, *others]),
        )


def write_towns(folder: Path) -> None:
    """Once, so that people can choose a town by hand"""
    if towns.is_current(folder):
        return
    try:
        Gazetteer().write(folder)
        log.info("Wrote the list of towns")
    except (OSError, sqlite3.Error) as error:
        # Photos matter more. On Windows, the service may also be reading the old one.
        log.warning("Cannot write the list of towns: %s", error)


def look_up(connection: sqlite3.Connection) -> None:
    """Add the town to all files that have a position but no town yet."""
    rows = connection.execute(
        "SELECT area, path, latitude, longitude FROM file "
        "WHERE latitude IS NOT NULL AND place IS NULL"
    ).fetchall()
    if not rows:
        return
    gazetteer = Gazetteer()
    # About 100 meters are precise enough, and many photos are taken at the same spot.
    found: dict[tuple[float, float], Place | None] = {}
    with transaction(connection):
        for row in rows:
            spot = round(row["latitude"], 3), round(row["longitude"], 3)
            if spot not in found:
                found[spot] = gazetteer.find(*spot)
            place = found[spot]
            connection.execute(
                "UPDATE file SET place = ? WHERE area = ? AND path = ?",
                (place.id if place else 0, row["area"], row["path"]),
            )
        connection.executemany(
            "INSERT OR REPLACE INTO place (id, name, country, search) VALUES (?, ?, ?, ?)",
            [
                (place.id, place.name, place.country, place.search)
                for place in {place for place in found.values() if place}
            ],
        )
    log.info("Looked up the towns of %s photos", len(rows))


def _cell(latitude: float, longitude: float) -> tuple[int, int]:
    column = math.floor((longitude + 180) * _CELLS_PER_DEGREE) % (360 * _CELLS_PER_DEGREE)
    return math.floor(latitude * _CELLS_PER_DEGREE), column


def _cells_around(
    latitude: float, longitude: float, distance: float = _MAX_DISTANCE_KM
) -> Iterator[tuple[int, int]]:
    row, column = _cell(latitude, longitude)
    # Degrees of longitude get shorter towards the poles.
    width = max(0.05, math.cos(math.radians(latitude)))
    reach = math.ceil(distance / _KM_PER_DEGREE / width * _CELLS_PER_DEGREE)
    rows = math.ceil(distance / _KM_PER_DEGREE * _CELLS_PER_DEGREE)
    for other_row in range(row - rows, row + rows + 1):
        for offset in range(-reach, reach + 1):
            yield other_row, (column + offset) % (360 * _CELLS_PER_DEGREE)


def _distance_km(latitude: float, longitude: float, other: float, other_longitude: float) -> float:
    """Exact enough for short distances, also across the date line."""
    east = (longitude - other_longitude + 180) % 360 - 180
    east *= math.cos(math.radians((latitude + other) / 2))
    return math.hypot(latitude - other, east) * _KM_PER_DEGREE


def _radius_km(population: int) -> float:
    return math.sqrt(population / _PEOPLE_PER_KM2 / math.pi)


def _is_latin(text: str) -> bool:
    return all(char < "\u0250" or not char.isalpha() for char in fold(text))
