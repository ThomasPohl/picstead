import logging
import os
import sqlite3
from contextlib import closing

import pytest

from picstead.config import Config
from picstead.library import open_library
from picstead.nightly import apart
from picstead.previews import PreviewStore

from .conftest import Library


def crash(*_: object) -> None:
    os.abort()


def write(
    connection: sqlite3.Connection, config: Config, previews: PreviewStore, deadline: float | None
) -> None:
    connection.execute("INSERT INTO content_word VALUES ('Hund', ' hund')")


def test_a_crash_does_not_stop_the_run(library: Library, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        apart.call(crash, library.config, 1, None)
    assert "ended with code" in caplog.text


def test_results_arrive_in_the_library(library: Library) -> None:
    with closing(open_library(library.config.library_dir)) as connection:
        apart.call(write, library.config, 1, None)
        [row] = connection.execute("SELECT name FROM content_word")
    assert row["name"] == "Hund"
