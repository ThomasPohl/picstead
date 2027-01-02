import random
from typing import Any

from fastapi.testclient import TestClient

from picstead.nightly.run import run

from .conftest import Library, sign_in


def change(
    client: TestClient, photos: list[str], tag: str, present: bool = True, id: str = ""
) -> Any:
    body = {
        "id": id or random.randbytes(16).hex(),
        "photos": photos,
        "tag": tag,
        "present": present,
    }
    answer = client.post("/api/tags", json=body)
    return answer.json()["changed"] if answer.status_code == 200 else answer.status_code


def found(client: TestClient, **parameters: str) -> set[str]:
    answer = client.get("/api/search", params=parameters).json()
    return {photo[0] for photo in answer["photos"]}


def test_tags(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "ben")
    first, second, third = sorted(found(client, media="image"))[:3]

    done = random.randbytes(16).hex()
    assert change(client, [first, second], " Oma  Käthe ", id=done) == [first, second]
    # Sent again after a lost answer
    assert change(client, [first, second], "Oma Käthe", id=done) == [first, second]
    # Only the new one, whatever the spelling
    assert change(client, [first, third], "oma käthe") == [third]
    assert change(client, [first], "Garten") == [first]
    tags = client.get("/api/suggestions").json()["tags"]
    assert [tag.casefold() for tag in tags] == ["garten", "oma käthe"]
    assert client.get(f"/api/photos/{first}/info").json()["tags"] == ["Garten", "Oma Käthe"]

    assert found(client, tag="OMA KÄTHE") == {first, second, third}
    assert found(client, tag="Oma") == set()
    for query in ("oma", "kath", "kaethe", "käthe oma"):
        assert found(client, q=query) >= {first, second, third}
    assert found(client, q="käthe", tag="garten") == {first}

    assert change(client, [first, second], "Garten", present=False) == [first]
    assert client.get("/api/suggestions").json()["tags"] in (["Oma Käthe"], ["oma käthe"])
    run(library.config)
    assert found(client, tag="Oma Käthe") == {first, second, third}


def test_tags_stay_in_their_area(client: TestClient, library: Library) -> None:
    run(library.config)
    sign_in(client, "anna")
    private = found(client, area="private-anna").pop()
    assert change(client, [private], "Geheim") == [private]
    assert change(client, [private], " \n ") == 422
    assert change(client, [private], "x" * 51) == 422
    assert change(client, [], "x") == 422
    assert client.get("/api/suggestions").json()["tags"] == ["Geheim"]

    sign_in(client, "ben")
    assert change(client, [private], "Geheim", present=False) == 404
    assert client.get("/api/suggestions").json()["tags"] == []
    assert found(client, tag="Geheim") == found(client, q="geheim") == set()
