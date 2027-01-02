"""Deleting files for good. No mistake here can be made up for."""

import errno
import json
import os
import random
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from picstead.config import ConfigError, parse_config
from picstead.library import DATABASE
from picstead.nightly import emptying, live, scan
from picstead.nightly.identity import Known, match
from picstead.nightly.run import run
from picstead.run_status import TRASH_REQUESTS
from picstead.service import accounts, changes, restore

from .conftest import PASSWORD, Library, sign_in
from .test_moving import HERE, Trial
from .test_people import open_app
from .test_sorting import save

A, B, C, COPY = "DCIM/a.jpg", "DCIM/b.jpg", "DCIM/c.jpg", "Kopie/a.jpg"


class TrashTrial(Trial):
    def mark(self, *paths: str, value: int = 1, days: int = 31) -> None:
        """Puts photos into the trash some days ago, or takes them out today"""
        numbers = self.numbers()
        for path in paths:
            id = random.randbytes(16).hex()
            body = {"id": id, "photo": numbers[path], "field": "trash", "value": value}
            answer = self.client.post("/api/changes", json={**body, "last_copy": True})
            assert answer.status_code == 204, answer.text
            if value:
                self.change_log(
                    "UPDATE change SET made_at = ? WHERE id = ?",
                    ((datetime.now(UTC) - timedelta(days=days)).isoformat(), id),
                )

    def change_log(self, sql: str, values: tuple[Any, ...]) -> None:
        database = self.library.config.service_dir / changes.DATABASE
        with closing(sqlite3.connect(database)) as log, log:
            log.execute(sql, values)

    def trash(self) -> dict[str, Any]:
        found: dict[str, Any] = self.client.get("/api/trash").json()
        return found

    def empty(self, status: int = 204, **body: Any) -> str:
        id = random.randbytes(16).hex()
        known = self.trash()["open"].get(HERE, {"digest": ""})
        body = {"id": id, "area": HERE, "digest": known["digest"], **body}
        answer = self.client.post("/api/trash", json=body)
        assert answer.status_code == status, answer.text
        return id

    def result(self) -> dict[str, Any]:
        found: dict[str, Any] = self.trash()["requests"][0]
        return found

    @property
    def requests(self) -> Path:
        assert self.library.config.settings_dir
        return self.library.config.settings_dir / TRASH_REQUESTS


@pytest.fixture
def trial(library: Library) -> Iterator[TrashTrial]:
    folder = library.photos / HERE
    shutil.rmtree(folder)
    save(folder / A, "2020:05:06 10:00:00")
    save(folder / B, "2020:05:07 10:00:00")
    save(folder / C, "2021:06:07 10:00:00")
    (folder / "Kopie").mkdir()
    shutil.copy2(folder / A, folder / COPY)
    settings = library.folder / "settings"
    settings.mkdir(exist_ok=True)
    library.config = replace(
        library.config, settings_dir=settings, trash=frozenset({HERE}), faces=None, contents=None
    )
    connection = accounts.open_accounts(library.config.service_dir)
    for name in ("anna", "ben"):
        accounts.add_user(connection, name, PASSWORD)
    connection.close()
    with open_app(library.config) as client:
        found = TrashTrial(library, client)
        found.run()
        sign_in(client, "ben")
        yield found


def test_only_what_was_confirmed(trial: TrashTrial) -> None:
    before = trial.files()
    trial.mark(A, B)
    trial.mark(C, days=29)
    known = trial.trash()["open"][HERE]
    assert (known["photos"], known["later"], known["last"]) == (2, 1, 1)
    assert known["size"] == sum((trial.folder / path).stat().st_size for path in (A, B))
    trial.run()
    assert trial.files() == before  # Nobody has confirmed anything.
    trial.empty()
    assert trial.files() == before
    assert trial.result()["finished"] is None
    trial.run()
    assert trial.files() == {path: before[path] for path in (C, COPY)}
    result = trial.result()
    assert (result["deleted"], result["problems"], result["blocked"]) == (2, {}, None)
    assert trial.trash()["open"][HERE]["photos"] == 0
    assert trial.client.get("/api/cleanup").json()["trash"]["total"] == 1
    trial.empty(409)
    # The same request is never carried out twice.
    (trial.folder / B).write_bytes(b"something new")
    trial.run()
    assert B in trial.files()


def test_what_is_confirmed_must_be_what_was_shown(trial: TrashTrial) -> None:
    trial.empty(409)
    trial.mark(A)
    seen = trial.trash()["open"][HERE]["digest"]
    trial.mark(B)
    trial.empty(409, digest=seen)
    trial.empty(204)
    trial.empty(409)  # The first one still waits.


def test_photos_taken_out_in_time(trial: TrashTrial) -> None:
    before = trial.files()
    trial.mark(A, B)
    trial.empty()
    trial.mark(B, value=0)
    trial.run()
    assert trial.files() == {path: before[path] for path in (B, C, COPY)}
    # Back in the trash, its 30 days start again.
    trial.mark(B, days=0)
    assert trial.trash()["open"][HERE]["later"] == 1


