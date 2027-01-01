import random

from fastapi.testclient import TestClient

from picstead.nightly.run import run
from picstead.service.answers import Answers

from .conftest import Library, sign_in


def test_kept_until_something_changes() -> None:
    answers = Answers()
    calls = []

    def find() -> int:
        calls.append(1)
        return len(calls)

    assert [answers.get(("a",), "1", find) for _ in range(3)] == [1, 1, 1]
    # Another area, then another state
    assert answers.get(("a", "b"), "1", find) == 2
    assert answers.get(("a",), "2", find) == 3
    for number in range(100):
        answers.get(("many", number), "1", lambda: 0)
    assert answers.get(("a",), "2", find) == 4


def test_every_account_has_its_own_answers(client: TestClient, library: Library) -> None:
    run(library.config)
    pages = ("overview", "suggestions", "albums", "cleanup", "gaps", "highlights?today=2031-08-02")

    def read() -> list[object]:
        return [client.get(f"/api/{page}").json() for page in pages]

    sign_in(client, "anna")
    first = read()
    assert read() == first
    sign_in(client, "ben")
    assert read()[0] != first[0]
    assert read()[4] != first[4]

    # What ben changes, anna sees at once.
    album = next(
        album for album in client.get("/api/albums").json()["albums"] if album["photos"] > 1
    )
    photos = client.get(f"/api/search?album={album['id']}").json()["photos"]
    other = next(photo[0] for photo in photos if photo[0] != album["cover"])
    body = {"id": random.randbytes(16).hex(), "photo": other, "field": "favorite", "value": 1}
    assert client.post("/api/changes", json=body).status_code == 204
    sign_in(client, "anna")
    covers = {one["id"]: one["cover"] for one in client.get("/api/albums").json()["albums"]}
    assert covers[album["id"]] == other
