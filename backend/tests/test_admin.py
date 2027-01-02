import json
import random
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from picstead import run_status
from picstead.nightly.progress import Progress
from picstead.nightly.run import _only_run, run
from picstead.service import accounts
from picstead.service.app import create_app

from .conftest import GUARD, PASSWORD, Library, sign_in

NEW = "another password"


@pytest.fixture
def managed(library: Library) -> Library:
    settings = library.folder / "settings"
    settings.mkdir()
    (library.photos / "reisen").mkdir()
    library.config = replace(
        library.config,
        settings_dir=settings,
        photo_roots=(library.photos,),
        run_on_request=True,
    )
    return library


@pytest.fixture
def admin(managed: Library) -> Iterator[TestClient]:
    """Anna may manage Picstead and has just confirmed her password."""
    connection = accounts.open_accounts(managed.config.service_dir)
    accounts.add_user(connection, "anna", PASSWORD, admin=True)
    accounts.add_user(connection, "ben", PASSWORD)
    connection.close()
    with TestClient(create_app(managed.config), headers=GUARD) as client:
        assert sign_in(client, "anna") == 204
        assert client.post("/api/admin/unlock", json={"password": PASSWORD}).status_code == 204
        yield client


def problem(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["detail"]


def test_only_with_the_right_and_the_password(admin: TestClient) -> None:
    add = {"name": "carla", "password": NEW}
    sign_in(admin, "ben")
    for method, path in (
        ("GET", ""),
        ("GET", "/run"),
        ("GET", "/folders"),
        ("POST", "/run"),
        ("POST", "/users"),
        ("POST", "/areas"),
        ("PUT", "/users/anna"),
        ("DELETE", "/users/anna"),
        ("DELETE", "/areas/shared"),
    ):
        assert admin.request(method, f"/api/admin{path}", json=add).status_code == 403, path
    assert not admin.get("/api/overview").json()["admin"]

    sign_in(admin, "anna")  # a new session
    assert problem(admin.post("/api/admin/users", json=add)) == (403, "locked")
    assert admin.get("/api/admin").json()["unlocked"] == 0
    wrong = admin.post("/api/admin/unlock", json={"password": "wrong"})
    assert problem(wrong) == (403, "password")
    assert admin.post("/api/admin/unlock", json={"password": PASSWORD}).status_code == 204
    assert admin.get("/api/admin").json()["unlocked"] > 800
    assert admin.post("/api/admin/users", json=add).status_code == 204


def test_accounts(admin: TestClient) -> None:
    add = {"name": " Carla ", "password": NEW}
    assert admin.post("/api/admin/users", json=add).status_code == 204
    assert problem(admin.post("/api/admin/users", json=add)) == (409, "exists")
    short = {"name": "dora", "password": "short"}
    assert problem(admin.post("/api/admin/users", json=short)) == (409, "account")

    users = {user["name"]: user for user in admin.get("/api/admin").json()["users"]}
    assert users["carla"] == {
        "name": "carla",
        "admin": False,
        "meters": True,
        "edits": True,
        "deletes": True,
        "lastSeen": None,
    }
    assert users["anna"]["admin"]
    assert users["anna"]["lastSeen"]

    assert admin.put("/api/admin/users/carla", json={"admin": True}).status_code == 204
    assert admin.put("/api/admin/users/ben", json={"password": NEW}).status_code == 204
    assert admin.delete("/api/admin/users/carla").status_code == 204
    assert admin.delete("/api/admin/users/carla").status_code == 404
    # Otherwise nobody might be left who can manage anything.
    assert problem(admin.put("/api/admin/users/anna", json={"admin": False})) == (409, "self")
    assert problem(admin.delete("/api/admin/users/anna")) == (409, "self")

    assert admin.put("/api/admin/users/ben", json={"meters": False}).status_code == 204
    users = {user["name"]: user for user in admin.get("/api/admin").json()["users"]}
    assert (users["ben"]["meters"], users["anna"]["meters"]) == (False, True)

    log = admin.get("/api/admin/run").json()["changes"]
    assert [(entry["action"], entry["detail"]) for entry in log] == [
        ("meters-off", "ben"),
        ("user-remove", "carla"),
        ("password", "ben"),
        ("admin-on", "carla"),
        ("user-add", "carla"),
    ]
    assert NEW not in json.dumps(log)
    assert sign_in(admin, "ben", NEW) == 204


def test_own_password(admin: TestClient) -> None:
    sign_in(admin, "ben")
    wrong = {"current": "wrong", "new": NEW}
    assert problem(admin.post("/api/password", json=wrong)) == (403, "password")
    assert admin.post("/api/password", json={"current": PASSWORD, "new": NEW}).status_code == 204
    assert admin.get("/api/overview").status_code == 401
    assert sign_in(admin, "ben") == 401
    assert sign_in(admin, "ben", NEW) == 204


def test_areas(managed: Library, admin: TestClient) -> None:
    assert run(managed.config) == "ok"
    folder = str(managed.photos / "reisen")
    add = {"name": "Reisen", "path": folder, "members": ["anna", "ben"]}
    before = admin.get("/api/overview").json()["run"]["id"]
    assert admin.post("/api/admin/areas", json=add).status_code == 204
    overview = admin.get("/api/overview").json()
    assert "Reisen" in [area["name"] for area in overview["areas"]]
    assert overview["run"]["id"] != before, "the app has to load everything again"
    assert problem(admin.post("/api/admin/areas", json=add)) == (409, "overlap")
    nobody = {**add, "members": ["nobody"]}
    assert problem(admin.put("/api/admin/areas/reisen", json=nobody)) == (409, "member")
    alone = {**add, "name": "Meine Reisen", "members": ["anna"]}
    assert admin.put("/api/admin/areas/reisen", json=alone).status_code == 204
    found = {area["id"]: area for area in admin.get("/api/admin").json()["areas"]}
    assert (found["reisen"]["name"], found["reisen"]["members"]) == ("Meine Reisen", ["anna"])
    assert admin.delete("/api/admin/areas/reisen").status_code == 204
    assert problem(admin.delete("/api/admin/areas/reisen")) == (409, "unknown")
    relative = {**add, "path": "reisen"}
    assert problem(admin.post("/api/admin/areas", json=relative)) == (409, "outside")


def private_area_of_ben(library: Library, client: TestClient) -> str:
    """Anna sets it up, and from then on only Ben can change it."""
    folder = library.photos / "reisen" / "ben"
    folder.mkdir()
    (folder / "Geheim").mkdir()
    add = {"name": "Privat Ben", "path": str(folder), "members": ["ben"]}
    assert client.post("/api/admin/areas", json=add).status_code == 204
    return str(folder)


def test_private_areas_of_others_stay_private(managed: Library, admin: TestClient) -> None:
    folder = private_area_of_ben(managed, admin)
    area = next(
        area for area in admin.get("/api/admin").json()["areas"] if area["name"] == "Privat Ben"
    )
    assert not area["mine"]
    me = {"name": "Privat Ben", "path": folder, "members": ["anna", "ben"]}
    assert problem(admin.put(f"/api/admin/areas/{area['id']}", json=me)) == (409, "foreign")
    above = admin.get("/api/admin/folders", params={"path": str(managed.photos / "reisen")})
    assert above.json()["folders"] == [{"path": folder, "name": "ben", "open": False}]
    for path in (folder, f"{folder}/Geheim", str(managed.folder), f"{managed.photos}/.."):
        answer = admin.get("/api/admin/folders", params={"path": path})
        assert answer.status_code == 403, path


def test_messages_hide_names_in_foreign_areas(managed: Library, admin: TestClient) -> None:
    folder = private_area_of_ben(managed, admin)
    for path in (f"{folder}/Geheim/IMG_1.jpg", f"{managed.photos}/shared/IMG_2.jpg"):
        with open(path, "wb") as file:  # noqa: PTH123
            file.write(b"no picture")
    config = replace(managed.config, settle_seconds=0)
    assert run(config) == "ok"
    answer = admin.get("/api/admin/run")
    assert "IMG_2" in answer.text
    assert "Geheim" not in answer.text
    messages = answer.json()["messages"]
    assert any(message["text"] is None for message in messages)
    assert messages[0]["text"] == "The run has ended"
    assert answer.json()["runs"][0]["state"] == "ok"
    sign_in(admin, "ben")
    log = run_status.messages(config.library_dir, 100)
    assert any("Geheim" in message["text"] for message in log)


def test_progress_while_a_run_is_active(managed: Library, admin: TestClient) -> None:
    assert admin.get("/api/admin/run").json()["running"] is None
    with _only_run(managed.config.library_dir):
        progress = Progress()
        progress.open(managed.config.library_dir)
        progress.step("read", 100, "shared")
        running = admin.get("/api/admin/run").json()["running"]
        assert (running["step"], running["area"], running["total"]) == ("read", "Shared", 100)
        assert problem(admin.post("/api/admin/run")) == (409, "running")
    assert admin.get("/api/admin/run").json()["running"] is None


def test_requested_run(
    managed: Library, admin: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def request() -> Any:
        return admin.get("/api/admin/run").json()["request"]

    assert request() is None
    assert admin.post("/api/admin/run").status_code == 204
    assert request() == "waiting"
    later = time.time() + 300
    with monkeypatch.context() as patch:
        patch.setattr(time, "time", lambda: later)
        assert request() == "stuck"
    time.sleep(0.02)
    run(managed.config)
    assert request() is None


def test_first_account_may_manage(
    library: Library, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from picstead import cli

    monkeypatch.setattr("getpass.getpass", lambda _: PASSWORD)
    config = str(library.folder / "config.toml")
    for arguments in (["add", "anna"], ["add", "ben"], ["add", "carla"], ["admin", "ben"]):
        assert cli.main(["--config", config, "user", *arguments]) == 0
    capsys.readouterr()
    cli.main(["--config", config, "user", "list"])
    assert capsys.readouterr().out.split("\n")[:3] == ["anna (admin)", "ben (admin)", "carla"]


def test_users_who_may_not_delete(managed: Library, admin: TestClient) -> None:
    run(managed.config)
    private_area_of_ben(managed, admin)
    config = replace(managed.config, trash=frozenset({"shared"}))
    with TestClient(create_app(config), headers=GUARD) as ben:
        assert sign_in(ben, "ben") == 204
        photos = ben.get("/api/search?area=shared").json()["photos"]
        photo, other = photos[0][0], photos[1][0]

        def put(client: TestClient, value: int, path: str = "", field: str = "trash") -> int:
            body = {"id": random.randbytes(16).hex(), "field": field, "value": value}
            which = {"photos": [photo]} if path else {"photo": photo, "last_copy": True}
            return client.post(f"/api/changes{path}", json={**body, **which}).status_code

        assert ben.get("/api/overview").json()["deletes"] is True
        assert admin.put("/api/admin/users/ben", json={"deletes": False}).status_code == 204
        assert ben.get("/api/overview").json()["deletes"] is False
        assert put(ben, 1) == put(ben, 1, "/many") == 403
        assert put(ben, 1, field="favorite") == 204
        body = {"id": random.randbytes(16).hex(), "area": "shared", "digest": "0" * 16}
        assert ben.post("/api/trash", json=body).status_code == 403

        # Nobody else would see the photo any more.
        areas = {area["name"]: area["id"] for area in ben.get("/api/overview").json()["areas"]}
        alone = areas["Privat Ben"]
        move = {"id": random.randbytes(16).hex(), "photos": [other], "area": alone}
        assert ben.post("/api/areas", json=move).status_code == 403

        assert put(admin, 1, "/many") == 204
        # Restoring does no harm.
        assert put(ben, 0) == 204
        assert admin.put("/api/admin/users/ben", json={"deletes": True}).status_code == 204
        assert put(ben, 1, "/many") == 204


def test_users_who_may_only_view(managed: Library, admin: TestClient) -> None:
    run(managed.config)
    app = create_app(managed.config)
    with TestClient(app, headers=GUARD) as ben:
        assert sign_in(ben, "ben") == 204
        photo = ben.get("/api/search?area=shared").json()["photos"][0][0]

        def favorite() -> int:
            body = {"id": random.randbytes(16).hex(), "field": "favorite", "value": 1}
            return ben.post("/api/changes", json={**body, "photo": photo}).status_code

        assert favorite() == 204
        assert admin.put("/api/admin/users/ben", json={"edits": False}).status_code == 204
        overview = ben.get("/api/overview").json()
        # Without changes, there is no deleting either.
        assert overview["edits"] is overview["deletes"] is False
        assert favorite() == 403
        assert ben.get(f"/api/photos/{photo}/preview").status_code == 200

        own = {
            *("/api/session", "/api/password", "/api/account", "/api/access"),
            *("/api/devices/{device_id}", "/api/access/{access_id}", "/api/highlights/hidden"),
            *("/api/notifications", "/api/notifications/test"),
        }
        closed = [
            (method, route.path)
            for route in app.routes
            if isinstance(route, APIRoute)
            and route.path.startswith("/api/")
            and not route.path.startswith("/api/admin")
            and route.path not in own
            for method in (route.methods or set()) - {"GET", "HEAD"}
        ]
        assert len(closed) > 20
        # Also finds routes that are added later.
        for method, path in closed:
            assert ben.request(method, path, json={}).status_code == 403, path

        # What belongs to the account itself stays open.
        theme = {"id": random.randbytes(16).hex(), "theme": "favorites", "hidden": True}
        assert ben.post("/api/highlights/hidden", json=theme).status_code == 204
        assert ben.put("/api/account", json={"meters": False}).status_code == 204
        password = {"current": PASSWORD, "new": NEW}
        assert ben.post("/api/password", json=password).status_code == 204

    assert admin.put("/api/admin/users/ben", json={"edits": True}).status_code == 204
    state = admin.get("/api/admin").json()
    assert all(user["edits"] and user["deletes"] for user in state["users"])


def test_new_user_who_may_only_view(admin: TestClient) -> None:
    add = {"name": "carla", "password": NEW, "edits": False}
    assert admin.post("/api/admin/users", json=add).status_code == 204
    users = {user["name"]: user for user in admin.get("/api/admin").json()["users"]}
    assert users["carla"]["edits"] is False
    changes = admin.get("/api/admin/run").json()["changes"]
    assert [change["action"] for change in changes[:2]] == ["edits-off", "user-add"]
