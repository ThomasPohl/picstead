import random

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.albums import album_of
from picstead.nightly.run import run

from .conftest import Library, sign_in


@pytest.mark.parametrize(
    ("folder", "expected"),
    [
        ("2027/20270802_Urlaub_Hallstatt", ("Urlaub Hallstatt", "2027-08-02")),
        ("2027/20270802_Urlaub_Hallstatt/Handy", ("Urlaub Hallstatt", "2027-08-02")),
        ("2027/20270802_20270809_Urlaub", ("Urlaub", "2027-08-02")),
        ("2027/20270800_Urlaub", ("Urlaub", "2027-08")),
        ("2027/20271399_Fest", ("Fest", "2027")),
        ("2027-08-02 Zoo", ("Zoo", "2027-08-02")),
        ("2027-08 Zoo", ("Zoo", "2027-08")),
        ("2027 Sommer", ("Sommer", "2027")),
        ("Alte Bilder/Hochzeit", ("Hochzeit", None)),
        ("Alte Bilder/DCIM/100APPLE", ("Alte Bilder", None)),
        ("Hochzeit/2027/08 August", ("Hochzeit", None)),
        ("1000 Seen", ("1000 Seen", None)),
        ("", None),
        ("2027/2027-08", None),
        ("2027/20270802", None),
        ("2027/08", None),
        ("DCIM/101_PANA", None),
        ("März", None),
    ],
)
def test_names(folder: str, expected: tuple[str, str | None] | None) -> None:
    album = album_of("gemeinsam", f"{folder}/a.jpg".lstrip("/"))
    assert (album and (album.name, album.date)) == expected


def test_same_folder_in_two_areas() -> None:
    first, second = (album_of(area, "Zoo/a.jpg") for area in ("a", "b"))
    assert first and second and first.id != second.id


def test_albums(client: TestClient, library: Library) -> None:
    for number, path in enumerate(
        ("gemeinsam/Zoo/2001/a.png", "gemeinsam/Zoo/b.png", "privat-anna/20010203_Geheim/c.png")
    ):
        file = library.photos / path
        file.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (40, 30), (number, 80, 90)).save(file)
    run(library.config)

    def albums() -> dict[str, dict[str, object]]:
        return {album["name"]: album for album in client.get("/api/albums").json()["albums"]}

    sign_in(client, "anna")
    secret = albums()["Geheim"]
    assert (secret["date"], secret["photos"], secret["area"]) == ("2001-02-03", 1, "privat-anna")
    dates = [album["date"] for album in client.get("/api/albums").json()["albums"]]
    assert dates[-1] is None  # "Zoo"
    known = [str(day) for day in dates if day]
    assert known == sorted(known, reverse=True)

    sign_in(client, "ben")
    assert "Geheim" not in albums()
    other = client.get(f"/api/search?album={secret['id']}").json()
    assert (other["total"], other["album"]) == (0, None)

    zoo = albums()["Zoo"]
    assert (zoo["photos"], zoo["folder"]) == (2, "Zoo")
    found = client.get(f"/api/search?album={zoo['id']}").json()
    assert found["album"] == zoo
    ids = {photo[0] for photo in found["photos"]}
    info = client.get(f"/api/photos/{zoo['cover']}/info").json()
    assert info["album"] == {"id": zoo["id"], "name": "Zoo"}
    assert len(ids) == 2

    # A favorite becomes the cover, and the trash does not count.
    def change(photo: object, field: str) -> None:
        body = {"id": random.randbytes(16).hex(), "photo": photo, "field": field, "value": 1}
        assert client.post("/api/changes", json={**body, "last_copy": True}).status_code == 204

    [favorite] = ids - {zoo["cover"]}
    change(favorite, "favorite")
    assert albums()["Zoo"]["cover"] == favorite
    change(favorite, "trash")
    assert (albums()["Zoo"]["cover"], albums()["Zoo"]["photos"]) == (zoo["cover"], 1)
    change(zoo["cover"], "trash")
    assert "Zoo" not in albums()
