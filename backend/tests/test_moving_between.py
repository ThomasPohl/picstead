"""Files of photos that belong to another area by now follow them there."""

import errno
import os
import random
import shutil
from collections.abc import Iterator
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from picstead.nightly import moving
from picstead.nightly.run import run
from picstead.service.restore import restore

from .conftest import sign_in
from .test_area_changes import move as move_photos
from .test_area_changes import undo as undo_area
from .test_moving import HERE, ONE, Trial
from .test_moving import trial as trial
from .test_people import open_app

THERE = "private-anna"
TARGET = "2020/2020-05/IMG_1.jpg"


class Between:
    def __init__(self, trial: Trial) -> None:
        self.trial = trial
        self.client = trial.client
        self.here = trial.folder
        self.there = trial.library.photos / THERE

    def run(self) -> None:
        run(self.trial.library.config)

    def files(self) -> dict[str, str]:
        return {
            f"{folder.name}/{path.relative_to(folder).as_posix()}": sha256(
                path.read_bytes()
            ).hexdigest()
            for folder in (self.here, self.there)
            for path in folder.rglob("*")
            if path.is_file()
        }

    def confirm(self, status: int = 204, **body: Any) -> str:
        id = random.randbytes(16).hex()
        found = self.trial.plan()["between"]
        digest = found[0]["digest"] if found else ""
        body = {"id": id, "area": HERE, "to": THERE, "digest": digest, **body}
        answer = self.client.post("/api/sorting", json=body)
        assert answer.status_code == status, answer.text
        return id

    def area(self, photo: str) -> str | None:
        found = self.client.get("/api/search", params={"area": THERE}).json()["photos"]
        if photo in {row[0] for row in found}:
            return THERE
        found = self.client.get("/api/search", params={"area": HERE}).json()["photos"]
        return HERE if photo in {row[0] for row in found} else None


@pytest.fixture
def between(trial: Trial) -> Iterator[Between]:
    library = trial.library
    shutil.rmtree(library.photos / THERE)
    (library.photos / THERE).mkdir()
    library.config = replace(library.config, sorting=frozenset({HERE, THERE}))
    with open_app(library.config) as client:
        sign_in(client, "anna")
        trial.client = client
        found = Between(trial)
        # Nothing is left of the folder that was private before.
        run(library.config, accept_missing=True)
        yield found


