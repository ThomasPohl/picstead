import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead import metadata
from picstead.nightly.details import details
from picstead.nightly.run import run
from picstead.nightly.worker import ImageWorker

from .conftest import Library, sign_in

XMP = b"""<x:xmpmeta xmlns:x="adobe:ns:meta/">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="4"
    xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:subject><rdf:Bag><rdf:li>Zoo</rdf:li><rdf:li>Oma</rdf:li></rdf:Bag></dc:subject>
<dc:title><rdf:Alt><rdf:li xml:lang="x-default">Ein Tag</rdf:li></rdf:Alt></dc:title>
</rdf:Description></rdf:RDF></x:xmpmeta>"""


def save(path: Path, xmp: bytes = XMP) -> None:
    image = Image.new("RGB", (80, 60), "red")
    exif = image.getexif()
    exif[0x9C9B] = "Käthe im Zoo\0".encode("utf-16-le")
    block = exif.get_ifd(0x8769)
    block[0x829A] = 0.004
    block[0x829D] = 1.8
    block[0x8827] = 100
    block[0x927C] = b"\1\2 secret of the maker"
    block[0x9286] = b"ASCII\0\0\0<b>hi</b>"
    exif.get_ifd(0x8825)[29] = "2027:08:14"
    caption = "Straße".encode("cp1252")
    iptc = b"\x1c\x02\x78" + len(caption).to_bytes(2, "big") + caption
    image.save(path, exif=exif, xmp=xmp, comment=b"hallo")
    block8 = b"Photoshop 3.0\0" + b"8BIM\x04\x04\0\0" + len(iptc).to_bytes(4, "big") + iptc + b"\0"
    written = path.read_bytes()
    size = (len(block8) + 2).to_bytes(2, "big")
    path.write_bytes(written[:2] + b"\xff\xed" + size + block8 + written[2:])


def test_all_blocks_are_read(tmp_path: Path) -> None:
    save(tmp_path / "a.jpg")
    found = details(tmp_path / "a.jpg")
    assert ("EXIF", "XPTitle", "Käthe im Zoo") in found
    assert ("EXIF", "ExposureTime", "0.004") in found
    assert ("EXIF", "UserComment", "<b>hi</b>") in found
    assert ("GPS", "GPSDateStamp", "2027:08:14") in found
    assert ("IPTC", "Caption-Abstract", "Straße") in found
    assert ("XMP", "Rating", "4") in found
    assert ("XMP", "subject", "Zoo, Oma") in found
    assert ("XMP", "title", "Ein Tag") in found
    assert ("Datei", "Comment", "hallo") in found
    assert "MakerNote" not in {name for _, name, _ in found}


@pytest.mark.parametrize(
    "xmp",
    [
        b"<broken",
        b'<!DOCTYPE a [<!ENTITY b "bomb">]><a>&b;</a>',
        b'<!DOCTYPE a [<!ENTITY b SYSTEM "file:///etc/hostname">]><a>&b;</a>',
    ],
)
def test_bad_blocks_do_not_hide_others(tmp_path: Path, xmp: bytes) -> None:
    save(tmp_path / "a.jpg", xmp)
    found = details(tmp_path / "a.jpg")
    assert ("EXIF", "FNumber", "1.8") in found
    assert not [entry for entry in found if entry[0] == "XMP"]
    (tmp_path / "b.jpg").write_bytes(b"no picture")
    assert details(tmp_path / "b.jpg") == []


def test_the_app_shows_all_metadata(
    client: TestClient, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = library.photos / "gemeinsam" / "20010203_Zoo" / "a.jpg"
    path.parent.mkdir()
    save(path)
    run(library.config)
    sign_in(client, "ben")
    [photo] = client.get("/api/years/2001").json()["photos"]
    info = client.get(f"/api/photos/{photo[0]}/info").json()
    assert ["XMP", "subject", "Zoo, Oma"] in info["metadata"]
    assert "sha256" not in info

    def refuse(worker: ImageWorker, path: Path) -> None:
        raise AssertionError("Known files must not be read again")

    monkeypatch.setattr(ImageWorker, "details", refuse)
    run(library.config)

    # Deleted files leave nothing behind.
    path.unlink()
    run(library.config)
    with closing(sqlite3.connect(library.config.library_dir / metadata.DATABASE)) as store:
        rows = store.execute("SELECT entries FROM metadata").fetchall()
    assert rows
    assert all("Zoo, Oma" not in row[0] for row in rows)
