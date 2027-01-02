"""Sorting photos into folders. These tests matter most, because real photos are at stake."""

import errno
import json
import os
import random
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead.config import ConfigError, load_config, parse_config
from picstead.library import DATABASE
from picstead.nightly import moving
from picstead.nightly.run import run
from picstead.run_status import SORT_REQUESTS
from picstead.service import accounts

from .conftest import PASSWORD, Library, sign_in
from .test_people import open_app
from .test_sorting import save

HERE = "gemeinsam"
ONE = "DCIM/IMG_1.jpg"
ONE_SORTED = "2020/2020-05/IMG_1.jpg"


class Trial:
    def __init__(self, library: Library, client: TestClient) -> None:
        self.library = library
        self.client = client
        self.folder = library.photos / HERE

    def run(self) -> None:
        run(self.library.config)

    def files(self) -> dict[str, str]:
        """Path and contents of everything in the area"""
        return {
            path.relative_to(self.folder).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in self.folder.rglob("*")
            if path.is_file()
        }

    def plan(self) -> dict[str, Any]:
        found: dict[str, Any] = self.client.get("/api/sorting").json()
        return found

    def confirm(self, status: int = 204, **body: Any) -> str:
        id = random.randbytes(16).hex()
        known = self.plan()["open"].get(HERE, {"digest": ""})
        body = {"id": id, "area": HERE, "digest": known["digest"], **body}
        answer = self.client.post("/api/sorting", json=body)
        assert answer.status_code == status, answer.text
        return id

    def undo(self, request: str, status: int = 204) -> str:
        id = random.randbytes(16).hex()
        answer = self.client.post(f"/api/sorting/{request}/undo", json={"id": id})
        assert answer.status_code == status, answer.text
        return id

    def latest(self) -> dict[str, Any]:
        found: dict[str, Any] = self.plan()["requests"][0]
        return found

    def numbers(self) -> dict[str, str]:
        with closing(sqlite3.connect(self.library.config.library_dir / DATABASE)) as connection:
            rows = connection.execute(
                "SELECT path, id FROM photo WHERE area = ? AND missing_since IS NULL", (HERE,)
            )
            return dict(rows.fetchall())


@pytest.fixture
def trial(library: Library) -> Iterator[Trial]:
    shutil.rmtree(library.photos / HERE)
    folder = library.photos / HERE
    save(folder / ONE, "2020:05:06 10:00:00")
    save(folder / "DCIM" / "IMG_2.jpg", "2020:05:07 10:00:00")
    save(folder / "DCIM" / "IMG_3.jpg", "2021:06:07 10:00:00")
    save(folder / "Scans" / "alt.jpg")
    (folder / "DCIM" / "notes.txt").write_text("stays")
    settings = library.folder / "settings"
    settings.mkdir(exist_ok=True)
    library.config = replace(
        library.config, settings_dir=settings, sorting=frozenset({HERE}), faces=None, contents=None
    )
    connection = accounts.open_accounts(library.config.service_dir)
    for name in ("anna", "ben"):
        accounts.add_user(connection, name, PASSWORD)
    connection.close()
    with open_app(library.config) as client:
        found = Trial(library, client)
        found.run()
        sign_in(client, "ben")
        yield found


