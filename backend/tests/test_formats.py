"""Formats that arrive from messengers and the internet"""

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.library import DATABASE
from picstead.nightly.run import run

from .conftest import Library, sign_in


@pytest.mark.parametrize("ending", ["gif", "webp"])
def test_moving_pictures(library: Library, client: TestClient, ending: str) -> None:
    frames = [Image.effect_noise((300, 200), 90).convert("P") for _ in range(3)]
    name = f"bewegt.{ending}"
    file = library.photos / "gemeinsam" / name
    frames[0].save(file, save_all=True, append_images=frames[1:], transparency=0, duration=100)
    run(library.config)
    sign_in(client, "anna")
    with closing(sqlite3.connect(library.config.library_dir / DATABASE)) as connection:
        [(number, *size, error)] = connection.execute(
            """SELECT id, width, height, error FROM photo JOIN file USING (area, path)
            WHERE path = ?""",
            (name,),
        )
    assert (*size, error) == (300, 200, None)
    assert client.get(f"/api/photos/{number}/preview").headers["content-type"] == "image/jpeg"
    original = client.get(f"/api/photos/{number}/original")
    # Browsers play the original, so it must not change.
    assert original.headers["content-type"] == f"image/{ending}"
    assert original.content == file.read_bytes()
