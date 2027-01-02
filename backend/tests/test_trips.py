from collections.abc import Iterable
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from picstead.library import open_library, publish
from picstead.nightly.run import run
from picstead.service.trips import Shot, Trip, find

from .conftest import Library, sign_in

TOWNS = {
    "Köln": (50.94, 6.96, "Deutschland"),
    "Bonn": (50.73, 7.10, "Deutschland"),
    "Kiel": (54.32, 10.14, "Deutschland"),
    "Bergen": (60.39, 5.32, "Norwegen"),
    "Geiranger": (62.10, 7.21, "Norwegen"),
    "Kopenhagen": (55.68, 12.57, "Dänemark"),
    "Hallstatt": (47.56, 13.65, "Österreich"),
    "Obertraun": (47.55, 13.69, "Österreich"),
    "München": (48.14, 11.58, "Deutschland"),
}
SEA = (58.0, 4.0)


def shots(day: date, town: str | None, count: int = 5, area: str = "a") -> list[Shot]:
    """Photos of one day, in a town, at sea, or with an unknown place"""
    found = []
    for number in range(count):
        time = f"{day}T{10 + number // 60:02}:{number % 60:02}:00"
        name = f"{area} {day} {town} {number}"
        if town == "sea":
            found.append(Shot(name, area, time, SEA, None, None, True))
        elif town is None:
            found.append(Shot(name, area, time, None, None, None, True))
        else:
            latitude, longitude, country = TOWNS[town]
            found.append(Shot(name, area, time, (latitude, longitude), town, country, True))
    return found


def everyday(year: int = 2027, town: str = "Köln") -> list[Shot]:
    return [
        shot for week in range(0, 50, 4) for shot in shots(date(year, 1, 3) + week * WEEK, town, 2)
    ]


WEEK = timedelta(weeks=1)


def trips(*parts: Iterable[Shot]) -> list[Trip]:
    return find(sorted((s for part in parts for s in part), key=lambda s: (s.taken_at, s.id)))


def journey(first: date, *days: str | None, count: int = 5) -> list[Shot]:
    """`-` is a day without a photo."""
    return [
        shot
        for number, town in enumerate(days)
        if town != "-"
        for shot in shots(first + timedelta(days=number), town, count)
    ]


def names(trip: Trip) -> list[str]:
    return [stop.name for stop in trip.stops]


def test_cruise_with_days_at_sea() -> None:
    days = ("Kiel", "sea", "Bergen", "Geiranger", "-", None, "-", "Kopenhagen", "Kiel")
    [trip] = trips(everyday(), journey(date(2027, 7, 1), *days))
    assert names(trip) == ["Kiel", "Bergen", "Geiranger", "Kopenhagen"]
    assert trip.kind == "cruise"
    assert (trip.first, trip.last) == (date(2027, 7, 1), date(2027, 7, 9))
    assert len(trip.photos) == 35


def test_stay_and_tour() -> None:
    stay = journey(date(2027, 5, 1), "Hallstatt", "Obertraun", "Hallstatt")
    tour = journey(date(2027, 9, 4), "München", "Hallstatt", "-", "München")
    first, second = trips(everyday(), stay, tour)
    assert (names(first), first.kind) == (["Hallstatt"], "stay")
    assert (names(second), second.kind) == (["München", "Hallstatt"], "tour")


@pytest.mark.parametrize(
    "days",
    [
        ("Bonn", "Bonn", "Bonn"),  # not far enough
        (None, None, None),
    ],
)
def test_no_trip(days: tuple[str | None, ...]) -> None:
    assert trips(everyday(), journey(date(2027, 7, 1), *days, count=12)) == []


def test_outings_need_more_photos() -> None:
    day = date(2027, 7, 1)
    assert trips(everyday(), journey(day, "Hallstatt", count=14)) == []
    [trip] = trips(everyday(), journey(day, "Hallstatt", count=15))
    assert trip.first == trip.last == day


def test_day_at_home_ends_a_trip() -> None:
    days = ("Hallstatt", "Hallstatt", "Köln", "München", "München")
    assert len(trips(everyday(), journey(date(2027, 7, 1), *days))) == 2


def test_long_pause_ends_a_trip() -> None:
    days = ("Hallstatt", "Hallstatt", *"------", "Hallstatt", "Hallstatt")
    assert len(trips(everyday(), journey(date(2027, 7, 1), *days))) == 2


