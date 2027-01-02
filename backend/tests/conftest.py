import json
import shutil
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead import testdata, towns
from picstead.config import Config, load_config
from picstead.library import DATABASE
from picstead.nightly import apart, places
from picstead.nightly.places import Gazetteer
from picstead.service import accounts, changes
from picstead.service.app import create_app

GUARD = {"X-Picstead": "1"}
PASSWORD = "correct horse"


@dataclass
class Library:
    folder: Path
    config: Config

    @property
    def photos(self) -> Path:
        return self.folder / "photos"

    def manifest(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = json.loads(
            (self.folder / "manifest.json").read_text(encoding="utf-8")
        )
        return entries


def connect_with_log(library: Path, service: Path) -> sqlite3.Connection:
    """The main database as the service sees a snapshot, for tests without a run."""
    connection = sqlite3.connect((library / DATABASE).as_uri(), uri=True)
    connection.row_factory = sqlite3.Row
    changes.attach(connection, service)
    return connection


@pytest.fixture(scope="session")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("testdata") / "library"
    testdata.create(folder, count=12, size=160)
    return folder


@pytest.fixture
def library(template: Path, tmp_path: Path) -> Library:
    """A private copy of the generated photos, so that tests may change files."""
    folder = tmp_path / "library"
    shutil.copytree(template, folder)
    return Library(folder, load_config(folder / "config.toml"))


@pytest.fixture(autouse=True)
def few_towns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Writing all towns takes some seconds."""

    def write(folder: Path) -> None:
        if towns.is_current(folder):
            return
        rows = [
            (1, "Köln", "Deutschland", None, "Cologne", 1_000_000, 50.94, 6.96),
            (2, "Neustadt", "Deutschland", "Köln", "Neustadt", 900, 50.6, 7.4),
            (3, "Neustadt", "Deutschland", "Hamburg", "Neustadt", 9000, 54.1, 10.8),
        ]
        names = [("Köln", 1), ("Cologne", 1), ("Neustadt", 2), ("Neustadt", 3)]
        towns.write(folder, rows, names)

    monkeypatch.setattr(places, "write_towns", write)


@lru_cache(maxsize=1)
def _shared_gazetteer() -> Gazetteer:
    return Gazetteer()


@pytest.fixture(autouse=True)
def one_gazetteer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Loading all towns takes more than a second, and looking them up changes nothing."""
    monkeypatch.setattr(places, "Gazetteer", _shared_gazetteer)


@pytest.fixture(autouse=True)
def quick_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    """Passwords are slow to check on purpose. test_accounts.py uses the real strength."""
    monkeypatch.setattr(accounts, "_COST", {"n": 2**4, "r": 8, "p": 1})


@pytest.fixture
def models_here(monkeypatch: pytest.MonkeyPatch) -> None:
    """Steps with models run in this process, so that tests can replace the model."""

    def call(step: apart.Step, config: Config, _: int, deadline: float | None) -> None:
        apart.work(step, config, deadline)

    monkeypatch.setattr(apart, "call", call)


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
