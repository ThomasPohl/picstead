import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from picstead.library import open_library
from picstead.nightly import places
from picstead.nightly.places import Gazetteer, look_up
from picstead.service import changes, search
from picstead.text import fold, folder_text, search_text

from .conftest import connect_with_log

PHOTOS = {
    "koeln": ("2027-08-03T12:00:00", 1, "2027/2027-08/a.jpg"),
    "mainz": ("2026-12-24T18:00:00", 2, "2026/20261224_Weihnachten/a.jpg"),
    "event": ("2024-05-14", None, "2024/20240514_Sommerfest_Österreich/a.jpg"),
    "month": ("2019-03", None, "2019/2019-03/a.jpg"),
}


@pytest.fixture
def library(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_library(tmp_path)
    connection.executemany(
        "INSERT INTO place VALUES (?, ?, 'Deutschland', ?)",
        [
            (1, "Köln", search_text(["Köln", "Cologne", "Deutschland"])),
            (2, "Mainz", search_text(["Mainz", "Deutschland"])),
        ],
    )
    connection.executemany(
        """INSERT INTO timeline (area, taken_at, id, sha256, media, place, folders)
        VALUES ('a', ?, ?, 'x', 'image', ?, ?)""",
        [(time, id, place, folder_text(path)) for id, (time, place, path) in PHOTOS.items()],
    )
    log = changes.open_changes(tmp_path)
    log.execute("INSERT INTO edit VALUES ('koeln', 'favorite', 1), ('month', 'favorite', 1)")
    log.close()
    connection.close()
    connection = connect_with_log(tmp_path, tmp_path)
    yield connection
    connection.close()


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Köln", "koeln"),
        ("koln", "koeln"),
        ("KOELN", "koeln"),
        ("cologne", "koeln"),
        ("kö", "koeln"),
        ("öln", ""),
        ("deutschland", "koeln mainz"),
        ("Deutschland 2026", "mainz"),
        ("österreich", "event"),
        ("Oesterreich", "event"),
        ("2027", "koeln"),
        ("202", "koeln mainz event"),
        ("2024 bis 2026", "mainz event"),
        ("2024-2026", "mainz event"),
        ("August 2027", "koeln"),
        ("im August", "koeln"),
        ("08.2027", "koeln"),
        ("2027-08", "koeln"),
        ("2027-08-03", "koeln"),
        ("3.8.2027", "koeln"),
        ("03.08.", "koeln"),
        ("3. August 2027", "koeln"),
        ("4. August 2027", ""),
        ("24. dez", "mainz"),
        ("3 August 2027", "koeln"),
        ("3rd of August", "koeln"),
        ("August 3, 2027", "koeln"),
        ("august 3rd", "koeln"),
        ("August 4", ""),
        ("24 december", "mainz"),
        ("from 2024 to 2026", "mainz event"),
        ("March", "month"),
        ("may", "event"),
        ("oct", ""),
        ("summer", "koeln"),
        ("in the winter of 2026", "mainz"),
        ("März", "month"),
        ("maerz 2019", "month"),
        ("mai", "mainz event"),
        ("sommer", "koeln event"),
        ("winter", "mainz"),
        ("weihnachten", "mainz"),
        ("weihnachten 2027", ""),
        ("99.99.2027", ""),
        ("%", ""),
        ("' OR 1=1 --", ""),
        ("  ", ""),
    ],
)
def test_queries(library: sqlite3.Connection, query: str, expected: str) -> None:
    total, rows = search.find(library, ["a"], query)
    assert [row["id"] for row in rows] == expected.split()
    assert total == len(rows)


def test_favorites(library: sqlite3.Connection) -> None:
    def ids(query: str, area: str = "a") -> list[str]:
        return [row["id"] for row in search.find(library, [area], query)[1]]

    assert ids("Favoriten") == ["koeln", "month"]
    assert ids("favoriten 2027") == ["koeln"]
    assert ids("Favorites 2027") == ids("favourites 2027") == ["koeln"]
    assert ids("Favoriten", "b") == []


def test_search_stays_in_the_areas(library: sqlite3.Connection) -> None:
    assert search.find(library, ["b"], "köln") == (0, [])
    assert search.find(library, [], "köln") == (0, [])
    assert search.places(library, ["b"]) == []
    assert search.places(library, ["a"]) == ["Köln", "Mainz"]


def test_folder_names_without_dates() -> None:
    assert folder_text("2027/20270802_Urlaub_Hallstatt/a.jpg") == " urlaub hallstatt"
    assert folder_text("2027/2027-08/a.jpg") == ""
    assert folder_text("a.jpg") == ""
    assert fold("  São-Paulo_1 ") == "sao paulo 1"


@pytest.fixture(scope="module")
def gazetteer() -> Gazetteer:
    return Gazetteer()


@pytest.mark.parametrize(
    ("latitude", "longitude", "name", "country"),
    [
        (47.5622, 13.6493, "Hallstatt", "Österreich"),
        (50.9413, 6.9583, "Köln", "Deutschland"),
        (50.9517, 6.9163, "Köln", "Deutschland"),  # Ehrenfeld, a district
        (48.2085, 16.3721, "Wien", "Österreich"),
        (41.8902, 12.4922, "Rom", "Italien"),
        (-22.9519, -43.2105, "Rio de Janeiro", "Brasilien"),
        (48.8584, 2.2945, "Paris", "Frankreich"),
    ],
)
def test_towns(
    gazetteer: Gazetteer, latitude: float, longitude: float, name: str, country: str
) -> None:
    place = gazetteer.find(latitude, longitude)
    assert place is not None
    assert (place.name, place.country) == (name, country)


def test_no_town_at_sea(gazetteer: Gazetteer) -> None:
    assert gazetteer.find(45.0, -35.0) is None
    assert gazetteer.find(89.9, 10.0) is None


def test_date_line() -> None:
    assert places._distance_km(0, 179.9, 0, -179.9) == pytest.approx(22.24)
    assert places._cell(0, 179.9) in places._cells_around(0, -179.9)


def test_only_new_positions_are_looked_up(
    library: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    library.executemany(
        """INSERT INTO file (area, path, size, mtime_ns, sha256, analyzer, media, latitude,
            longitude) VALUES ('a', ?, 1, 1, 'x', 1, 'image', ?, ?)""",
        [("a.jpg", 47.5622, 13.6493), ("b.jpg", 45.0, -35.0), ("c.jpg", None, None)],
    )
    library.commit()
    library.isolation_level = None
    look_up(library)
    rows = library.execute("SELECT place FROM file ORDER BY path").fetchall()
    assert [row["place"] for row in rows] == [2776943, 0, None]

    def refuse() -> None:
        raise AssertionError("loaded again")

    monkeypatch.setattr("picstead.nightly.places.Gazetteer", refuse)
    look_up(library)
