"""Meter readings. All pictures and numbers are made up."""

import io
import random
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from picstead.config import Config, ConfigError, Contents, Meters, load_config
from picstead.database import transaction
from picstead.library import open_library, publish
from picstead.nightly import meters
from picstead.nightly.meterreading import Reading, read_meter
from picstead.nightly.models import FOLDER, Model, ModelError, download
from picstead.nightly.run import run
from picstead.nightly.textmodel import Line
from picstead.previews import PreviewStore
from picstead.service.meters import _rising

from .conftest import Library, sign_in

NUMBER = "1ABC0012345678"


def line(text: str, left: float, top: float, right: float, bottom: float) -> Line:
    return Line(text, 1.0, ((left, top), (right, top), (right, bottom), (left, bottom)))


class Text:
    """Finds fixed lines and reads cuts by the color in their middle, or by their width"""

    def __init__(self, lines: list[Line], read: Callable[[Image.Image], str]) -> None:
        self._lines, self._read = lines, read

    def lines(self, _: Image.Image) -> list[Line]:
        return self._lines

    def read(self, images: Sequence[Image.Image]) -> list[tuple[str, float]]:
        return [(self._read(image), 1.0) for image in images]


def power(*lines: Line, read: str) -> Reading:
    texts = [line("1 ABC00 1234 5678", 100, 400, 500, 440), *lines]
    return read_meter(Image.new("RGB", (800, 500), "white"), Text(texts, lambda _: read))


def test_display() -> None:
    digits = line("001234", 300, 100, 600, 200)
    unit = line("kWh", 600, 145, 700, 200)
    register = line("2.8.0", 200, 150, 280, 200)
    expected = Reading("power", "1234", "2.8.0", NUMBER, True)
    assert power(digits, unit, register, read="001234") == expected
    joined = line("001234kWh", 300, 100, 700, 200)
    assert power(joined, register, read="001234kwh") == expected
    # Only the unit is found, and the code without its points.
    found = power(unit, line("280", 200, 150, 280, 200), read="001234")
    assert found.value == "1234"
    # Without the code nobody knows which of the numbers this is.
    found = power(digits, unit, read="001234")
    assert (found.value, found.register, found.sure) == ("1234", None, False)
    # Everything else with a unit on such a meter is no reading.
    assert power(line("Imp./kWh", 300, 20, 400, 50), read="1").kind is None


def test_disagreement_is_not_sure() -> None:
    answers = iter(["001234", "001234", "001284"] * 100)
    lines = [line("001234 kWh", 300, 100, 700, 200), line("1.8.0", 200, 150, 280, 200)]
    image = Image.new("RGB", (800, 500), "white")
    found = read_meter(image, Text(lines, lambda _: next(answers)))
    assert (found.value, found.sure) == ("1234", False)


def rolling_digits(red: bool = True) -> Image.Image:
    image = Image.new("RGB", (900, 500), (230, 230, 225))
    draw = ImageDraw.Draw(image)
    draw.rectangle((200, 195, 500, 260), fill=(25, 25, 25))
    draw.rectangle((500, 195, 650, 260), fill=(190, 30, 30) if red else (25, 25, 25))
    return image


def gas(read: Callable[[Image.Image], str], image: Image.Image) -> Reading:
    lines = [
        line("m", 670, 205, 715, 255),
        line("G4", 750, 190, 800, 220),
        line("7654321", 600, 300, 780, 340),
        line("0012345", 200, 200, 480, 250),
    ]
    return read_meter(image, Text(lines, read))


