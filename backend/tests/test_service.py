import io
import secrets
import sqlite3
from collections.abc import Iterator
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.library import open_library
from picstead.nightly.run import run
from picstead.previews import PreviewStore
from picstead.service import accounts, changes, duplicates, timeline
from picstead.service.app import COOKIE, create_app
from picstead.service.throttle import Throttle

from .conftest import Library, connect_with_log

GUARD = {"X-Picstead": "1"}
PASSWORD = "correct horse"


@pytest.fixture
def client(library: Library) -> Iterator[TestClient]:
    connection = accounts.open_accounts(library.config.service_dir)
    for name in ("anna", "ben"):
        accounts.add_user(connection, name, PASSWORD)
    connection.close()
    with TestClient(create_app(library.config), headers=GUARD) as client:
        yield client


def sign_in(client: TestClient, name: str, password: str = PASSWORD) -> int:
    answer = client.post("/api/session", json={"name": name, "password": password})
    return int(answer.status_code)


def test_everything_needs_a_sign_in(client: TestClient) -> None:
    paths = (
        "/api/overview",
        "/api/devices",
        "/api/years/2027",
        "/api/packs/2027-08/0/x",
        "/api/photos/x/preview",
    )
    for path in paths:
        assert client.get(path).status_code == 401
    assert client.get("/api/health").status_code == 200
    assert client.get("/openapi.json").status_code == 404


def test_users_only_see_their_areas(client: TestClient, library: Library) -> None:
    assert sign_in(client, "Ben") == 204
    assert client.get("/api/overview").json()["run"] is None  # nothing indexed yet
    run(library.config)
    overview = client.get("/api/overview").json()
    assert overview["user"] == "ben"
    assert [area["id"] for area in overview["areas"]] == ["gemeinsam"]
    assert overview["run"]["state"] == "ok"

    assert "2027-08" in dict(overview["months"])

    assert sign_in(client, "anna") == 204
    overview = client.get("/api/overview").json()
    shared, private = overview["areas"]
    assert (private["id"], private["images"], private["videos"]) == ("privat-anna", 2, 0)
    skipped = ("other", "ignored")
    entries = [e for e in library.manifest() if e["case"] not in skipped]
    assert shared["images"] + shared["videos"] + 2 == len(entries)
    assert sum(count for _, count in overview["months"]) == len(entries)


def unpack(data: bytes) -> list[bytes]:
    tiles = []
    while data:
        length = int.from_bytes(data[:4], "big")
        tiles.append(data[4 : 4 + length])
        data = data[4 + length :]
    return tiles


