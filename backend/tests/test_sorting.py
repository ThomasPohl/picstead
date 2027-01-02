import csv
import io
import random
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.nightly.run import run
from picstead.service.sorting import clean

from .conftest import Library, sign_in


def save(path: Path, taken: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    if taken:
        exif.get_ifd(0x8769)[0x9003] = taken
    color = tuple(random.randbytes(3))
    Image.new("RGB", (40, 30), color).save(path, exif=exif)


@pytest.fixture
def shared(library: Library) -> Path:
    folder = library.photos / "shared"
    shutil.rmtree(folder)
    save(folder / "Scans Oma" / "IMG_5.jpg", "1970:01:01 10:00:00")
    save(folder / "eingang" / "Telefon" / "IMG_1.jpg", "2020:05:06 10:00:00")
    save(folder / "DCIM" / "img_1.JPG", "2020:05:07 10:00:00")
    save(folder / "DCIM" / "IMG_2.jpg")
    save(folder / "2020" / "2020-05" / "IMG_9.jpg", "2020:05:08 10:00:00")
    save(folder / "20190703_Zoo" / "Tiere" / "IMG_3.jpg", "2019:07:03 10:00:00")
    save(folder / "2019" / "20190801_See" / "IMG_4.jpg", "2019:08:01 10:00:00")
    return folder


def moves(client: TestClient, years: bool = False, release: str = "") -> dict[str, str]:
    query = f"years={years}" + (f"&release={release}" if release else "")
    answer = client.get(f"/api/sorting/table?{query}")
    assert answer.headers["content-type"].startswith("text/csv")
    rows = csv.DictReader(io.StringIO(answer.content.decode("utf-8-sig")))
    return {row["File"]: f"{row['New area']}: {row['New place']}" for row in rows}


def test_where_photos_would_go(client: TestClient, library: Library, shared: Path) -> None:
    before = sorted(shared.rglob("*"))
    run(library.config)
    sign_in(client, "ben")
    # "Scans Oma" is a name that somebody chose.
    assert moves(client) == {
        "./eingang/Telefon/IMG_1.jpg": "Shared: ./2020/2020-05/IMG_1.jpg",
        "./DCIM/img_1.JPG": "Shared: ./2020/2020-05/img_1_2.JPG",
    }
    plan = client.get("/api/sorting").json()
    assert (plan["photos"], plan["total"], plan["outside"]) == (2, 1, 2)
    assert plan["stays"] == {"event": 2, "named": 1, "sorted": 1, "undated": 1}
    assert plan["targets"][0]["sources"] == 2
    assert moves(client, years=True)["./20190703_Zoo/Tiere/IMG_3.jpg"] == (
        "Shared: ./2019/20190703_Zoo/Tiere/IMG_3.jpg"
    )
    assert sorted(shared.rglob("*")) == before


def test_whole_folders_move_to_their_year(
    client: TestClient, library: Library, shared: Path
) -> None:
    # A trip with folders of its own, and one photo with a wrong clock among many
    for day in range(1, 22):
        save(shared / "Kroatien" / "Split" / f"{day}.jpg", f"2024:07:{day:02} 10:00:00")
    save(shared / "Kroatien" / "Split" / "uhr.jpg", "2019:01:01 10:00:00")
    save(shared / "Kroatien" / "DCIM" / "a.jpg", "2024:07:23 10:00:00")
    save(shared / "Kroatien" / "ohne.jpg")
    # The outer folder is about many years.
    save(shared / "Urlaube" / "Strand" / "b.jpg", "2022:07:01 10:00:00")
    save(shared / "Urlaube" / "Wandern" / "c.jpg", "2023:07:01 10:00:00")
    # The same name, and a folder that is there already
    save(shared / "Alt" / "Strand" / "d.jpg", "2022:08:01 10:00:00")
    save(shared / "Alt" / "Katze" / "e.jpg", "2001:08:01 10:00:00")
    save(shared / "2023" / "Ostern" / "f.jpg", "2023:04:01 10:00:00")
    run(library.config)
    sign_in(client, "ben")
    assert not any("Kroatien" in path for path in moves(client))
    plan = client.get("/api/sorting").json()
    # Kroatien, two times Strand, Wandern, Katze, Scans Oma, and 20190703_Zoo
    assert plan["outside"] == 7
    found = {
        path.removeprefix("./"): to.removeprefix("Shared: ./")
        for path, to in moves(client, years=True).items()
    }
    assert found["Kroatien/Split/1.jpg"] == "2024/Kroatien/Split/1.jpg"
    assert found["Kroatien/Split/uhr.jpg"] == "2024/Kroatien/Split/uhr.jpg"
    assert found["Kroatien/DCIM/a.jpg"] == "2024/Kroatien/DCIM/a.jpg"
    assert found["Kroatien/ohne.jpg"] == "2024/Kroatien/ohne.jpg"
    assert found["Urlaube/Wandern/c.jpg"] == "2023/Wandern/c.jpg"
    assert found["Alt/Strand/d.jpg"] == "2022/Strand/d.jpg"
    assert found["Urlaube/Strand/b.jpg"] == "2022/Strand_2/b.jpg"
    assert "2023/Ostern/f.jpg" not in found


def test_released_folders(client: TestClient, library: Library, shared: Path) -> None:
    save(shared / "Handy Anna" / "IMG_6.jpg", "2021:02:03 10:00:00")
    save(shared / "Handy Anna" / "Camera" / "IMG_6.jpg", "2021:02:04 10:00:00")
    save(shared / "Handy Anna" / "ohne.jpg")
    save(shared / "Handy Anna" / "Garten" / "IMG_8.jpg", "2021:02:05 10:00:00")
    save(library.photos / "private-anna" / "Geheim" / "IMG_7.jpg", "2021:01:01 10:00:00")
    run(library.config)
    sign_in(client, "ben")
    before = client.get("/api/sorting").json()
    assert [(entry["folder"], entry["photos"]) for entry in before["named"]] == [
        ("Handy Anna", 2),
        ("Handy Anna/Garten", 1),
        ("Scans Oma", 1),
    ]
    assert not any("Handy" in path for path in moves(client))
    number = before["named"][0]["id"]
    # Folders within that have a name of their own stay.
    found = {path: to for path, to in moves(client, release=number).items() if "Handy" in path}
    assert found == {
        "./Handy Anna/IMG_6.jpg": "Shared: ./2021/2021-02/IMG_6.jpg",
        "./Handy Anna/Camera/IMG_6.jpg": "Shared: ./2021/2021-02/IMG_6_2.jpg",
    }
    after = client.get(f"/api/sorting?release={number}").json()
    # Still listed, so that it can be taken back.
    assert after["named"] == before["named"]
    assert after["photos"] == before["photos"] + 2
    assert client.get("/api/sorting?release=../x").status_code == 422


def test_albums_become_events(client: TestClient, library: Library, shared: Path) -> None:
    run(library.config)
    sign_in(client, "ben")
    photos = {
        name: client.get(f"/api/search?q={name}").json()["photos"][0][0]
        for name in ("eingang", "dcim")
    }
    both = client.get("/api/search?q=2020-05").json()["photos"]
    ids = [photo[0] for photo in both if photo[1] < "2020-05-08"]
    assert set(photos.values()) & set(ids)
    album = f"/api/albums/{random.randbytes(16).hex()}"
    body = {"id": random.randbytes(16).hex(), "action": "create"}
    answer = client.post(album, json={**body, "name": "Tag: am Meer?", "photos": ids})
    assert answer.status_code == 204
    # Both have the same name, apart from upper and lower case.
    assert moves(client) == {
        "./eingang/Telefon/IMG_1.jpg": "Shared: ./2020/20200506_Tag_am_Meer/IMG_1.jpg",
        "./DCIM/img_1.JPG": "Shared: ./2020/20200506_Tag_am_Meer/img_1_2.JPG",
    }
    plan = client.get("/api/sorting").json()
    assert plan["renamed"] == 1
    assert plan["targets"][0]["reason"] == "album"


def test_nobody_sees_private_folders(client: TestClient, library: Library, shared: Path) -> None:
    save(library.photos / "private-anna" / "DCIM" / "IMG_7.jpg", "2021:01:01 10:00:00")
    run(library.config)
    sign_in(client, "anna")
    assert "./DCIM/IMG_7.jpg" in moves(client)
    photo = client.get("/api/search?q=2021").json()["photos"][0][0]
    body = {"id": random.randbytes(16).hex(), "photos": [photo], "area": "shared"}
    assert client.post("/api/areas", json=body).status_code == 200
    assert moves(client)["./DCIM/IMG_7.jpg"] == "Shared: ./2021/2021-01/IMG_7.jpg"
    sign_in(client, "ben")
    assert client.get("/api/search?q=2021").json()["total"] == 1
    assert "./DCIM/IMG_7.jpg" not in moves(client)


@pytest.mark.parametrize(
    ("name", "folder"),
    [
        ("Hallstatt, Mai 2020", "Hallstatt"),
        ("Bergen and Oslo, April – May 2020", "Bergen_and_Oslo"),
        ("Oslo, December 2019 – January 2020", "Oslo"),
        ("Geburtstag, Opa 2020", "Geburtstag,_Opa_2020"),
        ("Abi 2020", "Abi_2020"),
    ],
)
def test_the_month_is_not_repeated(
    client: TestClient, library: Library, shared: Path, name: str, folder: str
) -> None:
    run(library.config)
    sign_in(client, "ben")
    photo = client.get("/api/search?q=eingang").json()["photos"][0][0]
    body = {"id": random.randbytes(16).hex(), "action": "create", "name": name, "photos": [photo]}
    album = f"/api/albums/{random.randbytes(16).hex()}"
    assert client.post(album, json=body).status_code == 204
    assert moves(client)["./eingang/Telefon/IMG_1.jpg"].endswith(
        f"./2020/20200506_{folder}/IMG_1.jpg"
    )


def test_names_for_every_system() -> None:
    assert clean(' Urlaub: "Hallstatt" / See ') == "Urlaub_Hallstatt_See"
    assert clean("../..") == ""
    assert clean("Ende.") == "Ende"
    assert len(clean("x" * 200)) == 80


def test_table_in_german(client: TestClient, library: Library, shared: Path) -> None:
    run(library.config)
    sign_in(client, "ben")
    answer = client.get("/api/sorting/table?language=de")
    first = answer.content.decode("utf-8-sig").splitlines()[0]
    assert first == "Bereich;Datei;Neuer Bereich;Neuer Ort"
    assert client.get("/api/sorting/table?language=fr").status_code == 422
