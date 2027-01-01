import random
from typing import Any

from fastapi.testclient import TestClient

from picstead.nightly.captions import choose
from picstead.nightly.run import run

from .conftest import Library, sign_in
from .test_metadata import save


def test_cameras_write_no_captions() -> None:
    def caption(value: str) -> str | None:
        return choose([("EXIF", "ImageDescription", value)])[0]

    for value in (
        "OLYMPUS DIGITAL CAMERA",
        "SONY DSC",
        "Exif_JPEG_PICTURE",
        "DCIM\\100MEDIA",
        "<KENOX S630 / Samsung S630>",
        "DSC_1234.JPG",
        "IMG_1234",
        "20270814",
        "---",
    ):
        assert caption(value) is None, value
    for value in ("Oma im Garten", "Haus Nr. 12", "Bild 3 vom Umzug", "Kamera von Ben"):
        assert caption(value) == value


def test_best_text_and_all_others() -> None:
    entries = [
        ("EXIF", "XPTitle", "Titel"),
        ("IPTC", "Caption-Abstract", "Beschreibung"),
        ("XMP", "subject", "Zoo, Oma"),
        ("EXIF", "Make", "Kamera"),
    ]
    assert choose(entries) == ("Beschreibung", ["Titel", "Zoo, Oma"])
    assert choose([]) == (None, [])


def find(client: TestClient, query: str) -> list[str]:
    photos = client.get("/api/search", params={"q": query}).json()["photos"]
    return [photo[0] for photo in photos]


def write(client: TestClient, status: int = 204, **body: Any) -> str:
    id = random.randbytes(16).hex()
    answer = client.post("/api/captions", json={"id": id, **body})
    assert answer.status_code == status, answer.text
    return id


def test_search_and_own_captions(client: TestClient, library: Library) -> None:
    for area in ("gemeinsam", "privat-anna"):
        path = library.photos / area / "20010203_Ausflug" / f"IMG_7{len(area)}.jpg"
        path.parent.mkdir()
        save(path, **({"xmp": b""} if area == "privat-anna" else {}))
    run(library.config)
    sign_in(client, "ben")
    [photo] = find(client, "käthe")
    # The caption of the file, its title and its keywords
    assert find(client, "strasse") == find(client, "Kaethe Zoo") == find(client, "oma") == [photo]

    def caption() -> Any:
        return client.get(f"/api/photos/{photo}/info").json()["caption"]

    assert caption() == {"text": "Straße", "hand": False}
    first = write(client, photo=photo, text=" Beim\r\nErdmännchen \0")
    assert caption() == {"text": "Beim\nErdmännchen", "hand": True}
    assert find(client, "erdmaennchen") == [photo]
    second = write(client, photo=photo, text=None)
    assert caption()["text"] == "Straße"
    assert find(client, "erdmännchen") == []
    write(client, undo=second)
    assert caption()["hand"]
    write(client, undo=first)
    assert not caption()["hand"]

    sign_in(client, "anna")
    [private] = set(find(client, "käthe")) - {photo}
    write(client, photo=private, text="Geheimnis")
    sign_in(client, "ben")
    assert find(client, "geheimnis") == []
    write(client, 404, photo=private, text="x")
    write(client, 422)
    write(client, 422, photo=photo, undo=first)
    write(client, 422, photo=photo, text="x" * 1001)


def test_file_names(client: TestClient, library: Library) -> None:
    for name in ("IMG_4711.jpg", "DSC04712.JPG"):
        path = library.photos / "gemeinsam" / "Sommer2001" / name
        path.parent.mkdir(exist_ok=True)
        save(path)
    run(library.config)
    sign_in(client, "ben")
    for query in ("IMG_4711", "img_4711.jpg", "4711", "IMG_4711 sommer2001"):
        assert len(find(client, query)) == 1, query
    assert len(find(client, "dsc04712")) == 1
    assert len(find(client, "sommer2001")) == 2
    assert find(client, "img_4711.png") == []
    assert find(client, "img_9999") == []
