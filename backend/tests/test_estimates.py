from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from picstead.albums import album_of
from picstead.estimates import estimate_places
from picstead.library import open_library
from picstead.nightly.run import run

from .conftest import Library, sign_in

HALLSTATT, WIEN, NOWHERE = 1, 2, 0
# Path, time, source of the time, camera, place
Photo = tuple[str, str, str | None, str | None, int | None]


def estimate(tmp_path: Path, *photos: Photo) -> list[int | None]:
    """The new places of all photos without one"""
    connection = open_library(tmp_path)
    for number, (path, taken_at, source, camera, place) in enumerate(photos):
        area, _, path = path.partition(":")
        album = album_of(area, path)
        connection.execute(
            "INSERT INTO timeline (id, area, taken_at, taken_source, camera, place, album, sha256,"
            " media, path, folders) VALUES (?, ?, ?, ?, ?, ?, ?, '', 'image', ?, '')",
            (str(number), area, taken_at, source, camera, place, album and album.id, path),
        )
    count = estimate_places(connection)
    rows = connection.execute("SELECT place, estimated FROM timeline ORDER BY CAST(id AS INTEGER)")
    found = [tuple(row) for row in rows]
    connection.close()
    assert sum(estimated for _, estimated in found) == count
    return [place for (place, _), photo in zip(found, photos, strict=True) if photo[4] is None]


def test_the_same_camera_shortly_before_or_after(tmp_path: Path) -> None:
    assert estimate(
        tmp_path,
        ("a:1.jpg", "2027-08-02T10:00:00", "exif", "Phone", HALLSTATT),
        ("a:2.jpg", "2027-08-02T12:59:00", "exif", "Phone", None),
        ("a:3.jpg", "2027-08-02T13:01:00", "exif", "Phone", None),  # too late
        ("a:4.jpg", "2027-08-02T10:01:00", "exif", "Other", None),
        ("a:5.jpg", "2027-08-02T10:01:00", "filename", "Phone", None),  # maybe received
        ("a:6.jpg", "2027-08-02", "exif", "Phone", None),
        ("b:7.jpg", "2027-08-02T10:01:00", "exif", "Phone", None),  # another area
        ("a:8.jpg", "2027-08-03T10:00:00", "exif", "Phone", WIEN),
        ("a:9.jpg", "2027-08-03T10:01:00", "exif", "Phone", HALLSTATT),
        ("a:10.jpg", "2027-08-03T10:02:00", "exif", "Phone", None),  # either of them
    ) == [HALLSTATT, None, None, None, None, None, None]


def test_the_same_event(tmp_path: Path) -> None:
    trip = "a:20270802_Urlaub/"
    assert estimate(
        tmp_path,
        (f"{trip}1.jpg", "2027-08-02T10:00:00", "exif", "Phone", HALLSTATT),
        (f"{trip}2.jpg", "2027-08-02T11:00:00", "exif", "Phone", HALLSTATT),
        (f"{trip}3.jpg", "2027-08-03T10:00:00", "exif", "Phone", WIEN),
        (f"{trip}4.jpg", "2027-08-03T11:00:00", "exif", "Phone", WIEN),
        (f"{trip}5.jpg", "2027-08-02T20:00:00", "exif", "Camera", None),
        (f"{trip}6.jpg", "2027-08-03", "folder", None, None),
        (f"{trip}7.jpg", "2027-08-04T10:00:00", "exif", "Camera", None),  # one of both
        (f"{trip}8.jpg", "0000-00", None, None, None),
        ("b:20270802_Urlaub/9.jpg", "2027-08-02T20:00:00", "exif", "Camera", None),
        ("a:Fest/1.jpg", "2020-01-01", "exif", None, WIEN),
        ("a:Fest/2.jpg", "2020-01-02", "exif", None, WIEN),
        ("a:Fest/3.jpg", "0000-00", None, None, None),
        ("a:Einer/1.jpg", "2020-01-01", "exif", None, WIEN),
        ("a:Einer/2.jpg", "2020-01-01", "exif", None, None),  # one photo is not enough
        ("a:Sammlung/1.jpg", "2020-01-01", "exif", None, WIEN),
        ("a:Sammlung/2.jpg", "2020-03-02", "exif", None, WIEN),
        ("a:Sammlung/3.jpg", "2020-01-02", "exif", None, None),  # not an event
        ("a:See/1.jpg", "2020-01-01", "exif", None, NOWHERE),
        ("a:See/2.jpg", "2020-01-01", "exif", None, NOWHERE),
        ("a:See/3.jpg", "2020-01-01", "exif", None, None),
    ) == [HALLSTATT, WIEN, None, None, None, WIEN, None, None, None]


def test_guesses_are_marked(library: Library, client: TestClient) -> None:
    run(library.config)
    with closing(open_library(library.config.library_dir)) as connection:
        [photo, name] = connection.execute(
            "SELECT timeline.id, place.name FROM timeline JOIN place ON place.id = place"
            " WHERE camera IS NOT NULL AND area = 'gemeinsam' LIMIT 1"
        ).fetchone()
        connection.execute(
            "UPDATE file SET latitude = NULL, longitude = NULL, place = NULL"
            " WHERE (area, path) = (SELECT area, path FROM photo WHERE id = ?)",
            (photo,),
        )
    run(library.config)
    sign_in(client, "ben")
    found = client.get("/api/search", params={"unknown": "guess"}).json()["photos"]
    assert [(row[0], row[6], row[10]) for row in found] == [(photo, name, 1)]
    info = client.get(f"/api/photos/{photo}/info").json()
    assert (info["place"], info["estimated"]) == (name, True)
