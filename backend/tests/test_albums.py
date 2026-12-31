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
    assert info["albums"] == [{"id": zoo["id"], "name": "Zoo"}]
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


def test_albums_made_by_hand(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "ben")
    ids = [photo[0] for photo in client.get("/api/search?media=image").json()["photos"][:4]]
    album = random.randbytes(16).hex()

    def change(action: str, album: str = album, **more: object) -> int:
        body = {"id": random.randbytes(16).hex(), "action": action, **more}
        return client.post(f"/api/albums/{album}", json=body).status_code

    def shown() -> dict[str, object] | None:
        own = [entry for entry in client.get("/api/albums").json()["albums"] if entry["own"]]
        return own[0] if own else None

    def photos() -> set[str]:
        return {photo[0] for photo in client.get(f"/api/search?album={album}").json()["photos"]}

    assert change("create", name="Beste", photos=[]) == 422
    assert change("create", name=" \n ", photos=ids[:2]) == 422
    assert change("add", photos=ids[:1]) == 404
    assert change("create", name="  Beste\n Bilder ", photos=ids[:2]) == 204
    assert change("create", name="Noch einmal", photos=ids[:2]) == 409
    entry = shown()
    assert entry and (entry["name"], entry["photos"]) == ("Beste Bilder", 2)
    assert photos() == set(ids[:2])
    info = client.get(f"/api/photos/{ids[0]}/info").json()
    assert {"id": album, "name": "Beste Bilder"} in info["albums"]

    assert change("add", photos=ids[1:]) == 204
    assert change("remove", photos=ids[:1]) == 204
    assert photos() == set(ids[1:])
    assert change("rename", name="Neu") == 204
    assert change("add", photos=["unknown"]) == 404

    # The next run does not touch them.
    run(library.config)
    assert photos() == set(ids[1:])

    assert change("delete") == 204
    assert (shown(), photos()) == (None, set())
    assert change("restore") == 204
    assert photos() == set(ids[1:])
    assert change("remove", photos=ids[1:]) == 204
    entry = shown()
    assert entry and (entry["name"], entry["photos"], entry["cover"]) == ("Neu", 0, None)


def test_albums_stay_in_their_area(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    [private, *_] = client.get("/api/search?area=privat-anna&media=image").json()["photos"]
    [shared, *_] = client.get("/api/search?area=gemeinsam&media=image").json()["photos"]
    album = random.randbytes(16).hex()

    def change(action: str, *photos: str, **more: str) -> int:
        body = {"id": random.randbytes(16).hex(), "action": action, "photos": photos, **more}
        return client.post(f"/api/albums/{album}", json=body).status_code

    assert change("create", private[0], shared[0], name="Beide") == 409
    assert change("create", private[0], name="Privat") == 204
    assert change("add", shared[0]) == 409

    sign_in(client, "ben")
    assert not any(entry["own"] for entry in client.get("/api/albums").json()["albums"])
    assert client.get(f"/api/search?album={album}").json()["total"] == 0
    assert change("rename", name="Fremd") == 404
    assert change("add", private[0]) == 404


def test_many_photos_at_once(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "ben")
    photos = [photo[0] for photo in client.get("/api/search?media=image").json()["photos"][:3]]

    def change(field: str, value: int, id: str, wanted: list[str] = photos) -> int:
        body = {"id": id, "photos": wanted, "field": field, "value": value}
        return client.post("/api/changes/many", json=body).status_code

    first, second = (random.randbytes(16).hex() for _ in range(2))
    assert change("favorite", 2, first) == 422
    assert change("favorite", 1, first, [*photos, "unknown"]) == 404
    assert client.get("/api/edits").json().keys().isdisjoint(photos)
    assert change("favorite", 1, first) == 204
    assert change("favorite", 0, second) == 204
    assert change("favorite", 1, first) == 204  # a late repetition changes nothing
    assert client.get("/api/edits").json().keys().isdisjoint(photos)
    assert change("trash", 1, random.randbytes(16).hex()) == 204
    trash = client.get("/api/cleanup").json()["trash"]["photos"]
    assert {photo["id"] for photo in trash} == set(photos)
