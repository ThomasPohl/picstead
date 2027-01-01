import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.nightly.run import run

from .conftest import Library, sign_in


@pytest.fixture(autouse=True)
def without_wrong_clock(library: Library) -> None:
    """The generated photos contain one contradiction, which would only disturb here."""
    [path] = [entry["path"] for entry in library.manifest() if entry["case"] == "wrong-clock"]
    (library.photos / path).unlink()


def photo(path: Path, taken_at: str, color: int) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9003] = taken_at
    exif[0x0110] = "Kamera"
    Image.new("RGB", (40, 30), (color, 9, 9)).save(path, exif=exif)


def rule(
    client: TestClient,
    prefer: str,
    over: str,
    active: bool = True,
    area: str = "gemeinsam",
    id: str = "",
) -> int:
    body = {"area": area, "prefer": prefer, "over": over, "active": active}
    body["id"] = id or random.randbytes(16).hex()
    return client.post("/api/dates/rules", json=body).status_code


def dates(client: TestClient, text: str = "garten") -> list[str]:
    return sorted(row[1] for row in client.get(f"/api/search?q={text}").json()["photos"])


def conflicts(client: TestClient) -> dict[str, Any]:
    answer: dict[str, Any] = client.get("/api/dates/conflicts").json()
    return answer


def test_groups_and_rules(client: TestClient, library: Library) -> None:
    garden = library.photos / "gemeinsam" / "20100814_Garten"
    photo(garden / "a.jpg", "2004:01:01 00:00:00", 1)
    photo(garden / "b.jpg", "2004:01:02 00:00:00", 2)
    photo(garden / "20100815_c.jpg", "2004:01:03 00:00:00", 3)
    photo(garden / "d.jpg", "2010:08:14 10:00:00", 4)
    run(library.config)
    sign_in(client, "ben")

    found = conflicts(client)
    assert found["total"] == client.get("/api/cleanup").json()["dates"] == 3
    first, second = found["groups"]
    assert (first["area"], first["folder"]) == ("gemeinsam", "20100814_Garten")
    assert (first["camera"], first["source"], first["against"]) == ("Kamera", "exif", ["folder"])
    assert first["choices"] == [
        {"source": "exif", "first": "2004-01-01T00:00:00", "last": "2004-01-02T00:00:00"},
        {"source": "folder", "first": "2010-08-14", "last": "2010-08-14"},
    ]
    assert len(first["photos"]) == len(first["covers"]) == 2
    assert second["against"] == ["filename", "folder"]

    state = client.get("/api/overview").json()["run"]["id"]
    id = random.randbytes(16).hex()
    assert rule(client, "folder", "exif", id=id) == 204
    assert client.get("/api/overview").json()["run"]["id"] != state
    # The photo without a contradiction keeps its time.
    assert dates(client) == ["2010-08-14"] * 3 + ["2010-08-14T10:00:00"]
    assert conflicts(client)["total"] == 0
    assert conflicts(client)["rules"] == [{"area": "gemeinsam", "prefer": "folder", "over": "exif"}]
    info = client.get(f"/api/photos/{first['photos'][0]}/info").json()
    assert info["takenSource"] == "folder"

    # A rule also counts for photos that come later, and the more exact source wins.
    assert rule(client, "filename", "exif") == 204
    photo(garden / "20100816_e.jpg", "2004:01:04 00:00:00", 5)
    run(library.config)
    assert dates(client)[2:] == ["2010-08-14T10:00:00", "2010-08-15", "2010-08-16"]
    assert conflicts(client)["total"] == 0

    # By hand counts more than a rule.
    body = {"id": random.randbytes(16).hex(), "photos": first["photos"][:1], "value": "2011-01"}
    assert client.post("/api/dates", json=body).json() == {"changed": 1}
    assert dates(client)[-1] == "2011-01"

    assert rule(client, "folder", "exif", active=False) == 204
    # Sent again after a lost answer
    assert rule(client, "folder", "exif", id=id) == 204
    assert conflicts(client)["total"] == 1


def test_the_camera_may_be_right(client: TestClient, library: Library) -> None:
    folder = library.photos / "gemeinsam" / "20100814_Garten"
    photo(folder / "20100815.jpg", "2004:01:01 00:00:00", 1)
    run(library.config)
    sign_in(client, "ben")
    # Another source still contradicts.
    assert rule(client, "exif", "folder") == 204
    assert conflicts(client)["total"] == 1
    assert rule(client, "exif", "filename") == 204
    assert conflicts(client)["total"] == 0
    assert dates(client) == ["2004-01-01T00:00:00"]
    # The opposite replaces a rule.
    assert rule(client, "folder", "exif") == 204
    assert dates(client) == ["2010-08-14"]
    assert len(conflicts(client)["rules"]) == 2


def test_rules_belong_to_an_area(client: TestClient, library: Library) -> None:
    sign_in(client, "anna")
    areas = {area["id"] for area in client.get("/api/overview").json()["areas"]}
    [private] = areas - {"gemeinsam"}
    home = next(area.path for area in library.config.areas if area.id == private)
    photo(home / "20100814_Garten" / "a.jpg", "2004:01:01 00:00:00", 1)
    run(library.config)
    assert rule(client, "folder", "exif", area="gemeinsam") == 204
    assert conflicts(client)["total"] == 1

    sign_in(client, "ben")
    assert conflicts(client)["total"] == 0
    assert rule(client, "folder", "exif", area=private) == 404
    assert rule(client, "folder", "folder") == 422
    assert rule(client, "file", "exif") == 422
    assert client.get("/api/cleanup").json()["dates"] == 0

    sign_in(client, "anna")
    [group] = conflicts(client)["groups"]
    # The names of folders stay in their area, even if a photo leaves it.
    body = {"id": random.randbytes(16).hex(), "photos": group["photos"], "area": "gemeinsam"}
    assert client.post("/api/areas", json=body).status_code == 200
    # Now the rule of the other area counts.
    assert conflicts(client)["total"] == 0
    assert rule(client, "folder", "exif", active=False) == 204
    sign_in(client, "ben")
    [group] = conflicts(client)["groups"]
    assert group["folder"] == ""