def test_photos_taken_out_during_a_run(trial: TrashTrial, monkeypatch: pytest.MonkeyPatch) -> None:
    trial.mark(A)
    trial.mark(B, days=40)
    trial.empty()
    original = scan.fingerprint

    def decide(path: Path) -> str:
        if path.name == "b.jpg":
            trial.mark(A, value=0)
        return original(path)

    monkeypatch.setattr(emptying, "fingerprint", decide)
    trial.run()
    assert A in trial.files() and B not in trial.files()
    assert trial.result()["problems"] == {"withdrawn": 1}


def test_a_photo_only_leaves_the_trash_if_the_run_hears_of_it(
    trial: TrashTrial, monkeypatch: pytest.MonkeyPatch
) -> None:
    trial.mark(A)
    trial.empty()

    def fail(*_: Any, **__: Any) -> None:
        raise OSError(errno.ENOSPC, "full")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_text", fail)
        with pytest.raises(OSError, match="full"):
            trial.mark(A, value=0)
    assert trial.client.get("/api/cleanup").json()["trash"]["total"] == 1


def test_withdrawn(trial: TrashTrial) -> None:
    before = trial.files()
    trial.mark(A)
    request = trial.empty()
    assert trial.client.delete(f"/api/trash/{request}").status_code == 204
    assert trial.trash()["requests"] == []
    trial.run()
    assert trial.files() == before


def test_changed_files_stay(trial: TrashTrial) -> None:
    trial.mark(A, B, C)
    trial.empty()
    with (trial.folder / A).open("ab") as file:
        file.write(b"edited")
    # Another content that looks the same from outside
    path = trial.folder / B
    info = path.stat()
    path.write_bytes(b"x" * info.st_size)
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    (trial.folder / C).rename(trial.folder / "c.jpg")
    before = trial.files()
    trial.run()
    assert trial.files() == before
    assert trial.result()["problems"] == {"changed": 2, "gone": 1}


