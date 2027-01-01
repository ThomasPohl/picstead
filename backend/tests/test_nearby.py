import sqlite3
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from picstead.library import DATABASE
from picstead.nightly.run import run

from .conftest import Library, sign_in
from .test_locations import change


def place_at(library: Library, spots: dict[str, tuple[float, float]]) -> None:
    """Moves photos to another position and publishes that."""
    with closing(sqlite3.connect(library.config.library_dir / DATABASE)) as connection:
        for photo, spot in spots.items():
            connection.execute(
                """UPDATE file SET latitude = ?, longitude = ?, place = NULL WHERE (area, path) =
                    (SELECT area, path FROM photo WHERE id = ?)""",
                (*spot, photo),
            )
        connection.commit()
    run(library.config)


def test_own_places_count_for_photos_around(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "anna")

    def photos(area: str) -> list[str]:
        found = client.get("/api/search", params={"area": area, "media": "image"}).json()
        return [photo[0] for photo in found["photos"]]

    def info(photo: str) -> dict[str, Any]:
        found: dict[str, Any] = client.get(f"/api/photos/{photo}/info").json()
        return found

    def total(query: str) -> int:
        return int(client.get("/api/search", params={"q": query}).json()["total"])

    here, close, far, later = photos("gemeinsam")[:4]
    private = photos("privat-anna")[0]
    spot = {"latitude": 30.0, "longitude": 20.0}
    place_at(
        library,
        {here: (30.0, 20.0), close: (30.005, 20.0), far: (30.0, 20.03), private: (30.0, 20.0)},
    )
    assert total("hof") == 0
    first = change(client, photos=[here], new={"name": "Hof", **spot, "radius": 1000})
    assert total("hof") == 2
    assert info(here)["placeByHand"] and not info(here)["placeNearby"]
    found = info(close)
    assert (found["place"], found["placeNearby"], found["estimated"]) == ("Hof", True, False)
    # Too far away, or in an area where nobody has used this place
    assert info(far)["place"] != "Hof"
    assert info(private)["place"] != "Hof"

    # New photos get it after the next run.
    place_at(library, {later: (30.0, 20.005)})
    assert info(later)["place"] == "Hof"

    # A closer one wins, and a town by hand wins over both.
    change(
        client,
        photos=[far],
        new={"name": "Mühle", "latitude": 30.0, "longitude": 20.006, "radius": 5000},
    )
    assert info(later)["place"] == "Mühle"
    assert info(close)["place"] == "Hof"
    change(client, photos=[close], town=1)
    assert info(close)["place"] == "Köln"

    # A photo in another area does not take the name with it.
    answer = client.post(
        "/api/areas", json={"id": "b" * 32, "photos": [later], "area": "privat-anna"}
    )
    assert answer.status_code == 200, answer.text
    assert info(later)["place"] not in ("Mühle", "Hof")

    # Without a photo that has it by hand, the place is gone.
    change(client, undo=first)
    assert total("hof") == 0

    # The position of a neighboring town is not exact enough.
    change(client, 422, photos=[here], new={"name": "Hof", "near": 1, "radius": 1000})
    change(client, 422, photos=[here], new={"name": "Hof", **spot, "radius": 1})
