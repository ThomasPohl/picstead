import io
import random
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter

from picstead.library import open_library
from picstead.nightly import run as nightly
from picstead.nightly import stacks
from picstead.previews import PreviewStore

from .conftest import Library, sign_in


def picture(seed: int, shift: int = 0) -> bytes:
    """Random soft shapes. `shift` moves the camera."""
    rng = random.Random(seed)
    image = Image.new("RGB", (400, 400), (rng.randrange(256),) * 3)
    draw = ImageDraw.Draw(image)
    for _ in range(30):
        x, y, size = rng.randrange(-80, 400), rng.randrange(-80, 400), rng.randrange(40, 160)
        color = tuple(rng.randrange(256) for _ in range(3))
        draw.ellipse((x + shift, y, x + size + shift, y + size), fill=color)
    buffer = io.BytesIO()
    image.filter(ImageFilter.GaussianBlur(3)).crop((40, 40, 360, 360)).save(buffer, "JPEG")
    return buffer.getvalue()


def difference(first: bytes, second: bytes) -> int:
    return (int(stacks.look(first), 16) ^ int(stacks.look(second), 16)).bit_count()


def test_looks_tell_series_from_other_pictures() -> None:
    same = [difference(picture(seed), picture(seed, shift=6)) for seed in range(40)]
    other = [difference(picture(seed), picture(seed + 1000)) for seed in range(40)]
    assert max(same) <= stacks._NEAR_PREVIOUS
    assert min(other) > stacks._NEAR_PREVIOUS


class Photos:
    """A library with chosen times and looks, without any files."""

    def __init__(self, connection: sqlite3.Connection, folder: Path) -> None:
        self.connection = connection
        self.previews = PreviewStore(folder)

    def add(self, name: str, taken: str, **values: Any) -> None:
        row = {
            "area": "a",
            "camera": "Phone",
            "look": "0" * 16,
            "color": "808080",
            "taken_source": "exif",
            **values,
        }
        self.connection.execute(
            """INSERT INTO file (area, path, size, mtime_ns, sha256, analyzer, media, taken_at,
                taken_source, camera, look, color)
            VALUES (:area, :name, 1, 1, :name, 1, 'image', :taken, :taken_source, :camera, :look,
                :color)""",
            {"name": name, "taken": f"2027-08-03T{taken}", **row},
        )
        self.connection.execute(
            "INSERT INTO photo VALUES (?, ?, ?, ?, '', NULL)", (name, row["area"], name, name)
        )

    def stacks(self) -> list[str]:
        stacks.build(self.connection, self.previews)
        rows: list[sqlite3.Row] = self.connection.execute(
            "SELECT group_concat(photo, '') AS names FROM stack GROUP BY stack ORDER BY stack"
        ).fetchall()
        return ["".join(sorted(row["names"])) for row in rows]


@pytest.fixture
def photos(tmp_path: Path) -> Iterator[Photos]:
    connection = open_library(tmp_path)
    yield Photos(connection, tmp_path)
    connection.close()


def test_only_the_same_moment_forms_a_stack(photos: Photos) -> None:
    photos.add("a", "12:00:00")
    photos.add("b", "12:00:05")
    photos.add("c", "12:00:24")
    photos.add("d", "12:01:00")  # too late
    photos.add("e", "12:01:01", look="f" * 16)  # another view
    photos.add("f", "12:01:02", look="f" * 16, color="80ff80")  # another color
    photos.add("g", "12:00:01", camera="Compact")
    photos.add("h", "12:00:01", area="b")
    photos.add("i", "12:00:01", taken_source="folder")
    assert photos.stacks() == ["abc"]


def test_alternating_series_stay_together(photos: Photos) -> None:
    for index, name in enumerate("abcdef"):
        photos.add(name, "12:00:00", look=("0" if index % 2 else "f") * 16)
    assert photos.stacks() == ["ace", "bdf"]


def test_slow_changes_do_not_chain_forever(photos: Photos) -> None:
    for index, name in enumerate("abcdef"):
        photos.add(name, f"12:00:0{index}", look=f"{(1 << index * 10) - 1:016x}")
    assert photos.stacks() == ["abc", "def"]


@pytest.mark.parametrize(
    ("name", "original"),
    [
        ("img_e1234", "img_1234"),
        ("img_1234", None),
        ("zoo-bearbeitet", "zoo"),
        ("zoo-bearbeitet(1)", "zoo"),
        ("zoo-edited", "zoo"),
        ("zoo-edit-2", "zoo"),
        ("20270803_120000~2", "20270803_120000"),
        ("img_edeka", None),
        ("credit", None),
        ("edited", None),
    ],
)
def test_names_of_edited_photos(name: str, original: str | None) -> None:
    assert stacks.original_name(name) == original


def test_edited_photos_join_their_original(photos: Photos) -> None:
    photos.add("IMG_1.JPG", "12:00:00")
    photos.add("IMG_1-edited.jpg", "12:00:00", look="f" * 16)
    photos.add("IMG_2.JPG", "12:00:03")
    photos.add("b/IMG_1-bearbeitet.jpg", "15:00:00")  # another folder
    photos.add("IMG_3.JPG", "16:00:00")
    photos.add("IMG_3~2.JPG", "17:00:00", look="f" * 16)  # another moment
    photos.add("IMG_4.HEIC", "18:00:00")
    photos.add("IMG_4-edited.JPG", "19:00:00", taken_source="folder", look="f" * 16)
    photos.add("IMG_5-edited.JPG", "20:00:00")
    photos.add("IMG_6-edited.JPG", "21:00:00")
    photos.add("IMG_6.JPG", "21:00:00")
    photos.stacks()
    rows = photos.connection.execute("SELECT stack, photo, rank FROM stack ORDER BY stack, photo")
    assert [tuple(row) for row in rows] == [
        ("IMG_1.JPG", "IMG_1-edited.jpg", 1),
        ("IMG_1.JPG", "IMG_1.JPG", 0),
        ("IMG_1.JPG", "IMG_2.JPG", 0),
        ("IMG_4.HEIC", "IMG_4-edited.JPG", 1),
        ("IMG_4.HEIC", "IMG_4.HEIC", 0),
        ("IMG_6-edited.JPG", "IMG_6-edited.JPG", 1),
        ("IMG_6-edited.JPG", "IMG_6.JPG", 0),
    ]


