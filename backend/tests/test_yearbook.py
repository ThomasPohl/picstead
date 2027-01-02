import random
from typing import Any

from fastapi.testclient import TestClient

from .conftest import Library, sign_in

# The same photos as for trips, with everyday life and a trip
from .test_trips import travelled

__all__ = ["travelled"]


def chapters(client: TestClient, photos: int = 40, **how: str) -> list[dict[str, Any]]:
    answer = client.get("/api/yearbook/2027", params={"photos": str(photos), **how})
    found: list[dict[str, Any]] = answer.json()["chapters"]
    return found


def chosen(found: list[dict[str, Any]]) -> list[str]:
    return [photo for chapter in found for photo in chapter["chosen"]]


def test_chapters_follow_the_year(travelled: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    found = chapters(client)
    trips = [chapter for chapter in found if "stops" in chapter]
    assert [(trip["first"], trip["last"]) for trip in trips] == [
        ("2027-07-01", "2027-07-03"),
        ("2027-09-01", "2027-09-02"),
    ]
    months = [chapter["month"] for chapter in found if "month" in chapter]
    assert months == sorted(months)
    for chapter in found:
        ids = [photo[0] for photo in chapter["photos"]]
        assert set(chapter["chosen"]) <= set(ids)
        assert chapter["chosen"]
        assert [photo[1] for photo in chapter["photos"]] == sorted(
            photo[1] for photo in chapter["photos"]
        )
    assert len(chosen(chapters(client, 10))) < len(chosen(chapters(client, 100)))


def test_favorites_come_first(travelled: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    found = chapters(client, 10)
    chapter = max(found, key=lambda chapter: len(chapter["photos"]))
    other = next(photo[0] for photo in chapter["photos"] if photo[0] not in chapter["chosen"])
    change = {"id": random.randbytes(16).hex(), "photo": other, "field": "favorite", "value": 1}
    assert client.post("/api/changes", json=change).status_code == 204
    assert other in chosen(chapters(client, 10))


def test_only_own_photos(travelled: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    private = {photo[0] for c in chapters(client, area="private-anna") for photo in c["photos"]}
    assert private
    sign_in(client, "ben")
    found = chapters(client, 200)
    assert found
    assert not private & {photo[0] for chapter in found for photo in chapter["photos"]}
    assert chapters(client, area="private-anna") == []
    assert client.get("/api/yearbook/2027?photos=9999").status_code == 422