def test_rolling_digits() -> None:
    def read(image: Image.Image) -> str:
        pixel = image.convert("RGB").getpixel((image.width // 2, image.height // 2))
        assert isinstance(pixel, tuple)
        if image.width < 200:  # the red part
            return "678"
        return "01234"

    assert gas(read, rolling_digits()) == Reading("gas", "1234.67", None, "7654321", True)
    found = gas(lambda _: "01234,678", rolling_digits(red=False))
    assert found.value == "1234.67"
    # Too few digits: some are missing.
    assert gas(lambda _: "234", rolling_digits()).value is None
    # No strip, nothing to read
    assert gas(lambda _: "01234", Image.new("RGB", (900, 500), "white")).value is None


def test_rising() -> None:
    def rising(*values: int) -> list[int]:
        return sorted(_rising([Decimal(value) for value in values]))

    assert rising() == []
    assert rising(5, 5, 7) == [0, 1, 2]
    assert rising(5, 60, 7, 8) == [0, 2, 3]
    assert rising(50, 6, 52, 53) == [0, 2, 3]


def test_models_from_an_archive(tmp_path: Path) -> None:
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("a/one", b"1")
        archive.writestr("a/two", b"2")
    asked = []

    def get(address: str) -> list[bytes]:
        asked.append(address)
        return [content.getvalue()]

    one = Model("x", sha256(b"1").hexdigest(), "one.onnx", "a/one")
    two = Model("x", sha256(b"2").hexdigest(), "two.onnx", "a/two")
    assert download(tmp_path, [one, two], get) == 2
    assert download(tmp_path, [one, two], get) == 0
    assert asked == ["x"]
    for model in (replace(one, name="c", member="b"), replace(one, name="c", member="a/two")):
        with pytest.raises(ModelError):
            download(tmp_path, [model], get)
    with pytest.raises(ModelError):
        download(tmp_path, [replace(one, name="c")], lambda _: [b"no archive"])
    names = sorted(path.name for path in (tmp_path / FOLDER).iterdir())
    assert names == ["one.onnx", "two.onnx"]


def test_needs_contents(library: Library) -> None:
    file = library.folder / "config.toml"
    with file.open("a", encoding="utf-8") as config:
        config.write("\n[meters]\nenabled = true\n")
    with pytest.raises(ConfigError, match="contents"):
        load_config(file)


class Photos:
    """A library in which some photos show meters"""

    def __init__(self, library: Library) -> None:
        self.config: Config = replace(library.config, contents=Contents(), meters=Meters())
        run(library.config)
        # Neither copies nor part of a stack
        alone = """SELECT id FROM photo JOIN file USING (area, path)
            WHERE media = 'image' AND color IS NOT NULL AND area = ?
            AND id NOT IN (SELECT photo FROM stack) AND file.sha256 IN
                (SELECT sha256 FROM file GROUP BY sha256 HAVING count(*) = 1) ORDER BY id"""
        connection = open_library(self.config.library_dir)
        self.shared = [row["id"] for row in connection.execute(alone, ("shared",))]
        self.private = [row["id"] for row in connection.execute(alone, ("private-anna",))]
        connection.close()

    def show(self, readings: dict[str, tuple[str, Reading]]) -> None:
        """Date and result by photo, as if the nightly run had read them"""
        connection = open_library(self.config.library_dir)
        with transaction(connection):
            connection.execute("DELETE FROM reading")
            for photo, (taken_at, found) in readings.items():
                connection.execute(
                    """UPDATE file SET taken_at = ? WHERE (area, path) =
                        (SELECT area, path FROM photo WHERE id = ?)""",
                    (taken_at, photo),
                )
                connection.execute(
                    """INSERT INTO reading (sha256, version, kind, value, register, meter, sure)
                    SELECT sha256, 1, ?, ?, ?, ?, ? FROM photo WHERE id = ?""",
                    (*vars(found).values(), photo),
                )
        publish(connection, self.config.library_dir, 1)
        connection.close()


@pytest.fixture
def shown(library: Library) -> Photos:
    return Photos(library)


def reading(value: str | None, kind: Any = "power", register: str | None = "1.8.0") -> Reading:
    return Reading(kind, value, register if kind == "power" else None, NUMBER, value is not None)


def change(client: TestClient, **body: Any) -> str:
    id = random.randbytes(16).hex()
    answer = client.post("/api/meters", json={"id": id, **body})
    assert answer.status_code == 204, answer.text
    return id


def series(client: TestClient) -> dict[tuple[str, str | None], list[tuple[str, bool]]]:
    return {
        (found["kind"], found["register"]): [
            (entry["value"], entry["fits"]) for entry in found["readings"]
        ]
        for found in client.get("/api/meters").json()["series"]
    }


def unread(client: TestClient) -> list[str]:
    return [entry["photo"][0] for entry in client.get("/api/meters").json()["unread"]]


def test_series_and_corrections(shown: Photos, client: TestClient) -> None:
    one, two, three, four, *_ = shown.shared
    shown.show(
        {
            two: ("2025-03-01T12:00:00", reading("900")),
            one: ("2025-01-01T12:00:00", reading("100")),
            three: ("2025-04-01T12:00:00", reading("300")),
            four: ("2025-04-01T12:01:00", reading("20", register=None)),
            shown.private[0]: ("2025-05-01T12:00:00", reading("7", "gas")),
        }
    )
    sign_in(client, "ben")
    assert series(client) == {("power", "1.8.0"): [("100", True), ("900", False), ("300", True)]}
    # The meter shows several numbers, and here nobody knows which one.
    [unclear] = client.get("/api/meters").json()["unread"]
    assert (unclear["photo"][0], unclear["register"]) == (four, "1.8.0")

    entry = {"kind": "power", "value": "0200", "register": "1.8.0", "meter": NUMBER}
    corrected = change(client, photo=two, entry=entry)
    assert series(client)["power", "1.8.0"] == [("100", True), ("200", True), ("300", True)]
    found = client.get(f"/api/photos/{two}/info").json()["reading"]
    assert (found["value"], found["hand"]) == ("200", True)
    change(client, photo=four, entry={**entry, "value": "20", "register": "2.8.0"})
    assert series(client)["power", "2.8.0"] == [("20", True)]
    assert unread(client) == []
    change(client, undo=corrected)
    assert ("900", False) in series(client)["power", "1.8.0"]

    refused = change(client, photo=three)
    assert series(client)["power", "1.8.0"][-1][0] == "900"
    assert unread(client) == []
    assert client.get(f"/api/photos/{three}/info").json()["reading"] is None
    change(client, undo=refused)
    assert series(client)["power", "1.8.0"][-1][0] == "300"

    sign_in(client, "anna")
    assert ("gas", None) in series(client)


def test_unread_and_foreign_photos(shown: Photos, client: TestClient) -> None:
    water, other, unknown, *_ = shown.shared
    number = Reading(None, None, None, "87654321", False)
    shown.show(
        {
            water: ("2025-01-01T12:00:00", number),
            other: ("2025-02-01T12:00:00", number),
            shown.private[0]: ("2025-05-01T12:00:00", number),
        }
    )
    sign_in(client, "ben")
    assert unread(client) == [other, water]
    change(client, photo=water, entry={"kind": "water", "value": "12.5", "meter": "87654321"})
    assert series(client) == {("water", None): [("12.5", True)]}
    # The same meter again, so its kind is known now.
    [left] = client.get("/api/meters").json()["unread"]
    assert (left["photo"][0], left["kind"]) == (other, "water")
    # Any photo can get a reading.
    change(client, photo=unknown, entry={"kind": "gas", "value": "1"})
    assert ("gas", None) in series(client)

    for body in (
        {"photo": shown.private[0]},
        {"photo": "unknown"},
    ):
        answer = client.post("/api/meters", json={"id": random.randbytes(16).hex(), **body})
        assert answer.status_code == 404
    for body in (
        {},
        {"photo": water, "undo": "0" * 32},
        {"photo": water, "entry": {"kind": "gas", "value": "1,5"}},
        {"photo": water, "entry": {"kind": "gas", "value": "1", "register": "1.8.0"}},
    ):
        answer = client.post("/api/meters", json={"id": random.randbytes(16).hex(), **body})
        assert answer.status_code == 422


def test_hidden_in_the_timeline(shown: Photos, client: TestClient) -> None:
    one, two, *_ = shown.shared
    shown.show(
        {
            one: ("2025-01-01T12:00:00", reading("100")),
            two: ("2025-01-02T12:00:00", reading(None)),
        }
    )

    def visible() -> tuple[list[str], int]:
        ids = [row[0] for row in client.get("/api/years/2025").json()["photos"]]
        months = dict(client.get("/api/overview").json()["months"])
        return ids, sum(count for month, count in months.items() if month.startswith("2025"))

    def hide(value: bool) -> None:
        body = {"id": random.randbytes(16).hex(), "theme": "meters", "hidden": value}
        assert client.post("/api/highlights/hidden", json=body).status_code == 204

    sign_in(client, "ben")
    before, count = visible()
    assert one in before
    run_id = client.get("/api/overview").json()["run"]["id"]
    hide(True)
    assert client.get("/api/overview").json()["run"]["id"] != run_id
    after, less = visible()
    assert (set(before) - set(after), less) == ({one}, count - 1)
    assert one in [row[0] for row in client.get("/api/search?area=shared").json()["photos"]]
    assert client.get("/api/meters").json()["hidden"] is True
    assert client.get("/api/highlights/hidden").json() == []
    sign_in(client, "anna")
    assert one in visible()[0]
    sign_in(client, "ben")
    hide(False)
    assert visible() == (before, count)


def test_switched_off_for_one_account(shown: Photos, client: TestClient) -> None:
    one = shown.shared[0]
    shown.show({one: ("2025-01-01T12:00:00", reading("100"))})
    sign_in(client, "ben")
    assert client.get(f"/api/photos/{one}/info").json()["reading"]

    assert client.put("/api/account", json={"meters": False}).status_code == 204
    assert client.get("/api/overview").json()["meters"] is False
    found = client.get(f"/api/photos/{one}/info").json()
    assert (found["reading"], found["meters"]) == (None, False)
    assert client.get("/api/meters").status_code == 404
    body = {"id": random.randbytes(16).hex(), "photo": one}
    assert client.post("/api/meters", json=body).status_code == 404

    sign_in(client, "anna")
    assert series(client)
    # Nothing is lost by it.
    sign_in(client, "ben")
    assert client.put("/api/account", json={"meters": True}).status_code == 204
    assert series(client) == {("power", "1.8.0"): [("100", True)]}


def test_no_memories_of_meters(shown: Photos, client: TestClient) -> None:
    one, *_ = shown.shared
    shown.show({one: ("2001-02-03T12:00:00", reading("100"))})
    sign_in(client, "ben")
    years = client.get("/api/memories?today=2025-02-03").json()["years"]
    assert one not in [entry["photo"] for entry in years]


def test_nightly_step(shown: Photos) -> None:
    connection = open_library(shown.config.library_dir)
    one, two, *_ = shown.shared

    def label(*photos: str) -> list[str]:
        connection.execute("DELETE FROM content")
        connection.executemany(
            "INSERT INTO content (photo, word) VALUES (?, ?)",
            [(photo, meters.WORD) for photo in photos],
        )
        return meters.select(connection)

    lines = [line("001234 kWh", 10, 10, 90, 30), line("1.8.0", 0, 20, 8, 30)]
    reader = Text(lines, lambda _: "001234")
    previews = PreviewStore(shown.config.library_dir)
    waiting = label(one, two)
    assert len(waiting) == 2
    meters.read_all(connection, previews, reader, waiting, end=float("inf"))
    rows = connection.execute("SELECT kind, value FROM reading").fetchall()
    assert [tuple(row) for row in rows] == [("power", "1234")] * 2
    assert label(one, two) == []
    assert label(one) == []
    assert len(connection.execute("SELECT * FROM reading").fetchall()) == 1
    meters.read_all(connection, previews, reader, label(one, two), end=0)
    assert len(connection.execute("SELECT * FROM reading").fetchall()) == 1
    connection.close()
    run(replace(shown.config, contents=None, meters=None))
    connection = open_library(shown.config.library_dir)
    assert not connection.execute("SELECT * FROM reading").fetchall()
    connection.close()
