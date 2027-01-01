"""Photos that were moved to another area by hand must be gone for everybody else."""

import random
import shutil
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead.library import open_snapshot
from picstead.nightly.run import run
from picstead.service import area_changes
from picstead.service.app import create_app

from .conftest import GUARD, Library, sign_in

# Groups of similar faces
from .test_people import album, change, groups, open_app, people, showing

__all__ = ["album"]


def move(client: TestClient, photos: list[str], area: str) -> tuple[str, int]:
    id = random.randbytes(16).hex()
    answer = client.post("/api/areas", json={"id": id, "photos": photos, "area": area})
    assert answer.status_code == 200, answer.text
    return id, answer.json()["changed"]


def undo(client: TestClient, change: str) -> int:
    answer = client.post("/api/areas", json={"id": random.randbytes(16).hex(), "undo": change})
    return int(answer.json()["changed"])


def everything(client: TestClient, photo: str) -> set[int]:
    """Status of everything there is to get about one photo"""
    run = client.get("/api/overview").json()["run"]["id"]
    tile = client.get(f"/api/tiles/{run}", params={"ids": photo})
    assert tile.status_code == 200
    answers = {
        client.get(f"/api/photos/{photo}/{part}").status_code
        for part in ("preview", "original", "file", "info", "stack")
    }
    body = {"id": random.randbytes(16).hex(), "photo": photo, "field": "favorite", "value": 1}
    answers.add(client.post("/api/changes", json=body).status_code)
    found = [row[0] for row in client.get("/api/search").json()["photos"]]
    return answers | {200 if photo in found or len(tile.content) > 4 else 404}


def newest(client: TestClient, area: str = "gemeinsam") -> list[Any]:
    """Of those that a browser can show as they are"""
    photos = client.get("/api/search", params={"area": area, "media": "image"}).json()["photos"]
    row: list[Any] = next(
        photo
        for photo in photos
        if photo[2] and client.get(f"/api/photos/{photo[0]}/original").is_success
    )
    return row


def counts(client: TestClient) -> dict[str, int]:
    areas = client.get("/api/overview").json()["areas"]
    return {area["id"]: area["images"] + area["videos"] for area in areas}


def test_hidden_from_everybody_else(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "anna")
    photo, taken_at, *_ = newest(client)
    before = counts(client)
    moved, number = move(client, [photo], "privat-anna")
    assert number == 1
    assert everything(client, photo) == {200, 204}
    info = client.get(f"/api/photos/{photo}/info").json()
    assert (info["area"], info["home"]) == ("Privat Anna", "Gemeinsam")
    after = counts(client)
    assert after["gemeinsam"] == before["gemeinsam"] - 1
    assert after["privat-anna"] == before["privat-anna"] + 1
    year = client.get(f"/api/years/{taken_at[:4]}").json()["photos"]
    assert photo in [row[0] for row in year]

    sign_in(client, "ben")
    assert everything(client, photo) == {404}
    assert counts(client)["gemeinsam"] == before["gemeinsam"] - 1
    year = client.get(f"/api/years/{taken_at[:4]}").json()
    assert photo not in [row[0] for row in year.get("photos", [])]
    assert undo(client, moved) == 0, "only whoever moved it"
    body = {"id": random.randbytes(16).hex(), "photos": [photo], "area": "gemeinsam"}
    assert client.post("/api/areas", json=body).status_code == 404

    # The next run does not know about it, and it still counts.
    run(library.config)
    assert everything(client, photo) == {404}

    sign_in(client, "anna")
    assert undo(client, moved) == 1
    assert client.get(f"/api/photos/{photo}/info").json()["home"] is None
    sign_in(client, "ben")
    assert 404 not in everything(client, photo)


def test_sharing_a_private_photo(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "anna")
    photo = newest(client, "privat-anna")[0]
    sign_in(client, "ben")
    assert everything(client, photo) == {404}
    sign_in(client, "anna")
    move(client, [photo], "gemeinsam")
    sign_in(client, "ben")
    assert everything(client, photo) == {200, 204}
    info = client.get(f"/api/photos/{photo}/info").json()
    assert (info["area"], info["home"], info["folder"]) == ("Gemeinsam", None, "")
    assert info["albums"] == []


