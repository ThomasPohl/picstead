import os
import time
from dataclasses import replace

import pytest

from picstead.config import Backup, ConfigError, parse_config
from picstead.nightly.run import run
from picstead.service import notifications
from picstead.service.backup import BackupWatch

from .conftest import Library, sign_in
from .test_people import open_app


def test_age_of_the_backup(library: Library) -> None:
    file = library.folder / "backup-ok"
    watch = BackupWatch(Backup(file, days=2))
    assert watch.state() is None
    watch.look()
    assert watch.state() == {"at": None, "late": True}
    file.touch()
    watch.look()
    state = watch.state()
    assert state and state["at"] and not state["late"]
    old = time.time() - 3 * 86_400
    os.utime(file, (old, old))
    watch.look()
    assert (watch.state() or {})["late"]


def test_app_shows_it(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    run(library.config)
    file = library.folder / "backup-ok"
    file.touch()
    with open_app(replace(library.config, backup=Backup(file))) as client:
        sign_in(client, "anna")
        deadline = time.monotonic() + 5
        while not (found := client.get("/api/overview").json())["backup"]:
            assert time.monotonic() < deadline
        assert not found["backup"]["late"]
        assert not found["runLate"]
        monkeypatch.setattr(notifications, "RUN_LATE", -1)
        assert client.get("/api/overview").json()["runLate"]


def test_settings(library: Library) -> None:
    raw = {
        "storage": {"library": "a", "service": "b"},
        "areas": [{"id": "a", "name": "A", "path": "c", "members": []}],
    }
    assert parse_config(raw, library.folder).backup is None
    found = parse_config({**raw, "backup": {"file": "ok"}}, library.folder).backup
    assert found == Backup(library.folder / "ok", 8)
    with pytest.raises(ConfigError):
        parse_config({**raw, "backup": {"file": "ok", "days": 0}}, library.folder)