def test_sorting_and_taking_it_back(trial: Trial) -> None:
    before, numbers = trial.files(), trial.numbers()
    times = {path.name: path.stat().st_mtime_ns for path in trial.folder.rglob("IMG*")}
    assert trial.plan()["open"][HERE]["photos"] == 3
    request = trial.confirm()
    # Nothing happens before the run.
    assert trial.files() == before
    assert trial.latest()["finished"] is None
    trial.run()
    assert trial.files() == {
        ONE_SORTED: before[ONE],
        "2020/2020-05/IMG_2.jpg": before["DCIM/IMG_2.jpg"],
        "2021/2021-06/IMG_3.jpg": before["DCIM/IMG_3.jpg"],
        "Scans/alt.jpg": before["Scans/alt.jpg"],
        "DCIM/notes.txt": before["DCIM/notes.txt"],
    }
    assert times == {path.name: path.stat().st_mtime_ns for path in trial.folder.rglob("IMG*")}
    # Favorites and albums hang on the number.
    assert trial.numbers()[ONE_SORTED] == numbers[ONE]
    result = trial.latest()
    assert (result["moved"], result["problems"], result["canUndo"]) == (3, {}, True)
    assert trial.plan()["photos"] == 0

    trial.undo(request)
    trial.undo(request, 409)
    assert trial.latest()["action"] == "undo"
    trial.run()
    assert trial.files() == before
    assert trial.numbers() == numbers
    # The folders made for it are gone as well.
    assert not (trial.folder / "2020").exists()
    assert not trial.plan()["requests"][1]["canUndo"]


def test_known_files_are_not_read_again(trial: Trial, monkeypatch: pytest.MonkeyPatch) -> None:
    trial.confirm()

    def fail(*_: Any) -> str:
        raise AssertionError("read again")

    monkeypatch.setattr("picstead.nightly.run.fingerprint", fail)
    trial.run()
    assert trial.latest()["moved"] == 3


def test_moved_photos_open_before_the_run_ends(
    trial: Trial, monkeypatch: pytest.MonkeyPatch
) -> None:
    photo = trial.numbers()[ONE]
    trial.confirm()

    def stop(*_: Any) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr("picstead.nightly.run.list_area", stop)
        with pytest.raises(KeyboardInterrupt):
            trial.run()
    assert ONE_SORTED in trial.files()
    assert trial.client.get(f"/api/photos/{photo}/file").status_code == 200
    assert trial.latest()["moved"] == 3


def test_only_chosen_folders(trial: Trial) -> None:
    trial.confirm(skip=["2020/2020-05"])
    trial.run()
    assert ONE in trial.files()
    assert "2021/2021-06/IMG_3.jpg" in trial.files()
    trial.confirm(409, skip=["2020/2020-05"])


def test_released_folders_and_back(trial: Trial) -> None:
    save(trial.folder / "Handy Anna" / "IMG_6.jpg", "2022:02:03 10:00:00")
    trial.run()
    before = trial.files()
    (number,) = [entry["id"] for entry in trial.plan()["named"]]
    shown = trial.client.get(f"/api/sorting?release={number}").json()["open"][HERE]["digest"]
    trial.confirm(409, digest=shown)  # Without the folder it is another preview.
    request = trial.confirm(digest=shown, release=[number])
    trial.run()
    assert "2022/2022-02/IMG_6.jpg" in trial.files()
    assert trial.plan()["named"] == []
    trial.undo(request)
    trial.run()
    assert trial.files() == before


def test_what_is_confirmed_must_be_what_was_shown(trial: Trial) -> None:
    trial.confirm(409, digest="old")
    trial.confirm(204)
    trial.confirm(409)  # The first one still waits.


def test_withdrawn_in_time(trial: Trial) -> None:
    before = trial.files()
    request = trial.confirm()
    assert trial.client.delete(f"/api/sorting/{request}").status_code == 204
    assert trial.plan()["requests"] == []
    trial.run()
    assert trial.files() == before


def test_nothing_is_ever_overwritten(trial: Trial) -> None:
    trial.confirm()
    other = trial.folder / ONE_SORTED
    other.parent.mkdir(parents=True)
    other.write_bytes(b"somebody else was faster")
    before = trial.files()
    trial.run()
    after = trial.files()
    assert after[ONE] == before[ONE]
    assert after[ONE_SORTED] == before[ONE_SORTED]
    assert sorted(after.values()) == sorted(before.values())
    assert trial.latest()["problems"] == {"taken": 1}


