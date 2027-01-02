"""What people entered lies next to the photos and comes back from there."""

import json
import random
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead.areas import AreaStore
from picstead.cli import main
from picstead.config import Config, ConfigError, parse_config
from picstead.library import DATABASE
from picstead.nightly.run import run
from picstead.run_status import ENTRIES, ENTRIES_FILE
from picstead.service import accounts
from picstead.service.changes import open_changes
from picstead.service.entries import EntriesExport
from picstead.service.read_entries import read_entries
from picstead.service.restore import restore

from .conftest import PASSWORD, Library, sign_in
from .test_people import album as album
from .test_people import change, groups, open_app

HERE = "shared"
ALBUM = "ab" * 16


def new_id() -> str:
    return random.randbytes(16).hex()


class Trial:
    def __init__(self, library: Library) -> None:
        settings = library.folder / "settings"
        settings.mkdir(exist_ok=True)
        self.config = replace(library.config, settings_dir=settings, entries=frozenset({HERE}))
        self.root = library.photos / HERE
        self.folder = self.root / "Leute"
        self.file = self.folder / ENTRIES_FILE

    def app(self) -> TestClient:
        return open_app(self.config)

    def export(self) -> None:
        EntriesExport(self.config, AreaStore(self.config)).update()

    def write(self) -> None:
        self.export()
        run(self.config)

    def read(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self.file.read_text(encoding="utf-8"))["photos"]
        return found

    def numbers(self) -> dict[str, str]:
        with closing(sqlite3.connect(self.config.library_dir / DATABASE)) as connection:
            rows = connection.execute(
                "SELECT path, id FROM photo WHERE missing_since IS NULL AND area = ?", (HERE,)
            )
            return {Path(path).name: id for path, id in rows}

    def lose_everything(self) -> None:
        """Only the photos and what lies next to them are left."""
        assert self.config.settings_dir
        for folder in (
            self.config.library_dir,
            self.config.service_dir,
            self.config.settings_dir,
        ):
            shutil.rmtree(folder)
            folder.mkdir()


def add_ben(config: Config) -> None:
    with closing(accounts.open_accounts(config.service_dir)) as connection:
        accounts.add_user(connection, "ben", PASSWORD)


@pytest.fixture
def trial(album: Library) -> Iterator[Trial]:
    trial = Trial(album)
    add_ben(trial.config)
    yield trial


def enter_everything(trial: Trial) -> None:
    numbers = trial.numbers()
    one, two = numbers["a0.png"], numbers["a1.png"]
    with trial.app() as client:
        sign_in(client, "ben")

        def post(address: str, **body: Any) -> None:
            answer = client.post(address, json={"id": new_id(), **body})
            assert answer.status_code < 300, (address, answer.text)

        post("/api/changes", photo=one, field="favorite", value=1)
        post("/api/changes", photo=two, field="rotation", value=90)
        post("/api/tags", photos=[one, two], tag="Garten", present=True)
        post("/api/captions", photo=one, text="Äpfel\nim Korb")
        post("/api/photographers", photos=[one], name="Opa")
        post("/api/dates", photos=[two], value="1987-08")
        post(
            "/api/places",
            photos=[one],
            new={"name": "Hütte", "latitude": 47.5, "longitude": 11.1, "radius": 300},
        )
        post(f"/api/albums/{ALBUM}", action="create", name="Bestes", photos=[one, two])
        post("/api/meters", photo=two, entry={"kind": "water", "value": "12.5"})
        # Both groups have the same size, so their order is open.
        in_groups = [face for group in groups(client) for face in group["faces"]]
        red = {id for name, id in numbers.items() if name.startswith("a")}
        face = next(face for face in in_groups if face.split("-")[0] in red)
        change(client, faces=[face], whole=True, name="Erika")


def seen(trial: Trial) -> dict[str, Any]:
    with trial.app() as client:
        sign_in(client, "ben")
        names = {id: name for name, id in trial.numbers().items()}

        def search(query: str) -> set[str]:
            found = client.get(f"/api/search?{query}").json()["photos"]
            return {names[photo[0]] for photo in found}

        return {
            "edits": {names[id]: edit for id, edit in client.get("/api/edits").json().items()},
            "tag": search("tag=Garten"),
            "album": search(f"album={ALBUM}"),
            "by": search("by=Opa"),
            "person": search("person=Erika"),
            "text": search("q=Korb"),
            "place": search("q=Hütte"),
        }


