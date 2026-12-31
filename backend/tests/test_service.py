from collections.abc import Iterator
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from picstead.nightly.run import run
from picstead.service import accounts
from picstead.service.app import COOKIE, create_app
from picstead.service.throttle import Throttle

from .conftest import Library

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
    for path in ("/api/overview", "/api/devices"):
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

    assert sign_in(client, "anna") == 204
    areas = {area["id"]: area for area in client.get("/api/overview").json()["areas"]}
    assert areas["privat-anna"]["years"] == [{"year": "2027", "images": 2, "videos": 0}]
    images = sum(year["images"] for year in areas["gemeinsam"]["years"])
    videos = sum(year["videos"] for year in areas["gemeinsam"]["years"])
    skipped = ("other", "ignored")
    shared = [e for e in library.manifest() if e["path"].startswith("gemeinsam/")]
    assert images + videos == sum(entry["case"] not in skipped for entry in shared)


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
