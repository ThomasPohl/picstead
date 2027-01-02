import random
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

    here, close, far, later = photos("shared")[:4]
    private = photos("private-anna")[0]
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
        "/api/areas", json={"id": "b" * 32, "photos": [later], "area": "private-anna"}
    )
    assert answer.status_code == 200, answer.text
    assert info(later)["place"] not in ("Mühle", "Hof")

    # Without a photo that has it by hand, the place is gone.
    change(client, undo=first)
    assert total("hof") == 0

    # The position of a neighboring town is not exact enough.
    change(client, 422, photos=[here], new={"name": "Hof", "near": 1, "radius": 1000})
    change(client, 422, photos=[here], new={"name": "Hof", **spot, "radius": 1})


def test_own_places_can_be_changed(library: Library, client: TestClient) -> None:
    run(library.config)
    sign_in(client, "anna")
    shared = [
        photo[0] for photo in client.get("/api/search?area=shared&media=image").json()["photos"]
    ]
    private = client.get("/api/search?area=private-anna&media=image").json()["photos"][0][0]
    here, close = shared[:2]
    place_at(library, {here: (50.9, 7.0), close: (50.901, 7.0), private: (50.9, 7.0)})

    def info(photo: str) -> dict[str, Any]:
        found: dict[str, Any] = client.get(f"/api/photos/{photo}/info").json()
        return found

    def own() -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = client.get("/api/places/own").json()
        return found

    def save(town: int, status: int = 204, **body: Any) -> None:
        body = {"id": random.randbytes(16).hex(), **body}
        assert client.post(f"/api/places/own/{town}", json=body).status_code == status

    spot = {"latitude": 50.9, "longitude": 7.0}
    change(client, photos=[here], new={"name": "Home", **spot, "radius": 200})
    [place] = own()
    assert (place["name"], place["near"], place["radius"]) == ("Home", "Köln", 200)
    assert (place["areas"], place["photos"]) == (["shared"], 2)
    assert (info(close)["place"], info(close)["placeNear"]) == ("Home", "Köln")
    # The town around it still finds the photos.
    found = client.get("/api/search?q=köln").json()["photos"]
    assert {here, close} <= {photo[0] for photo in found}

    town = place["id"]
    save(town, name="Grandma", radius=100, areas=["shared", "private-anna"])
    assert info(here)["place"] == info(private)["place"] == "Grandma"
    assert info(close)["place"] == "Köln"
    assert client.get("/api/search?q=home").json()["total"] == 0

    # It does not depend on the photo that it was made for.
    change(client, photos=[here], town=1)
    assert info(private)["place"] == "Grandma"

    sign_in(client, "ben")
    save(town, 404, name="Ben", radius=100, areas=["private-anna"])
    save(town, 422, name=" ", areas=["shared"])
    save(town, 422, name="Ben")
    save(town, name="Ben", radius=500, areas=["shared"])
    assert info(close)["place"] == "Ben"
    save(town)
    assert own() == []
    assert info(close)["place"] == "Köln"
    save(town, 404)
    # It still counts where Ben sees nothing.
    sign_in(client, "anna")
    assert [(place["name"], place["areas"]) for place in own()] == [("Ben", ["private-anna"])]
