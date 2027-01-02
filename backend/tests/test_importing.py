"""Copying photos from an export. The export never changes, and nothing is overwritten."""

import json
import os
import random
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from picstead.config import ConfigError, Imports, parse_config
from picstead.library import DATABASE
from picstead.nightly import import_check, importing, moving, scan, takeout
from picstead.nightly.analyzer import Facts
from picstead.nightly.moving import NotNowError
from picstead.nightly.run import run
from picstead.run_status import IMPORT_REQUESTS
from picstead.service import accounts

from .conftest import PASSWORD, Library, sign_in
from .test_import_preview import save
from .test_moving import HERE, Trial
from .test_people import open_app

NAME = "google"
ALBUM, YEAR = "Takeout/Google Fotos/Zoo", "Takeout/Google Fotos/Photos from 2001"
NOON = "2001:02:03 12:00:00"


class ImportTrial(Trial):
    @property
    def export(self) -> Path:
        assert self.library.config.imports
        return self.library.config.imports.folder / HERE / NAME

    def found(self) -> dict[str, Any]:
        found: dict[str, Any] = self.client.get("/api/imports").json()
        return found

    def results(self) -> dict[str, int]:
        [export] = self.found()["exports"]
        return {name: one["files"] for name, one in export["results"].items()}

    def confirm(self, status: int = 204, **body: Any) -> str:
        id = random.randbytes(16).hex()
        known = {(one["area"], one["name"]): one["digest"] for one in self.found()["exports"]}
        body = {"id": id, "area": HERE, "export": NAME, "digest": known.get((HERE, NAME)), **body}
        answer = self.client.post("/api/imports", json=body)
        assert answer.status_code == status, answer.text
        return id

    def result(self) -> dict[str, Any]:
        found: dict[str, Any] = self.found()["requests"][0]
        return found

    def imported(self) -> set[str]:
        inbox = self.folder / "Import" / NAME
        return {path.relative_to(inbox).as_posix() for path in inbox.rglob("*") if path.is_file()}

    def query(self, sql: str) -> list[tuple[Any, ...]]:
        database = self.library.config.library_dir / DATABASE
        with closing(sqlite3.connect(database)) as connection:
            return connection.execute(sql).fetchall()


@pytest.fixture
def trial(library: Library, tmp_path: Path) -> Iterator[ImportTrial]:
    folder = library.photos / HERE
    shutil.rmtree(folder)
    save(folder / "2001" / "medium.jpg", (1000, 750))
    settings = library.folder / "settings"
    settings.mkdir(exist_ok=True)
    library.config = replace(
        library.config,
        settings_dir=settings,
        imports=Imports(tmp_path / "import", frozenset({HERE})),
        faces=None,
        contents=None,
    )
    connection = accounts.open_accounts(library.config.service_dir)
    for name in ("anna", "ben"):
        accounts.add_user(connection, name, PASSWORD)
    connection.close()
    with open_app(library.config) as client:
        found = ImportTrial(library, client)
        export = found.export
        save(export / YEAR / "new.jpg", (1600, 1200), "2001:02:03 13:00:00")
        (export / ALBUM).mkdir(parents=True)
        shutil.copy2(export / YEAR / "new.jpg", export / ALBUM / "new.jpg")
        save(export / YEAR / "new-small.jpg", (800, 600), "2001:02:03 13:00:00")
        shutil.copy2(folder / "2001" / "medium.jpg", export / YEAR / "known.jpg")
        save(export / YEAR / "small.jpg", (800, 600), NOON)
        (export / YEAR / "broken.jpg").write_bytes(b"nothing")
        found.run()
        sign_in(client, "ben")
        yield found