def test_only_own_areas(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "ben")
    photo = newest(client)[0]
    for body in (
        {"photos": [photo], "area": "privat-anna"},
        {"photos": [photo], "area": "unknown"},
        {"photos": ["x"], "area": "gemeinsam"},
    ):
        answer = client.post("/api/areas", json={"id": random.randbytes(16).hex(), **body})
        assert answer.status_code == 404
    both = {"id": "0" * 32, "photos": [photo], "area": "gemeinsam", "undo": "1" * 32}
    assert client.post("/api/areas", json=both).status_code == 422


def test_copies_go_along(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "anna")
    photo = newest(client)[0]
    path = next(iter(paths(library, photo)))
    shutil.copy2(path, path.with_name("Kopie.jpg").with_suffix(path.suffix))
    run(library.config)
    copies = client.get("/api/cleanup").json()["duplicates"]["total"]
    _, number = move(client, [photo], "privat-anna")
    assert number == 2
    assert client.get("/api/cleanup").json()["duplicates"]["total"] == copies
    sign_in(client, "ben")
    assert client.get("/api/cleanup").json()["duplicates"]["total"] == copies - 1


def paths(library: Library, photo: str) -> list[Any]:
    with open_snapshot(library.config.library_dir) as snapshot:
        assert snapshot is not None
        rows = snapshot.execute("SELECT area, path FROM photo WHERE id = ?", (photo,)).fetchall()
    folders = {area.id: area.path for area in library.config.areas}
    return [folders[row["area"]] / row["path"] for row in rows]


def test_albums(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "anna")
    photo = newest(client)[0]
    number = "a" * 32
    body = {"id": "1" * 32, "action": "create", "name": "Meins", "photos": [photo]}
    assert client.post(f"/api/albums/{number}", json=body).status_code == 204
    moved, _ = move(client, [photo], "privat-anna")
    info = client.get(f"/api/photos/{photo}/info").json()
    assert info["albums"] == []
    assert client.get("/api/search", params={"album": number}).json()["total"] == 0
    again = {"id": "2" * 32, "action": "add", "photos": [photo]}
    assert client.post(f"/api/albums/{number}", json=again).status_code == 409
    undo(client, moved)
    assert client.get("/api/search", params={"album": number}).json()["total"] == 1


def test_people_keep_their_names(album: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    # The pictures look so much alike that all would go along.
    monkeypatch.setattr(
        area_changes, "with_copies", lambda _, photos: [photo["id"] for photo in photos]
    )
    with open_app(album.config) as client:
        sign_in(client, "anna")
        [*shared] = [group for group in groups(client) if group["photos"] == 5]
        faces = shared[0]["faces"]
        photos = [face.split("-")[0] for face in faces]
        # The only face that carries the name of the whole group
        change(client, faces=[faces[0]], whole=True, name="Oma")
        assert people(client) == {"Oma": 5}
        moved, _ = move(client, [photos[0]], "privat-anna")
        assert people(client) == {"Oma": 5}
        sign_in(client, "ben")
        assert people(client) == {"Oma": 4}
        assert client.get(f"/api/faces/{faces[0]}").status_code == 404
        sign_in(client, "anna")
        # A new name for the private photo alone stays private.
        change(client, faces=[faces[0]], whole=True, name="Geheim")
        sign_in(client, "ben")
        assert people(client) == {"Oma": 4}
        assert showing(client, q="geheim") == showing(client, person="Geheim") == 0
        for photo in photos[1:]:
            found = client.get(f"/api/photos/{photo}/info").json()["faces"]
            assert max(face["others"] for face in found) <= 4
        sign_in(client, "anna")
        undo(client, moved)
        sign_in(client, "ben")
        assert sum(people(client).values()) == 5


def test_service_restarts(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "anna")
    photo = newest(client)[0]
    move(client, [photo], "privat-anna")
    with closing(TestClient(create_app(library.config), headers=GUARD)) as other:
        sign_in(other, "ben")
        assert other.get(f"/api/photos/{photo}/preview").status_code == 404
