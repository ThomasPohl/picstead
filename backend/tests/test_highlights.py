from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead.library import open_library, publish

from .conftest import Library, sign_in

# The same photos as for trips, with everyday life and a trip
from .test_trips import travelled

__all__ = ["travelled"]


def cards(client: TestClient, today: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/highlights", params={"today": today}).json()[
        "cards"
    ]
    return found


@pytest.fixture
def rich(travelled: Library) -> Library:
    """Words for every other photo of the year"""
    connection = open_library(travelled.config.library_dir)
    connection.execute(
        """INSERT INTO content SELECT id, 'Strand' FROM photo
        WHERE id LIKE '% Köln 1' OR id LIKE '% Hallstatt %'"""
    )
    connection.execute("INSERT INTO content SELECT id, 'Dokument' FROM photo")
    connection.execute("UPDATE file SET sharpness = 0.2")
    with connection:
        publish(connection, travelled.config.library_dir, 100)
    connection.close()
    return travelled


def test_trip_in_an_earlier_year(rich: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    first, *others = cards(client, "2029-07-05")
    assert first["theme"].startswith("trip:")
    assert (first["first"], first["last"]) == ("2027-07-01", "2027-07-03")
    assert len(set(first["photos"])) == 6
    assert not any(card["theme"].startswith("trip:") for card in others)
    assert not any(card["theme"].startswith("trip:") for card in cards(client, "2029-08-05"))
    assert not any(card["theme"].startswith("trip:") for card in cards(client, "2027-07-05"))


def test_same_cards_all_day(rich: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    today = cards(client, "2029-03-01")
    assert [card["theme"] for card in today] == ["word:Strand"], "no papers"
    assert cards(client, "2029-03-01") == today
    others = {tuple(cards(client, f"2029-03-{day:02}")[0]["photos"]) for day in range(2, 12)}
    assert len(others) > 3


def test_collage_with_other_photos(rich: Library, client: TestClient) -> None:
    sign_in(client, "ben")

    def photos(theme: str, seed: str) -> list[str]:
        answer = client.get("/api/collage", params={"theme": theme, "seed": seed})
        return [photo[0] for photo in answer.json()["photos"]] if answer.is_success else []

    first = photos("word:Strand", "1")
    assert len(first) == 6
    assert first == sorted(first), "in order of time"
    assert any(photos("word:Strand", str(seed)) != first for seed in range(2, 6))
    assert photos("word:Nichts", "1") == []
    assert photos("nonsense", "1") == []


def test_private_trips_stay_private(rich: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    themes = cards(client, "2029-07-02")
    sign_in(client, "ben")
    assert cards(client, "2029-07-02")[0] == themes[0]
    for photo in themes[0]["photos"]:
        assert "privat" not in photo


def test_hidden_themes(rich: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    hide = {"id": "0" * 32, "theme": "word:Strand", "hidden": True}
    for _ in range(2):
        assert client.post("/api/highlights/hidden", json=hide).status_code == 204
    assert cards(client, "2029-03-01") == []
    assert client.get("/api/highlights/hidden").json() == ["word:Strand"]
    sign_in(client, "ben")
    assert cards(client, "2029-03-01")
    sign_in(client, "anna")
    show = {**hide, "id": "1" * 32, "hidden": False}
    assert client.post("/api/highlights/hidden", json=show).status_code == 204
    assert cards(client, "2029-03-01")


def test_period_in_the_search(rich: Library, client: TestClient) -> None:
    sign_in(client, "ben")
    period = {"first": "2027-07-01", "last": "2027-07-03"}
    answer = client.get("/api/search", params=period).json()
    assert answer["total"] == 15
    assert date(2027, 7, 3).isoformat() == answer["photos"][0][1][:10]