def state_of(folder: Path) -> dict[str, tuple[int, bytes]]:
    return {
        path.relative_to(folder).as_posix(): (path.stat().st_mtime_ns, path.read_bytes())
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_only_new_photos_and_only_after_a_confirmation(trial: ImportTrial) -> None:
    before, export = trial.files(), state_of(trial.export)
    assert trial.results() == {
        "new": 1,
        "repeated": 2,
        "known": 1,
        "version": 1,
        "unreadable": 1,
    }
    trial.run()
    assert trial.files() == before
    assert trial.client.get("/api/cleanup").json()["imports"] == 1
    trial.confirm()
    assert trial.result()["finished"] is None
    assert trial.client.get("/api/cleanup").json()["imports"] == 0
    trial.confirm(409)  # one is waiting already
    trial.run()
    # The album counts more than the folder of the year.
    assert trial.imported() == {"Zoo/new.jpg"}
    copy = trial.folder / "Import" / NAME / "Zoo" / "new.jpg"
    assert copy.read_bytes() == (trial.export / ALBUM / "new.jpg").read_bytes()
    assert copy.stat().st_mtime_ns == (trial.export / ALBUM / "new.jpg").stat().st_mtime_ns
    assert state_of(trial.export) == export
    assert trial.result()["copied"] == 1 and trial.result()["finished"]
    assert f"Import/{NAME}/Zoo/new.jpg" in trial.numbers()
    assert trial.query("SELECT DISTINCT state FROM import_file WHERE request NOT NULL") == [
        ("done",)
    ]
    assert trial.results()["imported"] == 1 and "new" not in trial.results()
    # The album of the cloud keeps its folder.
    assert trial.client.get("/api/sorting").json()["stays"]["named"] == 1
    trial.confirm(409)  # Nothing is left.
    trial.run()
    assert trial.imported() == {"Zoo/new.jpg"}


def test_larger_versions(trial: ImportTrial) -> None:
    save(trial.export / YEAR / "large.jpg", (2000, 1500), NOON)
    trial.run()
    found = trial.results()
    # The small one is now a repetition of the large one in the export.
    assert found["better"] == 1
    number = trial.numbers()["2001/medium.jpg"]
    body = {"id": random.randbytes(16).hex(), "photo": number, "field": "trash", "value": 1}
    answer = trial.client.post("/api/changes", json={**body, "last_copy": True})
    assert answer.status_code == 204
    assert trial.results()["deleted"] == 1 and "better" not in trial.results()
    trial.confirm()
    trial.run()
    assert trial.imported() == {"Zoo/new.jpg"}
    assert trial.result()["problems"] == {"trashed": 1}


def test_photos_deleted_for_good(trial: ImportTrial) -> None:
    database = trial.library.config.library_dir / DATABASE
    with closing(sqlite3.connect(database)) as connection, connection:
        sha = connection.execute("SELECT sha256 FROM file WHERE area = ?", (HERE,)).fetchone()
        connection.execute(
            """INSERT INTO deleted_look SELECT area, sha256, look, width, height, taken_at
            FROM file WHERE area = ?""",
            (HERE,),
        )
        connection.execute(
            "INSERT INTO trash_request (id, area, finished_at) VALUES ('1', ?, 'x')", (HERE,)
        )
        connection.execute(
            "INSERT INTO trash_file VALUES ('1', 0, 'p', 'x.jpg', ?, 'done', NULL)", sha
        )
    (trial.folder / "2001" / "medium.jpg").unlink()
    save(trial.folder / "other.jpg", (300, 200), "1999:01:01 10:00:00")
    run(trial.library.config, accept_missing=True)
    # Exactly the same file, and a smaller version of it
    assert trial.results()["deleted"] == 2
    assert trial.results()["new"] == 1


def test_names_that_are_taken(trial: ImportTrial) -> None:
    other = trial.folder / "Import" / NAME / "Zoo" / "new.jpg"
    save(other, (320, 240), "1990:01:01 10:00:00")
    content = other.read_bytes()
    trial.confirm()
    trial.run()
    assert other.read_bytes() == content
    assert trial.imported() == {"Zoo/new.jpg", "Zoo/new_2.jpg"}


def test_different_photos_with_the_same_name(trial: ImportTrial) -> None:
    others = ("Takeout/Google Fotos/Fotos von 2001", "Takeout 2/Google Fotos/Photos from 2001")
    for number, folder in enumerate(others):
        save(trial.export / folder / "same.jpg", (300 + number * 50, 500), f"200{number}:05:05 1")
    save(trial.export / others[0] / "SAME.JPG", (700, 500), "2009:05:05 1")
    trial.run()
    trial.confirm()
    trial.run()
    assert trial.result()["problems"] == {}
    originals = [path for path in trial.export.rglob("*") if path.name.lower() == "same.jpg"]
    copies = {
        (trial.folder / "Import" / NAME / path).read_bytes()
        for path in trial.imported() - {"Zoo/new.jpg"}
    }
    assert copies == {path.read_bytes() for path in originals}


def test_files_that_cannot_be_read(trial: ImportTrial, monkeypatch: pytest.MonkeyPatch) -> None:
    save(trial.export / "bad.jpg", (320, 240))
    (trial.export / "scan.tif").write_bytes(b"II*")

    def fail(path: Path) -> str:
        if path.name == "bad.jpg":
            raise PermissionError(13, "Permission denied")
        return scan.fingerprint(path)

    with monkeypatch.context() as patch:
        patch.setattr(import_check, "fingerprint", fail)
        trial.run()
    [export] = trial.found()["exports"]
    assert export["results"]["unreadable"]["files"] == 2 and export["digest"]
    assert export["unknown"] == {".tif": 1}
    trial.run()
    assert trial.results()["version"] == 2


def test_an_interrupted_import_goes_on(trial: ImportTrial, monkeypatch: pytest.MonkeyPatch) -> None:
    for number in range(3):
        save(
            trial.export / YEAR / f"{number}.jpg", (300 + 10 * number, 500), f"200{number}:05:05 1"
        )
    trial.run()
    assert trial.results()["new"] == 4
    trial.confirm()
    rename = moving.rename
    done = 0

    def fail(old: Path, new: Path) -> None:
        nonlocal done
        done += 1
        rename(old, new)
        if done == 2:
            raise KeyboardInterrupt  # The file is there, but the database does not know it.

    monkeypatch.setattr(importing, "rename", fail)
    with pytest.raises(KeyboardInterrupt):
        trial.run()
    assert len(trial.imported()) == 2
    monkeypatch.setattr(importing, "rename", rename)
    trial.run()
    assert trial.imported() == {"Zoo/new.jpg", "2001/0.jpg", "2001/1.jpg", "2001/2.jpg"}
    assert trial.result()["copied"] == 4


def test_a_bad_copy_never_gets_its_name(
    trial: ImportTrial, monkeypatch: pytest.MonkeyPatch
) -> None:
    trial.confirm()
    write = moving.write_copy

    def half(original: Path, part: Path, sha256: str) -> None:
        write(original, part, sha256)
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(importing, "write_copy", half)
    trial.run()
    assert trial.result()["blocked"] == "unreachable"
    assert not (trial.folder / "Import").exists()
    monkeypatch.setattr(importing, "write_copy", write)
    file = trial.export / ALBUM / "new.jpg"
    time = file.stat().st_mtime_ns
    file.write_bytes(bytes(reversed(file.read_bytes())))  # the same size and time
    os.utime(file, ns=(time, time))
    trial.run()
    assert trial.imported() == set()
    assert trial.result()["problems"] == {"changed": 1}


def test_full_disk(trial: ImportTrial, monkeypatch: pytest.MonkeyPatch) -> None:
    trial.confirm()
    monkeypatch.setattr(moving, "_FREE_SPACE", 1 << 62)
    trial.run()
    assert trial.result()["blocked"] == "full"
    assert trial.imported() == set()


def test_withdrawn(trial: ImportTrial) -> None:
    id = trial.confirm()
    assert trial.client.delete(f"/api/imports/{id}").status_code == 204
    trial.run()
    assert trial.imported() == set() and trial.found()["requests"] == []
    trial.confirm()
    settings = trial.library.config.settings_dir
    assert settings
    # Blocked first, so that the run knows the request, and withdrawn after that
    allowed = trial.library.config
    trial.library.config = replace(allowed, imports=None)
    trial.run()
    assert trial.query("SELECT blocked FROM import_request WHERE finished_at IS NULL") == [
        ("locked",)
    ]
    (settings / IMPORT_REQUESTS).write_text('{"requests": []}')
    trial.library.config = allowed
    trial.run()
    assert trial.imported() == set()
    assert trial.result()["problems"] == {"withdrawn": 1}


def test_requests_are_not_trusted(trial: ImportTrial) -> None:
    assert trial.library.config.settings_dir
    file = trial.library.config.settings_dir / IMPORT_REQUESTS
    digest = trial.found()["exports"][0]["digest"]
    requests = [
        {"id": "1", "area": HERE, "export": NAME, "digest": "other"},
        {"id": "2", "area": HERE, "export": "../..", "digest": ""},
        {"id": "3", "area": HERE},
        {"id": "4", "area": "private-anna", "export": NAME, "digest": digest},
    ]
    file.write_text(json.dumps({"requests": requests}))
    trial.run()
    assert trial.imported() == set()
    assert trial.query("SELECT DISTINCT problems FROM import_request") == [('{"outdated": 1}',)]


def test_who_may_import(trial: ImportTrial) -> None:
    trial.confirm(409, digest="other")
    trial.confirm(404, area="private-anna")
    assert trial.client.get("/api/overview").json()["imports"] is True
    id = trial.confirm()
    config = replace(
        trial.library.config,
        areas=tuple(
            replace(area, members=frozenset({"ben"})) if area.id == HERE else area
            for area in trial.library.config.areas
        ),
    )
    with open_app(replace(config, imports=None)) as client:
        sign_in(client, "ben")
        body = {"id": "a" * 32, "area": HERE, "export": NAME, "digest": "x"}
        assert client.post("/api/imports", json=body).status_code == 403
    with open_app(config) as client:
        sign_in(client, "anna")
        assert client.get("/api/imports").json() == {"areas": [], "exports": [], "requests": []}
        assert client.delete(f"/api/imports/{id}").status_code == 404
        assert client.get("/api/overview").json()["imports"] is False


def test_an_export_that_is_gone(trial: ImportTrial) -> None:
    shutil.rmtree(trial.export)
    trial.run()
    assert trial.found()["exports"] == []


def test_not_finished_with_reading(trial: ImportTrial) -> None:
    save(trial.export / "late.jpg", (320, 240))
    (trial.export / "takeout-002.zip").write_bytes(b"PK")
    run(trial.library.config, max_minutes=0)
    [export] = trial.found()["exports"]
    assert (export["total"], export["checked"], export["packed"]) == (7, 6, 1)
    assert export["digest"] == "" and export["results"] == {}


def test_what_google_knows(trial: ImportTrial) -> None:
    plain = trial.export / YEAR / "scan.png"
    shutil.copy(trial.export / YEAR / "new.jpg", plain)
    from PIL import Image

    Image.effect_noise((300, 200), 90).save(plain)
    moment = datetime(1987, 6, 5, 12, 0)
    sidecar = {
        "title": "scan.png",
        "photoTakenTime": {"timestamp": str(int(moment.timestamp()))},
        "geoData": {"latitude": 50.94, "longitude": 6.96},
    }
    plain.with_name("scan.png.supplemental-metadata.json").write_text(json.dumps(sidecar))
    trial.run()
    trial.confirm()
    trial.run()
    path = f"Import/{NAME}/2001/scan.png"
    [row] = trial.query(f"SELECT taken_at, taken_source, latitude FROM file WHERE path = '{path}'")
    assert row == ("1987-06-05T12:00:00", "export", 50.94)
    trial.run()
    info = trial.client.get(f"/api/photos/{trial.numbers()[path]}/info").json()
    assert ["taken_at", "export"] in [[one["field"], one["source"]] for one in info["claims"]]


@pytest.mark.parametrize(
    ("photo", "sidecar"),
    [
        ("IMG_1.jpg", "IMG_1.jpg.json"),
        ("IMG_1.jpg", "IMG_1.jpg.supplemental-metadata.json"),
        ("IMG_1.jpg", "IMG_1.jpg.supplemental-me.json"),
        ("IMG_1(2).jpg", "IMG_1.jpg(2).json"),
        ("IMG_1(2).jpg", "IMG_1.jpg.supplemental-metadata(2).json"),
        ("IMG_1-bearbeitet.jpg", "IMG_1.jpg.json"),
        ("IMG_1.MP4", "IMG_1.HEIC.supplemental-metadata.json"),
        ("a" * 47 + ".jpg", "a" * 46 + ".json"),
    ],
)
def test_names_of_sidecars(tmp_path: Path, photo: str, sidecar: str) -> None:
    for name in (sidecar, "IMG_12.jpg.json", "IMG_1.jpg(3).json", "metadata.json"):
        content = {"photoTakenTime": {"timestamp": "1000000000" if name == sidecar else "5"}}
        (tmp_path / name).write_text(json.dumps(content))
    found = takeout.Sidecars(tmp_path).find(photo)
    assert found and found.taken_at and found.taken_at.startswith("2001-09-09")
    assert takeout.Sidecars(tmp_path).find("IMG_2.jpg") is None


def test_broken_sidecars(tmp_path: Path) -> None:
    for text in ("", "[]", '{"photoTakenTime": {"timestamp": "x"}}', '{"geoData": 1}', "[" * 99999):
        (tmp_path / "a.json").write_text(text)
        assert takeout.read(tmp_path / "a.json") is None


def test_configuration(tmp_path: Path) -> None:
    raw: dict[str, Any] = {
        "storage": {"library": "library", "service": "service", "settings": "settings"},
        "areas": [{"id": "test", "name": "Test", "path": "photos", "members": ["anna"]}],
    }
    assert parse_config({**raw, "import": {"folder": "x"}}, tmp_path).imports is None
    for wrong in ({"areas": ["test"]}, {"areas": ["test"], "folder": "photos/import"}):
        with pytest.raises(ConfigError):
            parse_config({**raw, "import": wrong}, tmp_path)
    found = parse_config({**raw, "import": {"areas": ["test"], "folder": "x"}}, tmp_path)
    assert found.imports == Imports(tmp_path / "x", frozenset({"test"}))


def test_live_photos_stay_together(trial: ImportTrial, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("picstead.nightly.videos.available", lambda: True)
    monkeypatch.setattr("picstead.nightly.videos.duration", lambda *_: 2.5)
    monkeypatch.setattr("picstead.nightly.videos.analyze", lambda *_: Facts(duration=2.5))
    monkeypatch.setattr("picstead.nightly.videos.tags", lambda *_: [])
    monkeypatch.setattr("picstead.nightly.videos.convert_all", lambda *_: None)
    for name in ("known", "new"):
        (trial.export / YEAR / f"{name}.mp4").write_bytes(name.encode())
    trial.run()
    assert trial.results()["companion"] == 1 and trial.results()["new"] == 2
    trial.confirm()
    trial.run()
    # Of the same picture, that in the album is copied. The video goes there as well.
    assert trial.imported() == {"Zoo/new.jpg", "Zoo/new.mp4"}


def test_not_now(trial: ImportTrial) -> None:
    trial.confirm()
    hidden = trial.export.with_name(".away")
    trial.export.rename(hidden)
    trial.run()
    assert trial.result()["blocked"] == "unreachable"
    hidden.rename(trial.export)
    trial.run()
    assert trial.imported() == {"Zoo/new.jpg"}
    assert NotNowError("full").reason == "full"


def test_albums_of_the_cloud() -> None:
    for path, folders in {
        "Takeout/Google Fotos/Zoo/a.jpg": ("Zoo",),
        "Takeout 2/Google Photos/Photos from 2019/a.jpg": ("2019",),
        "iCloud Photos Part 1 of 3/Photos/a.jpg": (),
        "2019/Zoo/a.jpg": ("2019", "Zoo"),
    }.items():
        assert takeout.album_folders(path) == folders