def test_changed_and_missing_files_stay(trial: Trial) -> None:
    trial.confirm()
    with (trial.folder / ONE).open("ab") as file:
        file.write(b"edited")
    (trial.folder / "DCIM" / "IMG_2.jpg").rename(trial.folder / "Scans" / "IMG_2.jpg")
    before = trial.files()
    trial.run()
    after = trial.files()
    assert sorted(after.values()) == sorted(before.values())
    assert ONE in after and "Scans/IMG_2.jpg" in after
    assert trial.latest()["problems"] == {"changed": 1, "gone": 1}


@pytest.mark.parametrize("step", ["before", "after"])
def test_power_failure(trial: Trial, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    """Right before or after the second file was renamed"""
    before = trial.files()
    trial.confirm()
    rename = moving.rename
    calls = 0

    def stop(old: Path, new: Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 2 and step == "before":
            raise KeyboardInterrupt
        rename(old, new)
        if calls == 2:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(moving, "rename", stop)
        with pytest.raises(KeyboardInterrupt):
            trial.run()
    assert sorted(trial.files().values()) == sorted(before.values())
    trial.run()
    after = trial.files()
    assert sorted(after.values()) == sorted(before.values())
    assert after["2020/2020-05/IMG_2.jpg"] == before["DCIM/IMG_2.jpg"]
    assert trial.latest()["moved"] == 3
    assert len(trial.numbers()) == 4


def test_withdrawn_after_a_power_failure(trial: Trial, monkeypatch: pytest.MonkeyPatch) -> None:
    before = trial.files()
    request = trial.confirm()
    rename = moving.rename

    def stop(old: Path, new: Path) -> None:
        rename(old, new)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(moving, "rename", stop)
        with pytest.raises(KeyboardInterrupt):
            trial.run()
    assert trial.client.delete(f"/api/sorting/{request}").status_code == 204
    trial.run()
    after = trial.files()
    assert sorted(after.values()) == sorted(before.values())
    assert trial.numbers().keys() == {path for path in after if path.endswith(".jpg")}


def test_live_photos_stay_together(trial: Trial, monkeypatch: pytest.MonkeyPatch) -> None:
    """If the second file cannot move, the first one goes back."""
    before = trial.files()
    trial.confirm()
    file = trial.library.config.settings_dir
    assert file
    requests = json.loads((file / SORT_REQUESTS).read_text(encoding="utf-8"))
    moves = requests["requests"][0]["moves"]
    moves[1]["photo"] = moves[0]["photo"]
    (file / SORT_REQUESTS).write_text(json.dumps(requests), encoding="utf-8")
    target = trial.folder / moves[1]["new_path"]
    target.parent.mkdir(parents=True)
    target.write_bytes(b"other")
    trial.run()
    after = trial.files()
    assert after[moves[0]["path"]] == before[moves[0]["path"]]
    assert after[moves[1]["path"]] == before[moves[1]["path"]]
    assert trial.latest()["problems"] == {"taken": 2}
    # A folder that was made in vain is gone.
    made = (trial.folder / moves[0]["new_path"]).parent
    assert made == target.parent or not made.exists()


def test_without_the_right_to_write(trial: Trial, monkeypatch: pytest.MonkeyPatch) -> None:
    before = trial.files()
    trial.confirm()

    def refuse(old: Path, new: Path) -> None:
        raise OSError(errno.EROFS, "read-only")

    with monkeypatch.context() as patch:
        patch.setattr(moving, "rename", refuse)
        trial.run()
    assert trial.files() == before
    result = trial.latest()
    assert (result["blocked"], result["finished"]) == ("read-only", None)
    # It works as soon as the folder is writable.
    trial.run()
    assert trial.latest()["moved"] == 3


def test_locked_areas(trial: Trial) -> None:
    before = trial.files()
    request = trial.confirm()
    locked = replace(trial.library.config, sorting=frozenset())
    run(locked)
    assert trial.files() == before
    assert trial.latest()["blocked"] == "locked"
    with open_app(locked) as client:
        sign_in(client, "ben")
        assert client.get("/api/sorting").json()["open"] == {}
        body = {"id": "a" * 32, "area": HERE, "digest": ""}
        assert client.post("/api/sorting", json=body).status_code == 403
        assert client.delete(f"/api/sorting/{request}").status_code == 204
    run(locked)
    assert trial.files() == before


def test_only_members(trial: Trial) -> None:
    private = replace(trial.library.config, sorting=frozenset({HERE, "privat-anna"}))
    with open_app(private) as client:
        sign_in(client, "anna")
        digest = client.get("/api/sorting").json()["open"]["privat-anna"]["digest"]
        sign_in(client, "ben")
        plan = client.get("/api/sorting").json()
        assert plan["open"].keys() == {HERE}
        body = {"id": "a" * 32, "area": "privat-anna", "digest": digest}
        assert client.post("/api/sorting", json=body).status_code == 404
        assert client.delete("/api/sorting/unknown").status_code == 404


@pytest.mark.parametrize(
    "target", ["../outside.jpg", "/tmp/x.jpg", "a/../../x.jpg", "a\\x.jpg", ""]
)
def test_paths_are_not_trusted(trial: Trial, target: str) -> None:
    before = trial.files()
    trial.confirm()
    folder = trial.library.config.settings_dir
    assert folder
    requests = json.loads((folder / SORT_REQUESTS).read_text(encoding="utf-8"))
    for move in requests["requests"][0]["moves"]:
        move["new_path"] = target
    (folder / SORT_REQUESTS).write_text(json.dumps(requests), encoding="utf-8")
    trial.run()
    assert trial.files() == before
    assert trial.latest()["problems"] == {"invalid": 3}


@pytest.mark.skipif(os.name == "nt", reason="needs a right that few accounts have")
def test_links_do_not_lead_out(trial: Trial, tmp_path: Path) -> None:
    before = trial.files()
    trial.confirm()
    outside = tmp_path / "outside"
    outside.mkdir()
    (trial.folder / "2020").symlink_to(outside, target_is_directory=True)
    trial.run()
    assert list(outside.iterdir()) == []
    assert trial.files()[ONE] == before[ONE]


def test_damaged_requests(trial: Trial) -> None:
    before = trial.files()
    folder = trial.library.config.settings_dir
    assert folder
    for text in ("", "[]", '{"requests": [{"id": "a", "area": "gemeinsam", "moves": [{}]}]}'):
        (folder / SORT_REQUESTS).write_text(text, encoding="utf-8")
        trial.run()
    assert trial.files() == before


def test_rename_never_replaces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old, new = tmp_path / "a", tmp_path / "b"
    for _ in range(2):
        old.write_text("old")
        new.write_text("new")
        with pytest.raises(FileExistsError):
            moving.rename(old, new)
        assert (old.read_text(), new.read_text()) == ("old", "new")
        new.unlink()
        moving.rename(old, new)
        assert new.read_text() == "old" and not old.exists()
        # Once more as on systems without the function that does it in one step
        monkeypatch.setattr("ctypes.CDLL", lambda *_, **__: object())


def test_settings(library: Library) -> None:
    assert load_config(library.folder / "config.toml").sorting == frozenset()
    raw = {
        "storage": {"library": "a", "service": "b", "settings": "s"},
        "areas": [{"id": "a", "name": "A", "path": "c", "members": []}],
    }
    found = parse_config({**raw, "sorting": {"areas": ["a"]}}, library.folder)
    assert found.sorting == {"a"}
    for wrong in ({"areas": "a"}, {"areas": ["A b"]}):
        with pytest.raises(ConfigError):
            parse_config({**raw, "sorting": wrong}, library.folder)
    raw["storage"] = {"library": "a", "service": "b"}
    with pytest.raises(ConfigError):
        parse_config({**raw, "sorting": {"areas": ["a"]}}, library.folder)