def test_packs_match_the_year(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    year = client.get("/api/years/2027").json()
    times = [photo[1] for photo in year["photos"]]
    assert times == sorted(times, reverse=True)

    august = [photo for photo in year["photos"] if photo[1].startswith("2027-08")]
    (version,) = year["packs"]["2027-08"]
    answer = client.get(f"/api/packs/2027-08/0/{version}")
    assert "immutable" in answer.headers["cache-control"]
    assert answer.headers["vary"] == "Cookie"
    tiles = unpack(answer.content)
    assert len(tiles) == len(august)
    for (_, _, color, video, *_), tile in zip(august, tiles, strict=True):
        assert bool(color) == tile.startswith(b"\xff\xd8")
        assert not (video and tile)
    assert any(tiles)


def test_packs_never_contain_foreign_photos(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    private = client.get("/api/years/2027").json()
    sign_in(client, "ben")
    shared = client.get("/api/years/2027").json()
    assert len(shared["photos"]) == len(private["photos"]) - 2
    # Even with the right address, Ben does not get the pack that includes private photos.
    (version,) = private["packs"]["2027-08"]
    assert client.get(f"/api/packs/2027-08/0/{version}").status_code == 409


def test_large_previews(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    private = client.get("/api/years/2027").json()["photos"]
    photo = next(photo for photo in private if photo[2])
    answer = client.get(f"/api/photos/{photo[0]}/preview")
    assert answer.content.startswith(b"\xff\xd8")
    assert Image.open(io.BytesIO(answer.content)).size == (photo[4], photo[5])
    again = client.get(
        f"/api/photos/{photo[0]}/preview", headers={"If-None-Match": answer.headers["etag"]}
    )
    assert (again.status_code, again.content) == (304, b"")

    video = next(photo for photo in private if photo[3])
    assert client.get(f"/api/photos/{video[0]}/preview").status_code == 404

    sign_in(client, "ben")
    shared = client.get("/api/years/2027").json()["photos"]
    hidden = {photo[0] for photo in private} - {photo[0] for photo in shared}
    assert len(hidden) == 2
    for number in hidden:
        assert client.get(f"/api/photos/{number}/preview").status_code == 404


def test_search_delivers_photos_and_tiles(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    result = client.get("/api/search", params={"q": "Hallstatt 2027"}).json()
    assert result["total"] == len(result["photos"]) > 0
    ids = [photo[0] for photo in result["photos"]][:100]
    address = f"/api/tiles/{result['run']}?ids={','.join([*ids, 'unknown'])}"
    tiles = unpack(client.get(address).content)
    assert [bool(tile) for tile in tiles] == [bool(p[2]) for p in result["photos"]] + [False]
    assert client.get("/api/tiles/0-0?ids=x").status_code == 409
    assert "Hallstatt" in client.get("/api/suggestions").json()["places"]

    # The private photo was taken in Cologne. Ben finds neither it nor its tile.
    private = client.get("/api/search", params={"q": "Köln August 2027"}).json()["photos"]
    sign_in(client, "ben")
    shared = client.get("/api/search", params={"q": "Köln August 2027"}).json()["photos"]
    hidden = {photo[0] for photo in private} - {photo[0] for photo in shared}
    assert hidden
    answer = client.get(f"/api/tiles/{result['run']}?ids={','.join(hidden)}")
    assert not any(unpack(answer.content))


def change(client: TestClient, photo: str, field: str, value: int, id: str = "") -> int:
    body = {"id": id or secrets.token_hex(16), "photo": photo, "field": field, "value": value}
    return int(client.post("/api/changes", json=body).status_code)


def test_changes_are_logged_and_the_last_one_wins(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    photo, other = (row[0] for row in client.get("/api/years/2027").json()["photos"][:2])
    first = secrets.token_hex(16)
    assert change(client, photo, "rotation", 90, first) == 204
    assert change(client, photo, "rotation", 180) == 204
    assert change(client, photo, "rotation", 90, first) == 204  # sent again, no effect
    assert change(client, other, "favorite", 1) == 204
    assert client.get("/api/edits").json() == {
        photo: {"rotation": 180},
        other: {"favorite": 1},
    }
    found = client.get("/api/search", params={"q": "Favoriten"}).json()["photos"]
    assert [row[0] for row in found] == [other]

    assert change(client, other, "favorite", 0) == 204
    run(library.config)  # a new index keeps the edits
    assert client.get("/api/edits").json() == {photo: {"rotation": 180}}
    log = sqlite3.connect(library.config.service_dir / "changes.db")
    rows = log.execute("SELECT user, path, sha256, value FROM change ORDER BY number").fetchall()
    log.close()
    assert [row[3] for row in rows] == [90, 180, 1, 0]
    assert all(user == "anna" and path and len(sha256) == 64 for user, path, sha256, _ in rows)


def test_filters(client: TestClient, library: Library) -> None:
    Image.new("RGB", (40, 30)).save(library.photos / "gemeinsam" / "ohne Angaben.jpg")
    run(library.config)
    sign_in(client, "anna")

    def count(**filters: str) -> int:
        answer = client.get("/api/search", params=filters)
        assert answer.status_code == 200
        return int(answer.json()["total"])

    entries = [e for e in library.manifest() if e["case"] not in ("other", "ignored")]
    assert count() == 0
    assert count(media="image") + count(media="video") == len(entries) + 1
    assert count(area="privat-anna") == 2
    cameras = client.get("/api/suggestions").json()["cameras"]
    for camera in cameras:
        # Damaged photos may have a camera, but the manifest does not mention it.
        assert count(camera=camera) >= sum(entry["camera"] == camera for entry in entries) > 0
    assert count(unknown="date") == 1
    assert 0 < count(unknown="place", q="2027") < count(q="2027")
    assert client.get("/api/search?media=text").status_code == 422
    sign_in(client, "ben")
    assert count(area="privat-anna") == 0


def test_trash_hides_copies_but_never_the_last_one(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    before = client.get("/api/overview").json()
    cleanup = client.get("/api/cleanup").json()
    assert cleanup["trash"] == {"total": 0, "photos": []}
    groups = cleanup["duplicates"]["groups"]
    assert cleanup["duplicates"]["total"] == len(groups) > 0
    keep, *copies = (copy["id"] for copy in groups[0])
    for copy in copies:
        assert change(client, copy, "trash", 1) == 204
    assert change(client, keep, "trash", 1) == 409

    after = client.get("/api/overview").json()
    assert after["run"]["id"] != before["run"]["id"]  # tells the app to load everything anew
    images = [sum(area["images"] for area in state["areas"]) for state in (before, after)]
    assert images[0] - images[1] == len(copies)
    assert sum(n for _, n in before["months"]) - sum(n for _, n in after["months"]) == len(copies)
    year = client.get(f"/api/years/{groups[0][0]['takenAt'][:4]}").json()
    assert not {photo[0] for photo in year["photos"]} & set(copies)
    found = client.get("/api/search?media=image").json()
    assert not {photo[0] for photo in found["photos"]} & set(copies)
    assert client.get(f"/api/tiles/{before['run']['id']}?ids=x").status_code == 409

    cleanup = client.get("/api/cleanup").json()
    assert {photo["id"] for photo in cleanup["trash"]["photos"]} == set(copies)
    tiles = client.get(f"/api/tiles/{cleanup['run']}?ids={copies[0]}")
    assert unpack(tiles.content)[0]

    assert change(client, copies[0], "trash", 0) == 204
    assert change(client, keep, "trash", 1) == 204  # now the other one stays


def test_duplicates_stay_in_their_area(client: TestClient, library: Library) -> None:
    shared, private = library.photos / "gemeinsam", library.photos / "privat-anna"
    picture = private / "nur einmal.png"
    Image.new("RGB", (40, 30), "teal").save(picture)
    (shared / picture.name).write_bytes(picture.read_bytes())
    (private / "20250101_Neujahr").mkdir()
    (private / "20250101_Neujahr" / "x (1).png").write_bytes(picture.read_bytes())
    run(library.config)

    def cleanup() -> list[list[dict[str, str]]]:
        answer = client.get("/api/cleanup").json()
        groups: list[list[dict[str, str]]] = answer["duplicates"]["groups"]
        return groups

    def names() -> list[list[str]]:
        return [[f"{copy['folder']}/{copy['name']}" for copy in group] for group in cleanup()]

    sign_in(client, "anna")
    assert ["20250101_Neujahr/x (1).png", "/nur einmal.png"] in names()
    copies = next(g for g in cleanup() if g[1]["name"] == picture.name)
    assert change(client, copies[1]["id"], "favorite", 1) == 204
    assert ["/nur einmal.png", "20250101_Neujahr/x (1).png"] in names()
    sign_in(client, "ben")
    assert not any(picture.name in name for group in names() for name in group)


def test_sorted_copies_are_suggested() -> None:
    paths = [
        "Eingang/a.jpg",
        "2027/2027-07/a (1).jpg",
        "2027/2027-07/a.jpg",
        "2027/20270701_See/a.jpg",
    ]
    rows = [{"path": path, "favorite": False} for path in paths]
    ranked = sorted(rows, key=duplicates._preference)  # type: ignore[arg-type]
    assert [row["path"] for row in ranked] == [paths[3], paths[2], paths[1], paths[0]]


def test_only_known_changes_to_own_photos(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    seen = {row[0] for row in client.get("/api/search?q=20").json()["photos"]}
    sign_in(client, "ben")
    shared = {row[0] for row in client.get("/api/search?q=20").json()["photos"]}
    private = (seen - shared).pop()
    photo = shared.pop()
    assert change(client, private, "favorite", 1) == 404
    assert change(client, "unknown", "favorite", 1) == 404
    assert change(client, photo, "favorite", 2) == 422
    assert change(client, photo, "rotation", 45) == 422
    assert change(client, photo, "path", 1) == 422
    assert change(client, photo, "favorite", 1, "no number") == 422

    sign_in(client, "anna")
    assert change(client, private, "favorite", 1) == 204
    sign_in(client, "ben")
    assert client.get("/api/edits").json() == {}
    assert client.get("/api/search?q=Favoriten").json()["total"] == 0


def test_outdated_packs_are_refused(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "ben")
    before = client.get("/api/years/2027").json()
    (library.photos / "gemeinsam/Eingang/IMG_kopie.JPG").unlink()
    run(library.config)
    after = client.get("/api/years/2027").json()
    assert (before["run"], after["run"]) == ("1-0", "2-0")
    assert after["packs"]["2027-07"] == before["packs"]["2027-07"]  # untouched month stays cached
    (old,) = before["packs"]["2027-08"]
    assert client.get(f"/api/packs/2027-08/0/{old}").status_code == 409


def test_long_months_are_split(library: Library) -> None:
    filled = open_library(library.config.library_dir)
    filled.executemany(
        "INSERT INTO timeline (area, taken_at, id, sha256, media)"
        " VALUES ('a', '2027-08-01T00:00:00', ?, 'x', 'image')",
        [(f"{number:04}",) for number in range(250)],
    )
    filled.close()
    changes.open_changes(library.config.service_dir).close()
    connection = connect_with_log(library.config.library_dir, library.config.service_dir)
    packs = timeline.year(connection, ["a"], "2027")["packs"]
    store = PreviewStore(library.config.library_dir)
    sizes = [
        len(timeline.pack(connection, store, ["a"], "2027-08", number, version) or b"") // 4
        for number, version in enumerate(packs["2027-08"])
    ]
    connection.close()
    assert sizes == [100, 100, 50]


def test_wrong_password_and_unknown_user_look_the_same(client: TestClient) -> None:
    answers = [
        client.post("/api/session", json={"name": name, "password": "wrong"})
        for name in ("anna", "nobody")
    ]
    assert answers[0].status_code == answers[1].status_code == 401
    assert answers[0].json() == answers[1].json()


def test_guessing_is_slowed_down(client: TestClient) -> None:
    for _ in range(5):
        assert sign_in(client, "anna", "wrong") == 401
    assert sign_in(client, "ANNA") == 429
    assert sign_in(client, "ben") == 204


def test_throttle_forgets_oldest_names() -> None:
    throttle = Throttle(free=1, names=2)
    for name in ("a", "b", "c"):
        throttle.failed(name)
    assert [throttle.seconds_left(name) > 0 for name in "abc"] == [False, True, True]


def test_other_websites_cannot_trigger_changes(client: TestClient) -> None:
    del client.headers["X-Picstead"]
    assert sign_in(client, "anna") == 403


def test_cookie_is_protected(library: Library, client: TestClient) -> None:
    secure = create_app(replace(library.config, secure_cookies=True))
    with TestClient(secure, headers=GUARD) as other:
        answer = other.post("/api/session", json={"name": "anna", "password": PASSWORD})
    cookie = answer.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=strict"))
    assert "default-src 'none'" in answer.headers["content-security-policy"]


def test_lost_device_can_be_signed_out(library: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    with TestClient(create_app(library.config), headers=GUARD) as phone:
        sign_in(phone, "anna")
        lost = next(d for d in client.get("/api/devices").json() if not d["current"])

        with TestClient(create_app(library.config), headers=GUARD) as stranger:
            sign_in(stranger, "ben")
            assert stranger.delete(f"/api/devices/{lost['id']}").status_code == 404

        assert phone.get("/api/overview").status_code == 200
        assert client.delete(f"/api/devices/{lost['id']}").status_code == 204
        assert phone.get("/api/overview").status_code == 401
    assert client.get("/api/overview").status_code == 200


def test_sign_out_ends_the_session(client: TestClient) -> None:
    sign_in(client, "anna")
    token = client.cookies[COOKIE]
    assert client.delete("/api/session").status_code == 204
    client.cookies.set(COOKIE, token)
    assert client.get("/api/overview").status_code == 401


def test_new_password_signs_out_everywhere(library: Library, client: TestClient) -> None:
    sign_in(client, "anna")
    connection = accounts.open_accounts(library.config.service_dir)
    accounts.set_password(connection, "Anna", "another password")
    with pytest.raises(accounts.AccountError):
        accounts.set_password(connection, "anna", "short")
    connection.close()
    assert client.get("/api/overview").status_code == 401
    assert sign_in(client, "anna") == 401
    assert sign_in(client, "anna", "another password") == 204