def test_home_may_move_and_must_be_known() -> None:
    moved = everyday(2028, "München")
    visit = journey(date(2028, 7, 1), "Köln", "Köln")
    [trip] = trips(everyday(), moved, visit)
    assert names(trip) == ["Köln"]
    assert trips(journey(date(2027, 7, 1), "Hallstatt", "München")) == []


def test_places_visited_all_year_are_no_trips() -> None:
    grandparents = [
        shot
        for month in range(1, 13)
        for shot in journey(date(2027, month, 10), "München", "München")
    ]
    assert trips(everyday(), everyday(2027), grandparents) == []


def test_photos_of_others_are_left_out() -> None:
    away = journey(date(2027, 7, 1), "Hallstatt", "Hallstatt", "Hallstatt")
    sent = Shot("sent", "a", "2027-07-02T12:00:00", None, None, None, False)
    at_home = Shot(
        "home", "a", "2027-07-02T10:02:30", TOWNS["Köln"][:2], "Köln", "Deutschland", True
    )
    [trip] = trips(everyday(), away, [sent, at_home])
    assert len(trip.photos) == 15
    assert not {"sent", "home"} & set(trip.photos)


@pytest.fixture
def travelled(library: Library) -> Library:
    """Photos of the year in Cologne and a trip, put into the index without files"""
    run(library.config)
    connection = open_library(library.config.library_dir)
    sample = dict(connection.execute("SELECT * FROM file WHERE color IS NOT NULL").fetchone())
    connection.execute("DELETE FROM photo")
    connection.execute("DELETE FROM file")
    connection.executemany(
        "INSERT OR REPLACE INTO place VALUES (?, ?, ?, ?)",
        [(number, name, TOWNS[name][2], name) for number, name in enumerate(TOWNS, 1)],
    )
    every = [
        *everyday(),
        *journey(date(2027, 7, 1), "Hallstatt", "München", "Hallstatt"),
        *(s for day in (1, 2) for s in shots(date(2027, 9, day), "Bergen", area="private-anna")),
    ]
    for shot in every:
        area = "shared" if shot.area == "a" else shot.area
        assert shot.point
        row = {
            **sample,
            "area": area,
            "path": f"{shot.id}.jpg",
            "sha256": shot.id,
            "taken_at": shot.taken_at,
            "taken_source": "exif",
            "latitude": shot.point[0],
            "longitude": shot.point[1],
            "place": list(TOWNS).index(shot.town or "") + 1,
            "camera": "Apple iPhone 15",
        }
        connection.execute(
            f"INSERT INTO file ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
            list(row.values()),
        )
        connection.execute(
            "INSERT INTO photo (id, area, path, sha256, first_seen) VALUES (?, ?, ?, ?, '')",
            (shot.id, area, f"{shot.id}.jpg", shot.id),
        )
    with connection:
        publish(connection, library.config.library_dir, 99)
    connection.close()
    return library


def suggestions(client: TestClient, today: str = "2028-01-01") -> list[dict[str, object]]:
    found: list[dict[str, object]] = client.get("/api/trips", params={"today": today}).json()[
        "trips"
    ]
    return found


def test_suggestions(travelled: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    private, shared = suggestions(client)
    assert private["area"] == "private-anna"
    assert shared["stops"] == [["Hallstatt", "Österreich"], ["München", "Deutschland"]]
    assert (shared["first"], shared["last"]) == ("2027-07-01", "2027-07-03")
    assert len(suggestions(client, "2027-09-03")) == 1, "the last trip may not be complete yet"
    photos = client.get(f"/api/trips/{shared['id']}").json()
    assert len(photos) == shared["photos"] == 15

    # Ben does not learn about the private trip.
    sign_in(client, "ben")
    assert [trip["area"] for trip in suggestions(client)] == ["shared"]
    assert client.get(f"/api/trips/{private['id']}").status_code == 404

    # An album takes its place.
    create = {"id": "0" * 32, "action": "create", "name": "Berge", "photos": photos[:10]}
    assert client.post(f"/api/albums/{'1' * 32}", json=create).status_code == 204
    assert suggestions(client) == []


def test_refused_trips_stay_away(travelled: Library, client: TestClient) -> None:
    sign_in(client, "ben")
    [trip] = suggestions(client)
    address = f"/api/trips/{trip['id']}"
    assert client.post(address, json={"id": "0" * 32, "refused": True}).status_code == 204
    assert client.post(address, json={"id": "0" * 32, "refused": True}).status_code == 204
    assert suggestions(client) == []
    assert client.post(address, json={"id": "1" * 32, "refused": False}).status_code == 204
    assert suggestions(client) == [trip]
