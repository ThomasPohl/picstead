import secrets
import shutil
import sqlite3
import time
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.config import ConfigError, parse_config
from picstead.nightly.run import run
from picstead.service import accounts
from picstead.service.app import create_app
from picstead.service.changes import open_changes
from picstead.service.log_copy import KEEP, LogCopy
from picstead.service.restore import RestoreError, restore

from .conftest import GUARD, PASSWORD, Library, sign_in


def enter(service: Path) -> None:
    with closing(open_changes(service)) as connection:
        connection.execute(
            """INSERT INTO change (id, made_at, user, photo, area, path, sha256, field, value)
            VALUES (?, '', 'anna', 'x', 'a', 'x.jpg', '', 'favorite', 1)""",
            (secrets.token_hex(16),),
        )


def test_every_change_is_copied(tmp_path: Path) -> None:
    service, target = tmp_path / "service", tmp_path / "copy"
    open_changes(service).close()
    copy = LogCopy(service, target)
    copy.update()
    # An empty log must never replace a good copy.
    assert (copy.failed, copy.finished_at) == (False, None)

    enter(service)
    copy.update()
    assert copy.failed  # the storage is off
    target.mkdir()
    copy.update()
    assert not copy.failed and copy.finished_at
    [file] = target.iterdir()
    enter(service)
    copy.update()
    assert [file] == list(target.iterdir())
    with closing(sqlite3.connect(file)) as connection:
        assert connection.execute("SELECT count(*) FROM change").fetchone()[0] == 2
    assert not (service / "changes-copy.db").exists()

    file.unlink()
    copy.update()
    assert not list(target.iterdir())  # nothing new


def test_old_copies_are_removed(tmp_path: Path) -> None:
    service, target = tmp_path / "service", tmp_path / "copy"
    enter(service)
    target.mkdir()
    (target / "notes.txt").touch()
    for day in range(KEEP + 5):
        (target / f"changes-2001-{day // 28 + 1:02}-{day % 28 + 1:02}.db").touch()
    LogCopy(service, target).update()
    names = sorted(path.name for path in target.iterdir())
    assert names.pop() == "notes.txt"
    assert len(names) == KEEP
    assert names[0] == "changes-2001-01-07.db"


def test_the_service_copies_and_says_so(library: Library) -> None:
    run(library.config)
    target = library.folder / "copy"
    target.mkdir()
    enter(library.config.service_dir)
    config = replace(library.config, log_copy_dir=target)
    with closing(accounts.open_accounts(config.service_dir)) as connection:
        if "ben" not in accounts.list_users(connection):
            accounts.add_user(connection, "ben", PASSWORD)
    with TestClient(create_app(config), headers=GUARD) as client:
        sign_in(client, "ben")
        for _ in range(100):
            state = client.get("/api/overview").json()["logCopy"]
            if state["at"]:
                break
            time.sleep(0.05)
        assert state["at"] and not state["failed"]
    assert len(list(target.iterdir())) == 1


def test_the_copy_must_not_lie_among_the_photos(tmp_path: Path) -> None:
    raw = {
        "storage": {"library": "library", "service": "service", "log_copy": "photos/copy"},
        "areas": [{"id": "a", "name": "A", "path": "photos", "members": ["anna"]}],
    }
    with pytest.raises(ConfigError, match="log_copy"):
        parse_config(raw, tmp_path)


def test_restore_after_the_index_was_lost(library: Library, tmp_path: Path) -> None:
    config = library.config
    folder = library.photos / "gemeinsam" / "2001"
    folder.mkdir()
    for name, color in (("a", "red"), ("copy", "red"), ("b", "blue"), ("gone", "green")):
        Image.new("RGB", (60, 40), color).save(folder / f"{name}.png")
    run(config)
    with closing(accounts.open_accounts(config.service_dir)) as connection:
        accounts.add_user(connection, "ben", PASSWORD)

    def photos(client: TestClient) -> dict[str, str]:
        rows = client.get("/api/search?q=2001&media=image").json()["photos"]
        rows += client.get("/api/search?unknown=date").json()["photos"]
        infos = {row[0]: client.get(f"/api/photos/{row[0]}/info").json() for row in rows}
        return {info["name"]: id for id, info in infos.items() if info["folder"] == "2001"}

    album = secrets.token_hex(16)
    with TestClient(create_app(config), headers=GUARD) as client:
        sign_in(client, "ben")
        before = photos(client)
        favorite = {"id": secrets.token_hex(16), "field": "favorite", "value": 1}
        ids = [before["copy.png"], before["b.png"], before["gone.png"]]
        body = {**favorite, "photos": ids}
        assert client.post("/api/changes/many", json=body).status_code == 204
        body = {"id": secrets.token_hex(16), "action": "create", "name": "Zoo", "photos": ids[:2]}
        assert client.post(f"/api/albums/{album}", json=body).status_code == 204
        body = {"id": secrets.token_hex(16), "photos": [before["b.png"]], "value": "2001-05"}
        assert client.post("/api/dates", json=body).status_code == 200
        body = {"id": secrets.token_hex(16), "photos": ids[1:2], "tag": "Oma", "present": True}
        assert client.post("/api/tags", json=body).status_code == 200
        body = {"id": secrets.token_hex(16), "photos": ids[1:2], "name": "Opa"}
        assert client.post("/api/photographers", json=body).status_code == 204
    copy = tmp_path / "copy"
    copy.mkdir()
    LogCopy(config.service_dir, copy).update()
    [file] = copy.iterdir()

    shutil.rmtree(config.library_dir)
    (config.service_dir / "changes.db").unlink()
    (folder / "gone.png").unlink()
    (folder / "b.png").rename(folder / "moved.png")
    with pytest.raises(RestoreError, match="no index"):
        restore(config, file)
    run(config)
    enter(config.service_dir)  # is kept in another file
    assert restore(config, file) == (3, 1)
    assert len(list(config.service_dir.glob("changes-replaced-*.db"))) == 1
    assert not (config.service_dir / "restore").exists()

    with TestClient(create_app(config), headers=GUARD) as client:
        sign_in(client, "ben")
        after = photos(client)
        assert set(after.values()).isdisjoint(before.values())
        wanted = {after["copy.png"], after["moved.png"]}
        assert set(client.get("/api/edits").json()) == wanted
        found = client.get(f"/api/search?album={album}").json()["photos"]
        assert {photo[0] for photo in found} == wanted
        [dated] = client.get("/api/years/2001").json()["photos"]
        assert dated[0] == after["moved.png"]
        [taken] = client.get("/api/search?by=Opa").json()["photos"]
        assert taken[0] == after["moved.png"]
        [tagged] = client.get("/api/search?tag=Oma").json()["photos"]
        assert tagged[0] == after["moved.png"]


def test_a_broken_copy_changes_nothing(library: Library, tmp_path: Path) -> None:
    run(library.config)
    enter(library.config.service_dir)
    current = library.config.service_dir / "changes.db"
    before = current.read_bytes()
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"not a database" * 100)
    for file in (broken, tmp_path / "missing.db"):
        with pytest.raises(RestoreError):
            restore(library.config, file)
    assert current.read_bytes() == before
