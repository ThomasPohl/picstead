import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead import towns
from picstead.nightly.places import Gazetteer
from picstead.nightly.run import run

from .conftest import Library, sign_in


def change(client: TestClient, status: int = 204, **body: Any) -> str:
    id = random.randbytes(16).hex()
    answer = client.post("/api/places", json={"id": id, **body})
    assert answer.status_code == status, answer.text
    return id


@pytest.fixture
def photo(library: Library, client: TestClient) -> str:
    """Without a place"""
    run(library.config)
    sign_in(client, "ben")
    found = client.get("/api/search?unknown=place").json()["photos"]
    return str(found[0][0])


def test_towns_by_name(photo: str, client: TestClient) -> None:
    def names(query: str) -> list[tuple[str, str | None]]:
        found = client.get("/api/towns", params={"q": query}).json()
        return [(town["name"], town["near"]) for town in found]

    assert names("koel") == names("KÖLN") == names("cologne") == [("Köln", None)]
    assert names("neu") == [("Neustadt", "Hamburg"), ("Neustadt", "Köln")]
    assert names("") == names("%") == names("x") == []


def test_a_town_by_hand(photo: str, client: TestClient) -> None:
    def info() -> tuple[str | None, bool]:
        found = client.get(f"/api/photos/{photo}/info").json()
        return found["place"], found["placeByHand"]

    def spots() -> list[Any]:
        found = client.get("/api/positions").json()["positions"]
        return [spot[:3] for spot in found if spot[3] == photo]

    def total(query: str) -> int:
        return int(client.get("/api/search", params={"q": query}).json()["total"])

    assert info() == (None, False)
    first = change(client, photos=[photo], town=1)
    assert info() == ("Köln", True)
    assert total("köln") == total("cologne") == 1
    assert "Köln" in client.get("/api/suggestions").json()["places"]
    [found] = client.get("/api/search?box=6.9,50.9,7,51").json()["photos"]
    assert (found[0], found[6], found[10]) == (photo, "Köln", 0)

    assert spots() == [[6.96, 50.94, 1]]

    change(client, photos=[photo], town=3)
    assert info() == ("Neustadt", True)
    change(client, photos=[photo])
    assert info() == (None, False)
    second = change(client, photos=[photo], town=3)
    change(client, undo=second)
    assert info() == (None, False)
    change(client, undo=first)
    assert total("köln") == 0


def test_changes_are_checked(photo: str, client: TestClient) -> None:
    change(client, 404, photos=[photo], town=99)
    change(client, 404, photos=["unknown"], town=1)
    change(client, 422, town=1)
    change(client, 422, photos=[photo], town=-1)
    change(client, 422, photos=[photo], undo="a" * 32)
    sign_in(client, "anna")
    [private, *_] = client.get("/api/search?area=private-anna&media=image").json()["photos"]
    sign_in(client, "ben")
    change(client, 404, photos=[private[0]], town=1)


def test_all_towns_are_written(tmp_path: Path) -> None:
    assert not towns.is_current(tmp_path)
    assert towns.find(tmp_path, "Wien") == []
    (tmp_path / towns.DATABASE).write_text("damaged, so the next run has to write it again")
    assert not towns.is_current(tmp_path)
    Gazetteer().write(tmp_path)
    assert towns.is_current(tmp_path)
    assert towns.find(tmp_path, "vienna")[0]["name"] == "Wien"
    found = towns.find(tmp_path, "Neustadt")
    assert found[0] == {**found[0], "country": "Deutschland", "near": "Hamburg"}
    row = towns.get(tmp_path, found[0]["id"])
    assert row is not None and 53 < row["latitude"] < 54


def test_a_place_that_is_not_in_the_list(photo: str, client: TestClient) -> None:
    def names(query: str) -> list[str]:
        found = client.get("/api/towns", params={"q": query}).json()
        return [town["name"] for town in found]

    def spot() -> list[Any]:
        found = client.get("/api/positions").json()["positions"]
        return [value for entry in found if entry[3] == photo for value in entry[:2]]

    first = change(client, photos=[photo], new={"name": " Neudorf (Köln) ", "near": 1})
    assert client.get(f"/api/photos/{photo}/info").json()["place"] == "Neudorf (Köln)"
    assert spot() == [6.96, 50.94]
    for query in ("neudorf", "deutschland neudorf"):
        assert client.get("/api/search", params={"q": query}).json()["total"] == 1
    # It can be chosen for other photos.
    assert names("neud") == ["Neudorf (Köln)"]
    assert names("neu") == ["Neudorf (Köln)", "Neustadt", "Neustadt"]
    [town] = client.get("/api/towns?q=neudorf").json()
    change(client, undo=first)
    # Nobody uses it any more, so it is not offered either.
    assert names("neudorf") == []
    change(client, status=404, photos=[photo], town=town["id"])

    change(client, photos=[photo], new={"name": "Hof", "latitude": 50.9, "longitude": 7.0})
    assert spot() == [7.0, 50.9]
    assert client.get("/api/search?q=hof+deutschland").json()["total"] == 1
    change(client, photos=[photo], new={"name": "Boje", "latitude": 0.0, "longitude": -30.0})
    assert client.get("/api/search?q=boje").json()["total"] == 1

    for wrong in (
        {"name": "", "near": 1},
        {"name": "Hof"},
        {"name": "Hof", "latitude": 50.9},
        {"name": "Hof", "near": 1, "latitude": 50.9, "longitude": 7.0},
        {"name": "Hof", "latitude": 99, "longitude": 7.0},
    ):
        change(client, status=422, photos=[photo], new=wrong)
    change(client, status=404, photos=[photo], new={"name": "Hof", "near": 99})


def test_private_places_stay_private(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "anna")
    found = client.get("/api/search?area=private-anna").json()["photos"]
    change(client, photos=[found[0][0]], new={"name": "Geheimort", "near": 1})
    [town] = client.get("/api/towns?q=geheim").json()
    sign_in(client, "ben")
    assert client.get("/api/towns?q=geheim").json() == []
    photo = client.get("/api/search?unknown=place").json()["photos"][0][0]
    change(client, status=404, photos=[photo], town=town["id"])
