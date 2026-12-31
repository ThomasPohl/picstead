import json
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from picstead import testdata
from picstead.config import Config, load_config
from picstead.library import DATABASE
from picstead.service import changes


@dataclass
class Library:
    folder: Path
    config: Config

    @property
    def photos(self) -> Path:
        return self.folder / "fotos"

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