@pytest.mark.parametrize("step", ["before", "after"])
def test_power_failure(trial: TrashTrial, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    trial.mark(A, B)
    trial.empty()
    unlink = Path.unlink

    def stop(path: Path, **how: Any) -> None:
        if path.suffix == ".jpg":
            if step == "after":
                unlink(path, **how)
            raise KeyboardInterrupt
        unlink(path, **how)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", stop)
        with pytest.raises(KeyboardInterrupt):
            trial.run()
    assert len(trial.files()) == (4 if step == "before" else 3)
    trial.run()
    assert trial.files().keys() == {C, COPY}
    assert (trial.result()["deleted"], trial.result()["problems"]) == (2, {})


def test_live_photos(trial: TrashTrial, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both files go. If one of them has changed, both stay."""
    numbers = trial.numbers()

    def join(connection: sqlite3.Connection) -> None:
        connection.execute("DELETE FROM live")
        connection.execute("INSERT INTO live VALUES (?, ?)", (numbers[A], numbers[B]))

    monkeypatch.setattr(live, "join", join)
    trial.run()
    trial.mark(A)
    assert trial.trash()["open"][HERE]["photos"] == 1
    trial.empty()
    assert trial.result()["files"] == 2
    original = (trial.folder / B).read_bytes()
    (trial.folder / B).write_bytes(b"edited")
    trial.run()
    assert {A, B} <= trial.files().keys()
    assert trial.result()["problems"] == {"changed": 2}
    (trial.folder / B).write_bytes(original)
    trial.run()
    trial.empty()
    trial.run()
    assert trial.files().keys() == {C, COPY}


def test_without_the_right_to_write(trial: TrashTrial, monkeypatch: pytest.MonkeyPatch) -> None:
    before = trial.files()
    trial.mark(A)
    trial.empty()
    unlink = Path.unlink

    def refuse(path: Path, **how: Any) -> None:
        if path.suffix == ".jpg":
            raise OSError(errno.EROFS, "read-only")
        unlink(path, **how)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse)
        trial.run()
    assert trial.files() == before
    assert (trial.result()["blocked"], trial.result()["finished"]) == ("read-only", None)
    trial.run()
    assert trial.result()["deleted"] == 1


def test_locked_areas(trial: TrashTrial) -> None:
    before = trial.files()
    trial.mark(A)
    request = trial.empty()
    # Sorting does not allow deleting.
    locked = replace(trial.library.config, trash=frozenset(), sorting=frozenset({HERE}))
    run(locked)
    assert trial.files() == before
    assert trial.result()["blocked"] == "locked"
    with open_app(locked) as client:
        sign_in(client, "ben")
        assert client.get("/api/trash").json()["open"] == {}
        body = {"id": "a" * 32, "area": HERE, "digest": ""}
        assert client.post("/api/trash", json=body).status_code == 403
        assert client.delete(f"/api/trash/{request}").status_code == 204
    run(locked)
    run(trial.library.config)
    assert trial.files() == before


def test_only_members(trial: TrashTrial) -> None:
    both = replace(trial.library.config, trash=frozenset({HERE, "private-anna"}))
    with open_app(both) as client:
        sign_in(client, "anna")
        assert client.get("/api/trash").json()["open"].keys() == {HERE, "private-anna"}
        sign_in(client, "ben")
        assert client.get("/api/trash").json()["open"].keys() == {HERE}
        body = {"id": "a" * 32, "area": "private-anna", "digest": ""}
        assert client.post("/api/trash", json=body).status_code == 404
        assert client.delete("/api/trash/unknown").status_code == 404


def test_requests_are_not_trusted(trial: TrashTrial, tmp_path: Path) -> None:
    """Whoever takes over the service still cannot delete what they like."""
    before = trial.files()
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"precious")
    trial.mark(A)
    trial.empty()
    request = json.loads(trial.requests.read_text(encoding="utf-8"))["requests"][0]
    [file] = request["files"]
    early = datetime.now(UTC).isoformat()
    files = [
        {**file, "trashed_at": early},
        {**file, "photo": "another"},
        {**file, "sha256": "0" * 64},
        *({**file, "path": path} for path in ("../outside.jpg", str(outside), "", "DCIM", B)),
    ]
    requests = [{**request, "id": str(n), "files": [file]} for n, file in enumerate(files)]
    requests += [{"id": "damaged", "area": HERE, "files": [{}]}]
    trial.requests.write_text(json.dumps({"requests": requests}), encoding="utf-8")
    trial.run()
    for text in ("", "[]", '{"requests": 5}', '{"requests": [[]]}'):
        trial.requests.write_text(text, encoding="utf-8")
        trial.run()
    assert trial.files() == before
    assert outside.exists()


@pytest.mark.skipif(os.name == "nt", reason="needs a right that few accounts have")
def test_links_do_not_lead_out(trial: TrashTrial, tmp_path: Path) -> None:
    trial.mark(A)
    trial.empty()
    outside = tmp_path / "outside"
    (trial.folder / "DCIM").rename(outside)
    (trial.folder / "DCIM").symlink_to(outside, target_is_directory=True)
    trial.run()
    assert (outside / "a.jpg").exists()


def test_files_from_a_backup_are_safe(trial: TrashTrial, tmp_path: Path) -> None:
    content = (trial.folder / B).read_bytes()
    info = (trial.folder / B).stat()
    trial.mark(B)
    trial.empty()
    trial.run()

    def bring_back() -> None:
        (trial.folder / B).write_bytes(content)
        os.utime(trial.folder / B, ns=(info.st_atime_ns, info.st_mtime_ns))

    bring_back()
    trial.run()
    # It is in the trash as before, but nobody deletes it by accident.
    assert trial.client.get("/api/cleanup").json()["trash"]["total"] == 1
    assert trial.trash()["open"][HERE]["photos"] == 0
    trial.mark(B, value=0)
    assert trial.client.get("/api/cleanup").json()["trash"]["total"] == 0

    # Even if the index is lost, the old request does nothing.
    requests = trial.requests.read_text(encoding="utf-8")
    assert "b.jpg" in requests
    for file in trial.library.config.library_dir.glob(f"{DATABASE}*"):
        file.unlink()
    trial.run()
    trial.run()
    assert B in trial.files()


def test_old_requests_end_with_a_restored_log(trial: TrashTrial, tmp_path: Path) -> None:
    trial.mark(A)
    trial.empty()
    copy = tmp_path / "copy.db"
    database = trial.library.config.service_dir / changes.DATABASE
    with closing(sqlite3.connect(database)) as log, closing(sqlite3.connect(copy)) as target:
        log.backup(target)
    restore.restore(trial.library.config, copy)
    assert trial.trash()["requests"] == []


def test_present_photos_keep_their_numbers() -> None:
    """A moved file does not take over the number of a deleted copy, which is in the trash."""
    deleted = Known("1", "x/a.jpg", "s", missing=True)
    moved = Known("2", "y/b.jpg", "s", missing=False)
    assert match([deleted, moved], {"z/a.jpg": "s"}).moved == [(moved, "z/a.jpg")]


def test_many_deleted_photos_are_no_disconnected_folder(trial: TrashTrial) -> None:
    for number in range(25):
        save(trial.folder / "viele" / f"{number}.jpg", f"2019:05:06 10:00:{number:02}")
    trial.run()
    trial.mark(*(f"viele/{number}.jpg" for number in range(25)))
    trial.empty()
    trial.run()
    assert trial.files().keys() == {A, B, C, COPY}
    assert trial.client.get("/api/overview").json()["run"]["state"] == "ok"


def test_settings(library: Library) -> None:
    raw = {
        "storage": {"library": "a", "service": "b", "settings": "s"},
        "areas": [{"id": "a", "name": "A", "path": "c", "members": []}],
    }
    assert parse_config(raw, library.folder).trash == frozenset()
    found = parse_config({**raw, "trash": {"areas": ["a"]}}, library.folder)
    assert found.trash == {"a"}
    assert not found.sorting
    with pytest.raises(ConfigError, match=r"trash\.areas"):
        parse_config({**raw, "trash": {"areas": "a"}}, library.folder)
    raw["storage"] = {"library": "a", "service": "b"}
    with pytest.raises(ConfigError, match=r"trash\.areas"):
        parse_config({**raw, "trash": {"areas": ["a"]}}, library.folder)
