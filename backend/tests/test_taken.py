import random
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.conflicts import contradict
from picstead.nightly.run import run
from picstead.service import taken

from .conftest import Library, sign_in


def test_contradictions() -> None:
    def folder(first: str, second: str) -> bool:
        return contradict(first, "exif", second, "folder")

    assert not folder("2020-08-14T10:00:00", "2020-08")
    assert not folder("2020-08-14", "2020-09")
    assert not folder("2020-08-14", "2020-08-30T10:00:00")
    assert folder("2020-08-14", "2020-10")
    assert folder("2004-01-01T00:00:00", "2020-08-14")
    # A folder covers a whole journey, a file name only one day.
    assert contradict("2020-08-14", "exif", "2020-08-30T10:00:00", "filename")
    assert not contradict("2020-08-14", "exif", "2020-08-15T01:00:00", "filename")


def test_only_real_dates() -> None:
    for value in ("2005-00", "2005-08", "2004-02-29", "2005-08-14T15:30:00"):
        assert taken.clean(value) == value
    assert taken.clean("2005-08-14T15:30") == "2005-08-14T15:30:00"
    for value in (
        "2005",
        "2005-13",
        "2005-02-29",
        "2005-00-01",
        "2005-08-14T25:00",
        "2005-08-14T10:00+02:00",
        "0000-00",
        "2905-01",
        "2005-08\n",
    ):
        with pytest.raises(ValueError):
            taken.clean(value)


def change(client: TestClient, photos: list[str], id: str = "", **how: Any) -> tuple[int, int]:
    body = {"id": id or random.randbytes(16).hex(), "photos": photos, **how}
    answer = client.post("/api/dates", json=body)
    return answer.status_code, answer.json().get("changed", 0)


def test_dates_by_hand(client: TestClient, library: Library) -> None:
    folder = library.photos / "gemeinsam" / "Scans"
    folder.mkdir()
    for name in ("b", "a"):
        Image.new("RGB", (40, 30), "red").save(folder / f"{name}.png")
    run(library.config)
    sign_in(client, "ben")
    found = client.get("/api/search?q=scans").json()["photos"]
    ids = [photo[0] for photo in found]
    assert len(ids) == 2
    state = client.get("/api/overview").json()["run"]["id"]

    def dates() -> list[str]:
        return [photo[1] for photo in client.get("/api/search?q=scans").json()["photos"]]

    first = random.randbytes(16).hex()
    assert change(client, ids, first, value="1985-00") == (200, 2)
    overview = client.get("/api/overview").json()
    assert overview["run"]["id"] != state
    assert ["1985-00", 2] in overview["months"]
    year = client.get("/api/years/1985").json()
    # Without a time, the names decide.
    assert [photo[0] for photo in year["photos"]] == ids
    [version] = year["packs"]["1985-00"]
    assert client.get(f"/api/packs/1985-00/0/{version}").status_code == 200
    assert client.get("/api/search?q=1985").json()["total"] == 2
    info = client.get(f"/api/photos/{ids[0]}/info").json()
    assert info["takenSource"] == "hand"
    assert info["claims"][0] == {"field": "taken_at", "source": "hand", "value": "1985-00"}

    second = random.randbytes(16).hex()
    assert change(client, ids[:1], second, value="1986-05-04T10:30") == (200, 1)
    assert dates() == ["1986-05-04T10:30:00", "1985-00"]
    # Sent again after a lost answer
    assert change(client, ids[:1], second, value="1986-05-04T10:30") == (200, 1)
    assert change(client, [], undo=second) == (200, 1)
    assert dates() == ["1985-00", "1985-00"]
    # The next run keeps what was entered.
    run(library.config)
    assert dates() == ["1985-00", "1985-00"]

    assert change(client, ids, source="file") == (200, 2)
    assert all(len(date) == 19 for date in dates())
    assert change(client, ids, source="exif") == (200, 0)
    assert change(client, ids, reset=True) == (200, 2)
    assert dates() == ["0000-00", "0000-00"]