def test_the_edited_photo_is_the_cover(client: TestClient, library: Library) -> None:
    folder = library.photos / "gemeinsam" / "2027"
    Image.new("RGB", (40, 30), "red").save(folder / "IMG_20270805_100000.png")
    Image.new("RGB", (30, 30), "blue").save(folder / "IMG_20270805_100000-edited.png")
    nightly.run(library.config)
    sign_in(client, "ben")
    found = client.get("/api/search?q=05.08.2027").json()["photos"]
    names = {client.get(f"/api/photos/{row[0]}/info").json()["name"]: row[0] for row in found}
    edited = names["IMG_20270805_100000-edited.png"]
    original = names["IMG_20270805_100000.png"]
    timeline = shown(client)
    assert timeline[edited] == 2
    assert original not in timeline
    assert change(client, original, "cover") == 204
    assert shown(client)[original] == 2


@pytest.fixture
def series(client: TestClient, library: Library) -> list[str]:
    """The numbers of the four photos of a series, in order of time."""
    nightly.run(library.config)
    sign_in(client, "anna")
    found = client.get("/api/search", params={"q": "2027-08-03", "media": "image"}).json()
    ids = [photo[0] for photo in reversed(found["photos"]) if photo[1][11:16] == "12:05"]
    assert len(ids) == 4
    return ids


def change(client: TestClient, photo: str, field: str, value: int = 1) -> int:
    body = {"id": random.randbytes(16).hex(), "photo": photo, "field": field, "value": value}
    return client.post("/api/changes", json=body).status_code


def shown(client: TestClient) -> dict[str, int]:
    """Size of the stack for each photo of the timeline. Also checks that all counts agree."""
    overview = client.get("/api/overview").json()
    months = dict(overview["months"])
    year = client.get("/api/years/2027").json()
    assert year["run"] == overview["run"]["id"]
    for month, versions in year["packs"].items():
        photos = [photo for photo in year["photos"] if photo[1].startswith(month)]
        assert months[month] == len(photos)
        for number, version in enumerate(versions):
            assert client.get(f"/api/packs/{month}/{number}/{version}").status_code == 200
    return {photo[0]: photo[8] for photo in year["photos"]}


def test_timeline_shows_only_the_cover(client: TestClient, series: list[str]) -> None:
    first, second, third, fourth = series
    before = shown(client)
    assert before[first] == 4
    assert not {second, third, fourth} & before.keys()
    stack = client.get(f"/api/photos/{third}/stack").json()
    assert stack["cover"] == first
    assert [photo[0] for photo in stack["photos"]] == series[::-1]

    assert change(client, third, "cover") == 204
    assert shown(client)[third] == 4
    assert change(client, second, "cover") == 204
    assert shown(client)[second] == 4
    assert change(client, second, "cover", 0) == 422

    # Two stacks. The chosen cover stays with its half, the other half falls back.
    assert change(client, third, "split") == 204
    after = shown(client)
    assert (after[second], after[third]) == (2, 2)
    assert first not in after and fourth not in after

    for photo in series:
        assert change(client, photo, "split") == 204
    after = shown(client)
    assert [after[photo] for photo in series] == [0, 0, 0, 0]
    alone = client.get(f"/api/photos/{first}/stack").json()
    assert (alone["cover"], len(alone["photos"])) == (None, 1)

    for photo in series:
        assert change(client, photo, "split", 0) == 204
    assert shown(client)[second] == 4


def test_foreign_stacks_stay_private(client: TestClient, library: Library) -> None:
    nightly.run(library.config)
    sign_in(client, "anna")
    params = {"area": "privat-anna"}
    photo = client.get("/api/search", params=params).json()["photos"][0][0]
    assert client.get(f"/api/photos/{photo}/stack").status_code == 200
    sign_in(client, "ben")
    assert client.get(f"/api/photos/{photo}/stack").status_code == 404


def test_memories(client: TestClient, library: Library) -> None:
    def ask(today: str) -> list[dict[str, Any]]:
        years: list[dict[str, Any]] = client.get(f"/api/memories?today={today}").json()["years"]
        return years

    folder = library.photos / "gemeinsam" / "Alt"
    folder.mkdir()
    for name in ("IMG_20210803_100000", "IMG_20210803_110000", "IMG_20190803", "IMG_20190804"):
        Image.new("RGB", (40, 30), "red").save(folder / f"{name}.png")
    Image.new("RGB", (40, 30), "blue").save(folder / "ohne Datum.png")
    nightly.run(library.config)
    sign_in(client, "ben")
    assert [entry["year"] for entry in ask("2027-08-03")] == [2021, 2019]
    assert [entry["year"] for entry in ask("2028-08-03")] == [2027, 2021, 2019]
    assert ask("2019-08-03") == []
    assert client.get("/api/memories?today=x").status_code == 422

    found = client.get("/api/search?q=03.08.2021").json()["photos"]
    favorite = found[0][0]
    assert ask("2027-08-03")[0]["photo"] == found[1][0]
    assert change(client, favorite, "favorite") == 204
    assert ask("2027-08-03")[0]["photo"] == favorite
