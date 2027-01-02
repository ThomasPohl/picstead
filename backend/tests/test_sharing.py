import io
import random
import shutil
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageOps

from picstead.areas import AreaStore
from picstead.config import Config, ConfigError, Sharing, parse_config
from picstead.nightly.run import run
from picstead.service import accounts, sharing
from picstead.service.guests import create_guest_app

from .conftest import Library, sign_in
from .test_people import open_app


class Home:
    def __init__(self, library: Library) -> None:
        self.settings = Sharing("https://share.example.org", library.folder / "shared")
        self.config: Config = replace(library.config, sharing=self.settings)
        web = library.folder / "web"
        (web / "share" / "assets").mkdir(parents=True)
        (web / "share" / "share.html").write_text("<p>Guests</p>")
        # Guests only get what is in the folder, so the rest may not even exist for them.
        self.guest = TestClient(create_guest_app(self.settings, web))

    def update(self) -> None:
        sharing.Sharer(self.config, self.settings, AreaStore(self.config)).update()

    def files(self) -> list[str]:
        folder = self.settings.folder
        return sorted(file.name for file in folder.iterdir()) if folder.is_dir() else []


def new_id() -> str:
    return random.randbytes(16).hex()


def share(client: TestClient, album: str, **how: Any) -> dict[str, Any]:
    body = {"id": new_id(), "album": album, "days": 30, **how}
    answer = client.post("/api/shares", json=body)
    assert answer.status_code == 204, answer.text
    found: dict[str, Any] = next(
        link for link in client.get("/api/shares").json() if link["id"] == body["id"]
    )
    return found


def path_of(link: dict[str, Any]) -> str:
    return str(link["address"]).removeprefix("https://share.example.org")


def own_album(client: TestClient, count: int = 3) -> tuple[str, list[str]]:
    found = client.get("/api/search?area=shared&media=image").json()["photos"]
    photos = [photo[0] for photo in found[:count]]
    album = new_id()
    body = {"id": new_id(), "action": "create", "name": "For <b>friends</b>", "photos": photos}
    assert client.post(f"/api/albums/{album}", json=body).status_code == 204
    return album, photos


@pytest.fixture
def home(library: Library) -> Iterator[tuple[Home, TestClient]]:
    found = Home(library)
    run(found.config)
    with open_app(found.config) as client:
        sign_in(client, "anna")
        yield found, client


def test_guests_see_one_album(home: tuple[Home, TestClient]) -> None:
    found, client = home
    guest = found.guest
    album, photos = own_album(client)
    link = share(client, album)
    path = path_of(link)
    assert (link["album"], link["user"], link["password"]) == (album, "anna", False)
    assert client.get("/api/overview").json()["sharing"]

    page = guest.get(path)
    assert page.status_code == 200
    assert page.headers["X-Robots-Tag"] == "noindex, nofollow"
    shown = guest.get(f"{path}/album").json()
    assert shown["name"] == "For <b>friends</b>"
    assert 0 < len(shown["photos"]) <= len(photos)
    # Nothing that tells more than the picture itself
    assert set(shown["photos"][0]) == {"name", "size", "color"}
    for photo in shown["photos"]:
        for size in ("", "-small"):
            answer = guest.get(f"{path}/{photo['name']}{size}.jpg")
            assert answer.headers["Content-Type"] == "image/jpeg"
            with Image.open(io.BytesIO(answer.content)) as image:
                assert not image.getexif()

    for wrong in (
        f"/s/{'a' * 32}/album",
        f"{path}/{'0' * 32}.jpg",
        f"{path[:-1]}/album",
        "/api/overview",
        "/",
        "/s/..%2f..%2falbum",
    ):
        assert guest.get(wrong).status_code == 404, wrong
    assert guest.get(f"{path}/..%2f{found.files()[0]}").status_code in (404, 422)


def test_it_follows_the_album(home: tuple[Home, TestClient]) -> None:
    found, client = home
    album, photos = own_album(client)
    path = path_of(share(client, album))
    before = found.guest.get(f"{path}/album").json()["photos"]

    # What goes into the trash or to a private area disappears for guests as well.
    change = {"id": new_id(), "photo": photos[0], "field": "trash", "value": 1, "last_copy": True}
    assert client.post("/api/changes", json=change).status_code == 204
    body = {"id": new_id(), "photos": [photos[1]], "area": "private-anna"}
    assert client.post("/api/areas", json=body).status_code == 200
    found.update()
    after = found.guest.get(f"{path}/album").json()["photos"]
    assert len(after) == len(before) - 2
    [gone, *_] = [photo["name"] for photo in before if photo not in after]
    assert found.guest.get(f"{path}/{gone}.jpg").status_code == 404
    assert len(found.files()) == 1 + 2 * len(after)

    times = {name: (found.settings.folder / name).stat().st_mtime_ns for name in found.files()}
    found.update()
    assert times == {
        name: (found.settings.folder / name).stat().st_mtime_ns for name in found.files()
    }

    delete = {"id": new_id(), "action": "delete", "photos": []}
    assert client.post(f"/api/albums/{album}", json=delete).status_code == 204
    found.update()
    assert found.files() == []
    assert found.guest.get(f"{path}/album").status_code == 404