def test_entries_survive_the_loss_of_everything_else(trial: Trial) -> None:
    photos = {path: path.read_bytes() for path in trial.root.rglob("*") if path.is_file()}
    enter_everything(trial)
    trial.write()
    found = trial.read()
    assert found["a0.png"]["description"] == "Äpfel\nim Korb"
    assert found["a0.png"]["place"]["name"] == "Hütte"
    assert found["a0.png"]["albums"] == [{"id": ALBUM, "name": "Bestes"}]
    assert found["a0.png"]["taken_by"] == "Opa"
    assert found["a0.png"]["marks"] == {"favorite": 1}
    assert found["a1.png"]["marks"] == {"rotation": 90}
    assert found["a1.png"]["taken"].startswith("1987-08")
    assert found["a1.png"]["tags"] == ["Garten"]
    assert found["a1.png"]["meter"]["value"] == "12.5"
    assert all(found[f"a{number}.png"]["people"] == ["Erika"] for number in range(4))
    # People can read it without Picstead.
    assert "Äpfel" in trial.file.read_text(encoding="utf-8")
    assert photos == {path: path.read_bytes() for path in photos}
    before = seen(trial)
    assert all(before.values())
    text = trial.file.read_text(encoding="utf-8")

    trial.lose_everything()
    run(trial.config)
    # Without the old entries, the last copy of them must stay.
    trial.write()
    assert trial.file.read_text(encoding="utf-8") == text

    report = read_entries(trial.config)
    assert (report.waiting, report.damaged) == (0, [])
    assert len(report.photos) >= 2
    run(trial.config)
    add_ben(trial.config)
    assert seen(trial) == before
    # Once more changes nothing.
    assert read_entries(trial.config).photos == set()
    trial.write()
    assert trial.file.read_text(encoding="utf-8") != text  # has the new origin
    assert trial.read() == found


def test_later_entries_win(trial: Trial) -> None:
    enter_everything(trial)
    trial.write()
    one = trial.numbers()["a0.png"]
    with trial.app() as client:
        sign_in(client, "ben")
        for address, body in (
            ("/api/captions", {"photo": one, "text": "Neu"}),
            ("/api/changes", {"photo": one, "field": "favorite", "value": 0}),
            ("/api/tags", {"photos": [one], "tag": "Garten", "present": False}),
        ):
            assert client.post(address, json={"id": new_id(), **body}).status_code < 300
    assert read_entries(trial.config).photos == set()
    trial.write()
    found = trial.read()["a0.png"]
    assert found["description"] == "Neu"
    assert "marks" not in found and "tags" not in found


def test_files_follow_the_photos(trial: Trial) -> None:
    one = trial.numbers()["once.png"]
    body = {"id": new_id(), "photo": one, "text": "Hallo"}
    with trial.app() as client:
        sign_in(client, "ben")
        assert client.post("/api/captions", json=body).status_code == 204
        trial.write()
        assert list(trial.read()) == ["once.png"]
        stamp = trial.file.stat().st_mtime_ns
        trial.write()
        assert trial.file.stat().st_mtime_ns == stamp  # not written again

        (trial.root / "Neu").mkdir()
        (trial.folder / "once.png").rename(trial.root / "Neu" / "x.png")
        run(trial.config)
        assert not trial.file.exists()
        moved = json.loads((trial.root / "Neu" / ENTRIES_FILE).read_text(encoding="utf-8"))
        assert moved["photos"]["x.png"]["description"] == "Hallo"

        client.post("/api/captions", json={**body, "id": new_id(), "text": ""})
        trial.write()
        assert not list(trial.root.rglob(ENTRIES_FILE))


def test_only_allowed_areas_and_own_files(trial: Trial, tmp_path: Path) -> None:
    enter_everything(trial)
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text("{}")
    trial.file.write_text("mine")
    trial.write()
    assert trial.file.read_text() == "mine"
    trial.file.unlink()
    try:
        trial.file.symlink_to(elsewhere)
    except OSError:
        pytest.skip("No links on this computer")
    run(trial.config)
    assert trial.file.is_symlink() and elsewhere.read_text() == "{}"
    trial.file.unlink()
    run(replace(trial.config, entries=frozenset()))
    assert not trial.file.exists()
    run(trial.config)
    assert trial.file.exists()


def test_private_photos_are_left_out(trial: Trial) -> None:
    """Whoever opens the folder on the storage must not read what belongs to another area."""
    enter_everything(trial)
    one = trial.numbers()["a0.png"]
    with closing(open_changes(trial.config.service_dir)) as store:
        store.execute("INSERT INTO photo_area (photo, area) VALUES (?, 'private-anna')", (one,))
        store.execute(
            """INSERT INTO area_change (id, made_at, user, photo, area, path, sha256, target)
            VALUES (?, '', 'anna', ?, 'shared', 'Leute/a0.png', '', 'private-anna')""",
            (new_id(), one),
        )
    trial.write()
    assert "a0.png" not in trial.read() and "a1.png" in trial.read()


