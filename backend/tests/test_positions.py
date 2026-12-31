from typing import Any

from fastapi.testclient import TestClient

from picstead.nightly.run import run

from .conftest import Library, sign_in


def test_positions_and_photos_on_a_part_of_the_map(client: TestClient, library: Library) -> None:
    run(library.config)

    def positions() -> list[list[Any]]:
        found: list[list[Any]] = client.get("/api/positions").json()["positions"]
        return found

    def search(box: str) -> list[list[Any]]:
        found: list[list[Any]] = client.get("/api/search", params={"box": box}).json()["photos"]
        return found

    sign_in(client, "anna")
    everything = positions()
    located = [entry for entry in library.manifest() if entry["latitude"] is not None]
    assert sum(count for _, _, count, _ in everything) >= len(located) - 1  # one is damaged
    for west, south, count, newest in everything:
        edge = 0.02
        box = f"{west - edge:.4f},{south - edge:.4f},{west + edge:.4f},{south + edge:.4f}"
        photos = [photo[0] for photo in search(box)]
        assert newest in photos
        assert len(photos) >= count
    assert search("-1,-1,1,1") == []
    assert client.get("/api/search?box=1,2,3").status_code == 422
    assert client.get("/api/search?box=1,2,3,x").status_code == 422

    # Nobody learns where private photos were taken.
    sign_in(client, "ben")
    assert sum(entry[2] for entry in positions()) < sum(entry[2] for entry in everything)
    visible = {photo[0] for photo in search("-180,-90,180,90")}
    assert {entry[3] for entry in positions()} <= visible