def test_details_only_if_chosen(home: tuple[Home, TestClient]) -> None:
    found, client = home
    album, photos = own_album(client, 1)
    text = {"id": new_id(), "photo": photos[0], "text": "At the lake"}
    assert client.post("/api/captions", json=text).status_code == 204
    rotate = {"id": new_id(), "photo": photos[0], "field": "rotation", "value": 90}
    assert client.post("/api/changes", json=rotate).status_code == 204
    path = path_of(share(client, album, details=True))
    [photo] = found.guest.get(f"{path}/album").json()["photos"]
    assert photo["text"] == "At the lake"
    assert photo["date"]
    with Image.open(io.BytesIO(found.guest.get(f"{path}/{photo['name']}.jpg").content)) as image:
        width, height = ImageOps.exif_transpose(image).size
    assert (width > height) == (photo["size"][0] > photo["size"][1])


def test_password(home: tuple[Home, TestClient]) -> None:
    found, client = home
    guest = found.guest
    album, _ = own_album(client)
    path = path_of(share(client, album, password="lake house"))
    assert guest.get(f"{path}/album").status_code == 401
    assert guest.get(f"{path}/album?key=ä").status_code == 401
    assert guest.post(f"{path}/open", json={"password": "wrong"}).status_code == 401
    key = guest.post(f"{path}/open", json={"password": "lake house"}).json()["key"]
    [photo, *_] = guest.get(f"{path}/album?key={key}").json()["photos"]
    assert guest.get(f"{path}/{photo['name']}.jpg").status_code == 401
    assert guest.get(f"{path}/{photo['name']}.jpg?key={key}").status_code == 200
    for _ in range(5):
        guest.post(f"{path}/open", json={"password": "wrong"})
    answer = guest.post(f"{path}/open", json={"password": "lake house"})
    assert answer.status_code == 429
    assert "Retry-After" in answer.headers


def test_a_link_ends(home: tuple[Home, TestClient], monkeypatch: pytest.MonkeyPatch) -> None:
    found, client = home
    album, _ = own_album(client)
    first, second = share(client, album), share(client, album)
    assert client.delete(f"/api/shares/{first['id']}").status_code == 204
    assert client.delete(f"/api/shares/{first['id']}").status_code == 404
    assert found.guest.get(f"{path_of(first)}/album").status_code == 404
    assert found.guest.get(f"{path_of(second)}/album").status_code == 200

    with closing(accounts.open_accounts(found.config.service_dir)) as connection:
        connection.execute("UPDATE share SET until = '2026-01-01T00:00:00+00:00'")
    assert client.get("/api/shares").json() == []
    found.update()
    assert found.files() == []

    # Whoever may no longer change anything does not share anything either.
    third = share(client, album)
    with closing(accounts.open_accounts(found.config.service_dir)) as connection:
        accounts.set_edits(connection, "anna", False)
    assert client.get("/api/shares").json() == []
    found.update()
    assert found.guest.get(f"{path_of(third)}/album").status_code == 404


def test_expired_before_the_service_notices(home: tuple[Home, TestClient]) -> None:
    found, client = home
    album, _ = own_album(client)
    path = path_of(share(client, album))
    [file] = found.settings.folder.glob("*.json")
    year = str(client.get("/api/shares").json()[0]["until"])[:4]
    file.write_text(file.read_text().replace(f'"until": "{year}', '"until": "2020'))
    assert found.guest.get(f"{path}/album").status_code == 404


def test_only_own_areas(home: tuple[Home, TestClient]) -> None:
    _, client = home
    secret = client.get("/api/search?area=private-anna&media=image").json()["photos"][0][0]
    album = new_id()
    body = {"id": new_id(), "action": "create", "name": "Secret", "photos": [secret]}
    assert client.post(f"/api/albums/{album}", json=body).status_code == 204
    link = share(client, album)
    sign_in(client, "ben")
    assert client.get("/api/shares").json() == []
    assert client.delete(f"/api/shares/{link['id']}").status_code == 404
    wanted = {"id": new_id(), "album": album, "days": 1}
    assert client.post("/api/shares", json=wanted).status_code == 404
    assert client.post("/api/shares", json={**wanted, "days": 9999}).status_code == 422


def test_a_full_disk(home: tuple[Home, TestClient], monkeypatch: pytest.MonkeyPatch) -> None:
    found, client = home
    album, _ = own_album(client)
    full = shutil.disk_usage(found.config.library_dir)._replace(free=0)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: full)
    body = {"id": new_id(), "album": album, "days": 1}
    assert client.post("/api/shares", json=body).status_code == 507
    assert client.get("/api/shares").json() == found.files() == []


def test_switched_off(client: TestClient) -> None:
    sign_in(client, "anna")
    assert client.get("/api/overview").json()["sharing"] is False
    assert client.get("/api/shares").json() == []
    body = {"id": new_id(), "album": new_id(), "days": 1}
    assert client.post("/api/shares", json=body).status_code == 404


def test_settings(tmp_path: Path) -> None:
    raw: dict[str, Any] = {"storage": {"library": "a", "service": "b"}}
    raw["areas"] = [{"id": "a", "name": "A", "path": "c", "members": []}]
    table = {"enabled": True, "address": "https://share.example.org/", "folder": "d"}
    found = parse_config({**raw, "sharing": table}, tmp_path)
    assert found.sharing == Sharing("https://share.example.org", tmp_path / "d", 8421)
    for wrong in ({"address": "share.example.org"}, {"folder": ""}, {"folder": "c/d"}):
        with pytest.raises(ConfigError):
            parse_config({**raw, "sharing": {**table, **wrong}}, tmp_path)