def test_date_changes_are_checked(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    year = client.get("/api/overview").json()["months"][0][0][:4]
    areas = {area["id"] for area in client.get("/api/overview").json()["areas"]}
    photos = [photo[0] for photo in client.get(f"/api/years/{year}").json()["photos"]]
    own = [
        photo[0]
        for photo in client.get(f"/api/search?area={(areas - {'gemeinsam'}).pop()}").json()[
            "photos"
        ]
    ]
    done = random.randbytes(16).hex()
    assert change(client, own[:1], done, value="1990-01")[0] == 200
    assert change(client, photos[:1])[0] == 422
    assert change(client, photos[:1], value="1990-01", reset=True)[0] == 422
    assert change(client, [], value="1990-01")[0] == 422
    assert change(client, photos[:1], undo=done)[0] == 422
    assert change(client, photos[:1], value="1990-02-30")[0] == 422
    assert change(client, photos[:1], source="hand")[0] == 422

    sign_in(client, "ben")
    assert change(client, own[:1], value="1990-01")[0] == 404
    assert change(client, [], undo=done) == (200, 0)


def test_conflicts_end_with_a_decision(client: TestClient, library: Library) -> None:
    folder = library.photos / "gemeinsam" / "20100814_Garten"
    folder.mkdir()
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9003] = "2004:01:01 00:00:00"
    Image.new("RGB", (40, 30), "red").save(folder / "a.jpg", exif=exif)
    Image.new("RGB", (40, 30), "blue").save(folder / "20100816_1.jpg")
    run(library.config)
    sign_in(client, "ben")

    def conflicts() -> list[list[Any]]:
        photos: list[list[Any]] = client.get("/api/search?q=garten&unknown=conflict").json()[
            "photos"
        ]
        return photos

    [[photo, date, *_]] = conflicts()
    assert date == "2004-01-01T00:00:00"
    assert change(client, [photo], source="folder") == (200, 1)
    assert conflicts() == []
    assert ["2010-08", 2] in client.get("/api/overview").json()["months"]


def test_a_wrong_clock(client: TestClient, library: Library) -> None:
    folder = library.photos / "gemeinsam" / "Uhr"
    folder.mkdir()
    for number, taken_at in enumerate(("2004:12:31 23:30:00", "2005:01:01 00:10:05", "")):
        exif = Image.Exif()
        if taken_at:
            exif.get_ifd(0x8769)[0x9003] = taken_at
        Image.new("RGB", (40, 30), (number, 0, 0)).save(folder / f"{number}.jpg", exif=exif)
    run(library.config)
    sign_in(client, "ben")

    def dates() -> list[str]:
        return [photo[1] for photo in client.get("/api/search?q=uhr").json()["photos"]]

    ids = [photo[0] for photo in client.get("/api/search?q=uhr").json()["photos"]]
    assert dates() == ["2005-01-01T00:10:05", "2004-12-31T23:30:00", "0000-00"]
    first = random.randbytes(16).hex()
    # Sent twice, but moved once. Without a time there is nothing to move.
    for _ in range(2):
        assert change(client, ids, first, shift=60) == (200, 2)
    assert dates() == ["2005-01-01T01:10:05", "2005-01-01T00:30:00", "0000-00"]
    second = random.randbytes(16).hex()
    assert change(client, ids, second, shift=-60 * 24 * 366) == (200, 2)
    assert dates()[0] == "2004-01-01T01:10:05"
    assert change(client, [], undo=second) == (200, 2)
    assert dates()[0] == "2005-01-01T01:10:05"
    # Nobody has photos from the future.
    assert change(client, ids, shift=79_999_999) == (200, 0)
    assert change(client, ids, shift=10**12)[0] == 422
    assert change(client, ids, shift=60, value="2005-01")[0] == 422