@pytest.fixture(params=["same drive", "other drive"])
def drives(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    if request.param == "other drive":
        separate(monkeypatch)
    return str(request.param)


def separate(monkeypatch: pytest.MonkeyPatch) -> None:
    rename = moving.rename

    def strict(old: Path, new: Path) -> None:
        if (THERE in old.parts) != (THERE in new.parts):
            raise OSError(errno.EXDEV, "other drive")
        rename(old, new)

    monkeypatch.setattr(moving, "rename", strict)


def test_files_follow_and_come_back(between: Between, drives: str) -> None:
    before = between.files()
    one = between.trial.numbers()[ONE]
    stamp = (between.here / ONE).stat().st_mtime_ns
    assert between.trial.plan()["between"] == []
    favorite = {"id": "f" * 32, "photo": one, "field": "favorite", "value": 1}
    assert between.client.post("/api/changes", json=favorite).status_code == 204
    moved, _ = move_photos(between.client, [one], THERE)
    [way] = between.trial.plan()["between"]
    assert (way["area"], way["to"], way["photos"]) == (HERE, THERE, 1)

    request = between.confirm()
    assert between.files() == before
    between.run()
    after = {**before, f"{THERE}/{TARGET}": before[f"{HERE}/{ONE}"]}
    del after[f"{HERE}/{ONE}"]
    assert between.files() == after
    assert (between.there / TARGET).stat().st_mtime_ns == stamp
    # The number stays, and with it everything entered by hand.
    assert ONE not in between.trial.numbers()
    assert between.area(one) == THERE
    assert one in between.client.get("/api/edits").json()
    assert between.client.get(f"/api/photos/{one}/original").status_code == 200
    latest = between.trial.latest()
    assert (latest["area"], latest["to"], latest["moved"]) == (HERE, THERE, 1)
    assert between.trial.plan()["between"] == []

    between.trial.undo(request)
    between.run()
    assert between.files() == before
    assert not (between.there / "2020").exists()
    # Only the file went back. Nobody else may see the photo because of that.
    assert between.area(one) == THERE
    assert between.trial.numbers()[ONE] == one
    assert undo_area(between.client, moved) == 1
    assert between.area(one) == HERE


def test_taking_back_the_area_after_the_file_has_moved(between: Between) -> None:
    one = between.trial.numbers()[ONE]
    moved, _ = move_photos(between.client, [one], THERE)
    between.confirm()
    between.run()
    assert undo_area(between.client, moved) == 1
    assert between.area(one) == HERE
    [way] = between.trial.plan()["between"]
    assert (way["area"], way["to"]) == (THERE, HERE)


def test_going_back_never_shows_a_photo_to_others(between: Between) -> None:
    one = between.trial.numbers()[ONE]
    move_photos(between.client, [one], THERE)
    request = between.confirm()
    between.run()
    # There and back again, so that nothing by hand says where it belongs.
    move_photos(between.client, [one], HERE)
    move_photos(between.client, [one], THERE)
    between.trial.undo(request)
    between.run()
    assert (between.here / ONE).exists()
    assert between.area(one) == THERE


def test_only_with_both_areas(between: Between) -> None:
    one = between.trial.numbers()[ONE]
    move_photos(between.client, [one], THERE)
    before = between.files()
    config = between.trial.library.config
    with open_app(replace(config, sorting=frozenset({HERE}))) as client:
        sign_in(client, "anna")
        assert client.get("/api/sorting").json()["between"] == []
        body = {"id": "1" * 32, "area": HERE, "to": THERE, "digest": ""}
        assert client.post("/api/sorting", json=body).status_code == 403
    request = between.confirm()
    sign_in(between.client, "ben")
    plan = between.trial.plan()
    assert plan["between"] == plan["requests"] == []
    between.confirm(404)
    assert between.client.delete(f"/api/sorting/{request}").status_code == 404
    run(replace(config, sorting=frozenset({HERE})))
    assert between.files() == before
    sign_in(between.client, "anna")
    assert between.trial.latest()["blocked"] == "locked"
    # One request at a time, because they could be about the same names.
    between.trial.confirm(409)


def test_nothing_is_overwritten(between: Between, drives: str) -> None:
    one = between.trial.numbers()[ONE]
    move_photos(between.client, [one], THERE)
    between.confirm()
    (between.there / TARGET).parent.mkdir(parents=True)
    (between.there / TARGET).write_bytes(b"other")
    before = between.files()
    between.run()
    assert between.files() == before
    assert between.trial.latest()["problems"] == {"taken": 1}


def test_a_full_or_damaged_drive(between: Between, monkeypatch: pytest.MonkeyPatch) -> None:
    separate(monkeypatch)
    one = between.trial.numbers()[ONE]
    move_photos(between.client, [one], THERE)
    between.confirm()
    before = between.files()
    with monkeypatch.context() as patch:
        patch.setattr(moving, "_FREE_SPACE", 1 << 62)
        between.run()
    assert between.files() == before
    assert between.trial.latest()["blocked"] == "full"
    with monkeypatch.context() as patch:
        patch.setattr(moving, "fingerprint", lambda _: "other")
        between.run()
    assert between.files() == before
    assert between.trial.latest()["problems"] == {"other": 1}


@pytest.mark.skipif(os.name == "nt", reason="replaces a method of paths")
@pytest.mark.parametrize("step", ["copying", "copied", "removed first", "removed all"])
def test_power_failure(between: Between, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    """Two files that belong together are on their way to another drive."""
    separate(monkeypatch)
    numbers = between.trial.numbers()
    one, two = numbers[ONE], numbers["DCIM/IMG_2.jpg"]
    before = between.files()
    move_photos(between.client, [one, two], THERE)
    between.confirm()
    unlink, write = Path.unlink, moving.write_copy
    removed = 0

    def stop_writing(original: Path, part: Path, sha256: str) -> None:
        if original.name == "IMG_2.jpg":
            part.write_bytes(b"half")
            raise KeyboardInterrupt
        write(original, part, sha256)

    def stop_removing(path: Path, missing_ok: bool = False) -> None:
        nonlocal removed
        if path.parent.name != "DCIM":
            unlink(path, missing_ok=missing_ok)
            return
        if step == "copied" or (step == "removed first" and removed):
            raise KeyboardInterrupt
        unlink(path)
        removed += 1
        if removed == 2:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        # As if it was a Live Photo
        patch.setattr(moving, "groupby", lambda rows, key: [(None, list(rows))])
        if step == "copying":
            patch.setattr(moving, "write_copy", stop_writing)
        else:
            patch.setattr(Path, "unlink", stop_removing)
        with pytest.raises(KeyboardInterrupt):
            between.run()
    assert set(between.files().values()) >= set(before.values())
    with monkeypatch.context() as patch:
        patch.setattr(moving, "groupby", lambda rows, key: [(None, list(rows))])
        between.run()
    after = between.files()
    assert sorted(after.values()) == sorted(before.values())
    assert after[f"{THERE}/{TARGET}"] == before[f"{HERE}/{ONE}"]
    assert between.area(one) == between.area(two) == THERE
    assert between.trial.latest()["moved"] == 2
    assert not list(between.there.rglob(".picstead*"))


def test_originals_that_cannot_be_removed(
    between: Between, monkeypatch: pytest.MonkeyPatch
) -> None:
    separate(monkeypatch)
    one = between.trial.numbers()[ONE]
    move_photos(between.client, [one], THERE)
    between.confirm()
    before = between.files()
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path.parent.name == "DCIM":
            raise PermissionError(errno.EACCES, "read-only")
        unlink(path, missing_ok=missing_ok)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse)
        between.run()
    # No photo is there twice.
    assert between.files() == before
    assert between.trial.latest()["blocked"] == "read-only"
    between.run()
    assert between.trial.latest()["moved"] == 1


def test_restored_entries_find_the_new_area(between: Between, tmp_path: Path) -> None:
    config = between.trial.library.config
    one = between.trial.numbers()[ONE]
    favorite = {"id": "f" * 32, "photo": one, "field": "favorite", "value": 1}
    assert between.client.post("/api/changes", json=favorite).status_code == 204
    move_photos(between.client, [one], THERE)
    between.confirm()
    between.run()
    shutil.rmtree(config.library_dir)
    config.library_dir.mkdir()
    run(config)
    copy = tmp_path / "copy.db"
    shutil.copy(config.service_dir / "changes.db", copy)
    for ending in ("-wal", "-shm"):
        if (old := config.service_dir / f"changes.db{ending}").exists():
            shutil.copy(old, tmp_path / f"copy.db{ending}")
    assert restore(config, copy) == (1, 0)
    with open_app(config) as client:
        sign_in(client, "anna")
        assert len(client.get("/api/edits").json()) == 1