def test_entries_of_a_lost_index_are_not_written(trial: Trial) -> None:
    enter_everything(trial)
    trial.write()
    text = trial.file.read_text(encoding="utf-8")
    settings = trial.config.settings_dir
    assert settings
    old = (settings / ENTRIES).read_text(encoding="utf-8")
    shutil.rmtree(trial.config.library_dir)
    run(trial.config)
    trial.write()
    assert (settings / ENTRIES).read_text(encoding="utf-8") == old
    assert trial.file.read_text(encoding="utf-8") == text


def test_a_restored_log_does_not_replace_newer_files(trial: Trial, tmp_path: Path) -> None:
    open_changes(trial.config.service_dir).close()
    one = trial.numbers()["a0.png"]
    with trial.app() as client:
        sign_in(client, "ben")
        post = {"id": new_id(), "photo": one, "text": "Alt"}
        assert client.post("/api/captions", json=post).status_code == 204
        copy = tmp_path / "copy.db"
        with (
            closing(sqlite3.connect(trial.config.service_dir / "changes.db")) as source,
            closing(sqlite3.connect(copy)) as target,
        ):
            source.backup(target)
        post = {"id": new_id(), "photo": trial.numbers()["once.png"], "text": "Später"}
        assert client.post("/api/captions", json=post).status_code == 204
    trial.write()
    restore(trial.config, copy)
    trial.write()
    assert trial.read()["once.png"]["description"] == "Später"
    assert len(read_entries(trial.config).photos) == 1
    trial.write()
    assert {"a0.png", "once.png"} <= set(trial.read())


@pytest.mark.parametrize(
    "change",
    [
        {"sha256": "x"},
        {"description": "x" * 2001},
        {"marks": {"rotation": 45}},
        {"marks": {"other": 1}},
        {"taken": "yesterday"},
        {"tags": [" "]},
        {"place": {"id": 1, "name": "x", "country": "", "latitude": 100, "longitude": 0}},
        {"meter": {"kind": "other"}},
        {"faces": [{"box": [1, 2, 3], "name": "x", "whole": False}]},
    ],
)
def test_damaged_files_are_left_out(
    trial: Trial, change: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    enter_everything(trial)
    trial.write()
    content = json.loads(trial.file.read_text(encoding="utf-8"))
    content["photos"]["a0.png"] |= change
    trial.file.write_text(json.dumps(content), encoding="utf-8")
    shutil.rmtree(trial.config.service_dir)
    trial.config.service_dir.mkdir()
    report = read_entries(trial.config)
    assert (report.photos, report.damaged) == (set(), [trial.file])


def test_photos_that_are_not_indexed_yet(trial: Trial) -> None:
    enter_everything(trial)
    trial.write()
    text = trial.file.read_text(encoding="utf-8")
    shutil.rmtree(trial.config.service_dir)
    trial.config.service_dir.mkdir()
    with closing(sqlite3.connect(trial.config.library_dir / DATABASE)) as connection:
        connection.execute("DELETE FROM photo WHERE path = 'Leute/a0.png'")
        connection.commit()
    for published in (trial.config.library_dir / "published").glob("library-*.db"):
        with closing(sqlite3.connect(published)) as connection:
            connection.execute("DELETE FROM photo WHERE path = 'Leute/a0.png'")
            connection.commit()
    assert read_entries(trial.config).waiting == 1
    # Until then, the files stay.
    trial.write()
    assert trial.file.read_text(encoding="utf-8") == text
    read_entries(trial.config)
    trial.write()
    assert trial.read()["a0.png"]["description"] == "Äpfel\nim Korb"


def test_settings(tmp_path: Path, library: Library) -> None:
    raw = {
        "storage": {"library": "a", "service": "b"},
        "areas": [{"id": "shared", "name": "x", "path": "c", "members": ["ben"]}],
        "entries": {"areas": ["shared"]},
    }
    with pytest.raises(ConfigError, match=r"storage\.settings"):
        parse_config(raw, tmp_path)
    raw["storage"] = {"library": "a", "service": "b", "settings": "d"}
    assert parse_config(raw, tmp_path).entries == {"shared"}
    assert main(["--config", str(tmp_path / "missing.toml"), "read-entries"]) == 1
