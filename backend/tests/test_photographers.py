import random
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead.library import open_library
from picstead.nightly.run import run
from picstead.service.photographers import Owner

from .conftest import Library, sign_in


@pytest.fixture
def camera(library: Library) -> str:
    """Three photos of the shared area and one private one get the same camera."""
    run(library.config)
    with closing(open_library(library.config.library_dir)) as connection:
        for area, days in (
            ("gemeinsam", ("2025-05-01T10:00:00", "2026-05-01T10:00:00", None)),
            ("privat-anna", ("2026-06-01T10:00:00",)),
        ):
            rows = connection.execute(
                "SELECT area, path FROM file WHERE area = ? AND camera IS NOT NULL LIMIT ?",
                (area, len(days)),
            ).fetchall()
            assert len(rows) == len(days)
            for row, day in zip(rows, days, strict=True):
                connection.execute(
                    "UPDATE file SET camera = 'Phone 1', taken_at = ? WHERE area = ? AND path = ?",
                    (day, *row),
                )
                connection.execute(
                    "DELETE FROM claim WHERE field = 'taken_at' AND area = ? AND path = ?", (*row,)
                )
        connection.execute(
            "INSERT INTO claim (area, path, field, source, value)"
            " SELECT area, path, 'photographer', 'exif', 'Studio' FROM file"
            " WHERE area = 'gemeinsam' AND camera = 'Phone 1'"
        )
    run(library.config)
    return "Phone 1"


def post(client: TestClient, what: str, **body: Any) -> str:
    id = random.randbytes(16).hex()
    answer = client.post(f"/api/{what}", json={"id": id, **body})
    assert answer.status_code == 204, answer.text
    return id


def photos(client: TestClient, **parameters: str) -> list[str]:
    found = client.get("/api/search", params=parameters).json()["photos"]
    return [photo[0] for photo in found]


def by(client: TestClient, photo: str) -> tuple[str, str] | None:
    found = client.get(f"/api/photos/{photo}/info").json()["photographer"]
    return (found["name"], found["source"]) if found else None


def test_owners_of_a_camera(client: TestClient, camera: str) -> None:
    sign_in(client, "ben")
    [undated] = photos(client, camera=camera, unknown="date")
    [new] = photos(client, camera=camera, q="2026")
    [old] = photos(client, camera=camera, q="2025")
    assert {by(client, photo) for photo in (undated, new, old)} == {("Studio", "exif")}

    first = post(
        client, "cameras", camera=camera, owners=[{"name": " Anna ", "until": "2025-12-31"}]
    )
    assert by(client, old) == ("Anna", "camera")
    assert by(client, new) == by(client, undated) == ("Studio", "exif")
    owners = [{"name": "Anna", "until": "2025-12-31"}, {"name": "Ben"}]
    second = post(client, "cameras", camera=camera, owners=owners)
    assert (by(client, old), by(client, new)) == (("Anna", "camera"), ("Ben", "camera"))
    assert by(client, undated) == ("Ben", "camera")
    assert photos(client, by="anna") == [old]
    assert set(photos(client, by="Ben")) == {new, undated}
    assert client.get("/api/suggestions").json()["photographers"] == ["Anna", "Ben", "Studio"]
    [found] = [row for row in client.get("/api/cameras").json() if row["camera"] == camera]
    assert (found["photos"], found["first"], found["last"]) == (3, "2025", "2026")
    assert [owner["name"] for owner in found["owners"]] == ["Anna", "Ben"]

    post(client, "cameras", undo=second)
    assert by(client, new) == ("Studio", "exif")
    post(client, "cameras", undo=first)
    assert by(client, old) == ("Studio", "exif")


def test_a_photo_can_differ_from_its_camera(client: TestClient, camera: str) -> None:
    sign_in(client, "ben")
    post(client, "cameras", camera=camera, owners=[{"name": "Anna"}])
    photo, *others = photos(client, camera=camera)
    first = post(client, "photographers", photos=[photo], name="Oma")
    assert by(client, photo) == ("Oma", "hand")
    assert photos(client, by="OMA") == [photo]
    assert set(photos(client, by="Anna")) == set(others)
    post(client, "photographers", photos=[photo], name=None)
    assert by(client, photo) == ("Anna", "camera")
    second = post(client, "photographers", photos=[photo], name="Opa")
    post(client, "photographers", undo=second)
    assert by(client, photo) == ("Anna", "camera")
    post(client, "photographers", undo=first)
    assert by(client, photo) == ("Anna", "camera")


def test_private_cameras_stay_private(client: TestClient, camera: str) -> None:
    sign_in(client, "ben")
    post(client, "cameras", camera=camera, owners=[{"name": "Ben"}])
    sign_in(client, "anna")
    [private] = photos(client, camera=camera, area="privat-anna")
    assert by(client, private) != ("Ben", "camera")
    change = post(client, "photographers", photos=[private], name="Geheim")
    assert "Geheim" in client.get("/api/suggestions").json()["photographers"]

    sign_in(client, "ben")
    assert "Geheim" not in client.get("/api/suggestions").json()["photographers"]
    assert photos(client, by="Geheim") == []
    post(client, "photographers", undo=change)  # changes nothing
    body = {"id": "a" * 32, "photos": [private], "name": "X"}
    assert client.post("/api/photographers", json=body).status_code == 404

    sign_in(client, "anna")
    assert by(client, private) == ("Geheim", "hand")
    both = post(client, "cameras", camera=camera, owners=[{"name": "Anna"}])
    sign_in(client, "ben")
    # Only the shared area goes back to the earlier owner.
    post(client, "cameras", undo=both)
    assert len(photos(client, by="Ben")) == 3


def test_changes_are_checked(client: TestClient, camera: str) -> None:
    sign_in(client, "ben")
    wrong: list[tuple[str, dict[str, Any]]] = [
        ("photographers", {"name": "X"}),
        ("photographers", {"photos": ["a"], "name": "  "}),
        ("photographers", {"undo": "b" * 32, "name": "X"}),
        ("cameras", {}),
        ("cameras", {"camera": camera, "owners": [{"name": ""}]}),
        ("cameras", {"camera": camera, "owners": [{"name": "X", "since": "2025-13-01"}]}),
        ("cameras", {"camera": camera, "owners": [{"name": "X", "since": "20250101"}]}),
        (
            "cameras",
            {
                "camera": camera,
                "owners": [{"name": "X", "since": "2025-02-01", "until": "2025-01-01"}],
            },
        ),
    ]
    for what, body in wrong:
        answer = client.post(f"/api/{what}", json={"id": "a" * 32, **body})
        assert answer.status_code == 422, body
    with pytest.raises(ValueError):
        Owner("X", since="gestern")
