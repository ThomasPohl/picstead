import io
import random

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.library import open_library
from picstead.nightly import versions
from picstead.nightly.run import run
from picstead.nightly.versions import same_picture

from .conftest import Library, sign_in
from .test_review import scene


def tile(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.resize((320, 320), Image.Resampling.LANCZOS).save(buffer, "JPEG", quality=80)
    return buffer.getvalue()


def test_only_the_same_picture_counts() -> None:
    photo = scene()
    small = io.BytesIO()
    photo.resize((800, 600)).save(small, "JPEG", quality=40)
    assert same_picture(tile(photo), tile(Image.open(small)))
    # The next shot of a series: the camera moved a little.
    assert not same_picture(tile(photo), tile(photo.crop((8, 0, 1600, 1194))))
    # Somebody moved.
    moved = photo.copy()
    moved.paste(photo.crop((100, 100, 250, 250)), (700, 500))
    assert not same_picture(tile(photo), tile(moved))
    # Nothing can be told from an empty picture.
    empty = tile(Image.new("RGB", (400, 400), "white"))
    assert not same_picture(empty, empty)


def save(library: Library, name: str, size: tuple[int, int], taken: str = "") -> None:
    path = library.photos / "gemeinsam" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    if taken:
        exif.get_ifd(0x8769)[0x9003] = taken
    scene().resize(size).save(path, quality=70, exif=exif)


def change(client: TestClient, photo: str, field: str) -> int:
    body = {"id": random.randbytes(16).hex(), "photo": photo, "field": field, "value": 1}
    return client.post("/api/changes", json=body).status_code


def groups(client: TestClient) -> list[list[dict[str, object]]]:
    answer = client.get("/api/cleanup").json()["versions"]
    assert answer["total"] == len(answer["groups"])
    ours = [group for group in answer["groups"] if group[0]["folder"].startswith("2001")]
    return [list(group) for group in ours]


def test_the_best_version_comes_first(client: TestClient, library: Library) -> None:
    day = "2001:02:03 12:00:00"
    save(library, "2001/20010203_Test/small.jpg", (800, 600))
    save(library, "2001/large.jpg", (1600, 1200), day)
    save(library, "2001/medium.jpg", (1200, 900), day)
    save(library, "2001/later.jpg", (1400, 1050), "2001:02:03 12:00:01")
    save(library, "2001/wide.jpg", (1600, 1000))
    private = library.photos / "privat-anna" / "private.jpg"
    scene().resize((1000, 750)).save(private)
    run(library.config)
    sign_in(client, "anna")

    [group] = groups(client)
    assert group[0]["name"] == "large.jpg"
    assert {photo["name"] for photo in group[1:]} == {"medium.jpg", "small.jpg"}
    assert (group[0]["width"], group[0]["height"]) == (1600, 1200)

    ids = [str(photo["id"]) for photo in group]
    # Somebody wants to keep one more. It is never suggested again.
    assert change(client, ids[1], "distinct") == 204
    assert [photo["id"] for photo in groups(client)[0]] == [ids[0], ids[2]]
    assert change(client, ids[2], "trash") == 204
    assert groups(client) == []
    run(library.config)
    assert groups(client) == []
    # One version always stays visible.
    assert change(client, ids[1], "trash") == 204
    assert change(client, ids[0], "trash") == 409


def test_results_are_kept(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    save(library, "2001/a.jpg", (1600, 1200))
    save(library, "2001/b.jpg", (800, 600))

    def rows() -> int:
        connection = open_library(library.config.library_dir)
        count = connection.execute(
            "SELECT count(*) FROM version JOIN photo ON photo.id = photo WHERE path LIKE '2001/%'"
        ).fetchone()[0]
        connection.close()
        return int(count)

    with monkeypatch.context() as patch:
        patch.setattr(versions, "_MOST_SECONDS", 0)
        run(library.config)
    assert rows() == 0  # no time left, the next night continues
    run(library.config)
    assert rows() == 2
    with monkeypatch.context() as patch:
        patch.setattr(versions, "same_shrunk", None)  # would fail
        run(library.config)
    assert rows() == 2
    (library.photos / "gemeinsam" / "2001" / "b.jpg").unlink()
    run(library.config)
    assert rows() == 0
