import hashlib
import random
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.config import Config, ConfigError, Faces, parse_config
from picstead.library import DATABASE
from picstead.nightly import faces
from picstead.nightly.clusters import cluster, similar_groups
from picstead.nightly.corrections import Example, divide
from picstead.nightly.facemodel import Face, _similarity, overlap
from picstead.nightly.run import run
from picstead.run_status import FACE_EXAMPLES
from picstead.service import accounts
from picstead.service.app import create_app

from .conftest import GUARD, PASSWORD, Library, sign_in

ANNA, BEN, STRANGER = (220, 40, 40), (40, 40, 220), (40, 200, 40)
# Looks so much like the first person that both end up in one group
DOUBLE = (220, 200, 40)
_FEATURES = {
    ANNA: (1.0, 0.0, 0.0, 0.0),
    BEN: (0.0, 1.0, 0.0, 0.0),
    STRANGER: (0.0, 0.0, 1.0, 0.0),
    DOUBLE: (0.8, 0.0, 0.0, 0.6),
}


class ColorFinder:
    """Takes a half of a picture in a certain color for the face of a person."""

    def __init__(self, move: float = 0.0) -> None:
        self.move = move

    def find(self, image: Image.Image, min_size: float) -> list[Face]:
        found = []
        for side in (0, 1):
            left = image.width // 2 * side
            half = image.crop((left, 0, left + image.width // 2, image.height))
            color = half.convert("RGB").resize((1, 1)).getpixel((0, 0))
            assert isinstance(color, tuple)
            for known, looks in _FEATURES.items():
                if max(abs(a - b) for a, b in zip(color, known, strict=True)) < 12:
                    features = np.array(looks, np.float32)
                    box = (side / 2 + 0.1 + self.move, 0.2, 0.3, 0.6)
                    found.append(Face(box, 0.9, 100 + image.width / 100, features))
        return found


def use(monkeypatch: pytest.MonkeyPatch, name: str = "a", move: float = 0.0) -> None:
    def load(*_: object) -> tuple[str, float, Callable[[], ColorFinder]]:
        return name, 0.5, lambda: ColorFinder(move)

    monkeypatch.setattr(faces, "_load", load)


def picture(path: Path, left: tuple[int, int, int], right: tuple[int, int, int]) -> None:
    path.parent.mkdir(exist_ok=True)
    image = Image.new("RGB", (400, 200), left)
    image.paste(right, (200, 0, 400, 200))
    # Different contents, so that these are no duplicates
    image.putpixel((0, 0), tuple(hashlib.sha256(str(path).encode()).digest()[:3]))
    image.save(path)


@pytest.fixture
def album(library: Library, models_here: None, monkeypatch: pytest.MonkeyPatch) -> Library:
    use(monkeypatch)
    shared = library.photos / "shared" / "Leute"
    black = (0, 0, 0)
    for number in range(4):
        picture(shared / f"a{number}.png", ANNA, black)
        picture(shared / f"b{number}.png", black, BEN)
    picture(shared / "both.png", ANNA, BEN)
    picture(shared / "once.png", STRANGER, black)
    for number in range(3):
        picture(library.photos / "private-anna" / f"p{number}.png", ANNA, black)
    config = replace(library.config, faces=Faces())
    run(config)
    return replace(library, config=config)


def open_app(config: Config) -> TestClient:
    with closing(accounts.open_accounts(config.service_dir)) as connection:
        for user in ("anna", "ben"):
            if user not in accounts.list_users(connection):
                accounts.add_user(connection, user, PASSWORD)
    return TestClient(create_app(config), base_url="https://testserver", headers=GUARD)


def change(client: TestClient, **how: Any) -> str:
    id = random.randbytes(16).hex()
    answer = client.post("/api/people", json={"id": id, **how})
    assert answer.status_code == 204, answer.text
    return id


def people(client: TestClient) -> dict[str, int]:
    found = client.get("/api/people").json()["people"]
    return {person["name"]: person["photos"] for person in found}


def groups(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/people").json()["groups"]
    return found


def showing(client: TestClient, **parameters: str) -> int:
    return int(client.get("/api/search", params=parameters).json()["total"])


def test_names_for_groups(album: Library) -> None:
    with open_app(album.config) as client:
        sign_in(client, "ben")
        first, second = groups(client)
        assert (first["photos"], second["photos"]) == (5, 5)
        assert client.get(f"/api/faces/{first['faces'][0]}").headers["Content-Type"] == "image/jpeg"

        change(client, faces=first["faces"][:2], whole=True, name=" Oma  Käthe")
        assert people(client) == {"Oma Käthe": 5}
        assert len(groups(client)) == 1
        assert showing(client, person="oma käthe") == 5
        assert showing(client, q="kaethe") == 5
        assert showing(client, q="käthe", person="Ben") == 0
        assert client.get("/api/suggestions").json()["people"] == ["Oma Käthe"]

        hidden = change(client, faces=second["faces"], whole=True)
        assert groups(client) == []
        change(client, undo=hidden)
        [again] = groups(client)
        assert again["photos"] == 5

        change(client, faces=again["faces"][:1], whole=True, name="Opa")
        renamed = change(client, person="opa", name="Ben")
        assert people(client) == {"Ben": 5, "Oma Käthe": 5}
        # A second name for the group replaces the first one.
        change(client, faces=second["faces"][-1:], whole=True, name="Uwe")
        assert people(client) == {"Oma Käthe": 5, "Uwe": 5}
        assert renamed


def test_all_faces_of_a_person(album: Library) -> None:
    def faces_of(name: str) -> list[str]:
        found: list[str] = client.get("/api/people/faces", params={"name": name}).json()
        return found

    with open_app(album.config) as client:
        sign_in(client, "ben")
        first, second = groups(client)
        change(client, faces=first["faces"], whole=True, name="Eins")
        change(client, faces=second["faces"], whole=True, name="Zwei")
        assert set(faces_of("eins")) == set(first["faces"])
        # One face of the other group got the wrong name. It comes last.
        wrong = second["faces"][0]
        change(client, faces=[wrong], name="Eins")
        assert len(faces_of("Eins")) == 6
        assert faces_of("Eins")[-1] == wrong
        taken = change(client, faces=[wrong, first["faces"][0]], name="Drei")
        assert set(faces_of("Drei")) == {wrong, first["faces"][0]}
        assert len(faces_of("Eins")) == 4
        change(client, undo=taken)
        assert len(faces_of("Eins")) == 6
        photo = wrong.split("-")[0]
        body = {"id": random.randbytes(16).hex(), "photo": photo, "field": "trash", "value": 1}
        # Whether the photo counts as a version of another one depends on the folder of the test.
        answer = client.post("/api/changes", json={**body, "last_copy": True})
        assert answer.status_code == 204
        assert wrong not in faces_of("Eins")
        assert faces_of("Niemand") == []


def test_corrections_count_for_one_photo(album: Library) -> None:
    with open_app(album.config) as client:
        sign_in(client, "ben")
        for group, name in zip(groups(client), ("Eins", "Zwei"), strict=True):
            change(client, faces=group["faces"], whole=True, name=name)
        photos = {
            photo[0]: client.get(f"/api/photos/{photo[0]}/info").json()
            for photo in client.get("/api/search", params={"person": "Eins"}).json()["photos"]
        }
        [(photo, info)] = [item for item in photos.items() if item[1]["name"] == "both.png"]
        assert {face["name"] for face in info["faces"]} == {"Eins", "Zwei"}
        assert not any(face["whole"] for face in info["faces"])
        for left, top, width, height in (face["box"] for face in info["faces"]):
            assert 0 <= left < left + width <= 100
            assert 0 <= top < top + height <= 100

        wrong = change(client, person="Eins", photos=[photo])
        assert people(client) == {"Eins": 4, "Zwei": 5}
        assert showing(client, person="Eins") == 4
        [face] = [
            face
            for face in client.get(f"/api/photos/{photo}/info").json()["faces"]
            if face["name"] is None
        ]
        change(client, faces=[face["id"]], name="Drei")
        assert people(client) == {"Drei": 1, "Eins": 4, "Zwei": 5}
        change(client, undo=wrong)
        assert people(client) == {"Eins": 5, "Zwei": 5}


def test_private_faces_stay_private(album: Library) -> None:
    with open_app(album.config) as client:
        sign_in(client, "anna")
        assert sorted(group["photos"] for group in groups(client)) == [3, 5, 5]
        [private] = [group for group in groups(client) if group["photos"] == 3]
        change(client, faces=private["faces"], whole=True, name="Geheim")

        sign_in(client, "ben")
        assert people(client) == {}
        assert showing(client, person="Geheim") == showing(client, q="geheim") == 0
        face = private["faces"][0]
        assert client.get(f"/api/faces/{face}").status_code == 404
        body = {"id": random.randbytes(16).hex(), "faces": [face], "name": "X"}
        assert client.post("/api/people", json=body).status_code == 404
        # The name of somebody else's person changes nothing.
        change(client, person="Geheim", name="X")
        sign_in(client, "anna")
        assert people(client) == {"Geheim": 3}


def test_changes_are_checked(album: Library) -> None:
    with open_app(album.config) as client:
        sign_in(client, "ben")
        face = groups(client)[0]["faces"][0]
        wrong: list[dict[str, Any]] = [
            {},
            {"name": "X"},
            {"faces": [face], "name": " "},
            {"faces": [face], "person": "X", "name": "Y"},
            {"person": "X"},
            {"person": "X", "name": "Y", "photos": ["a"]},
            {"faces": ["../../x-1-1"], "name": "X"},
            {"faces": [face], "name": "X", "id": "short"},
        ]
        for body in wrong:
            answer = client.post("/api/people", json={"id": "0" * 32, **body})
            assert answer.status_code == 422, body


def test_names_survive_another_model(album: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    config = album.config
    with open_app(config) as client:
        sign_in(client, "ben")
        first, second = groups(client)
        change(client, faces=first["faces"][:1], whole=True, name="Eins")
        change(client, faces=second["faces"][:1], whole=True, name="Zwei")
        use(monkeypatch, "b", move=0.03)
        run(config)
        assert people(client) == {"Eins": 5, "Zwei": 5}
        # Although the entry belongs to a slightly different place
        change(client, person="Eins", name="Drei")
        assert people(client) == {"Drei": 5, "Zwei": 5}


def test_switched_off(album: Library) -> None:
    assert (album.config.library_dir / faces.DATABASE).exists()
    config = replace(album.config, faces=None)
    run(config)
    assert not (album.config.library_dir / faces.DATABASE).exists()
    with open_app(config) as client:
        sign_in(client, "ben")
        answer = client.get("/api/people").json()
        assert answer == {"enabled": False, "people": [], "total": 0, "groups": []}


def test_a_missing_model_does_not_stop_the_run(library: Library) -> None:
    assert run(replace(library.config, faces=Faces())) == "ok"


def test_settings() -> None:
    raw: dict[str, Any] = {
        "storage": {"library": "l", "service": "s"},
        "areas": [{"id": "a", "name": "A", "path": "p", "members": []}],
    }
    base = Path.cwd()
    assert parse_config(raw, base).faces is None
    assert parse_config({**raw, "faces": {"enabled": True}}, base).faces == Faces()
    own = {"enabled": True, "recognizer": "m.onnx", "same": 0.4, "mean": 127.5, "scale": 127.5}
    assert parse_config({**raw, "faces": own}, base).faces == Faces(
        recognizer=base / "m.onnx", same=0.4, mean=127.5, scale=127.5
    )
    for wrong in ({"minutes": 0}, {"same": 1.5}, {"scale": 0.0}, {"model": "x"}):
        with pytest.raises(ConfigError):
            parse_config({**raw, "faces": wrong}, base)


@pytest.fixture
def mistaken(album: Library) -> Library:
    """Two people in one group"""
    for number in range(3):
        # Different backgrounds, so that these do not count as versions of one photo
        gray = (number * 60,) * 3
        picture(album.photos / "shared" / "Leute" / f"c{number}.png", DOUBLE, gray)
    settings = album.folder / "settings"
    settings.mkdir(exist_ok=True)
    config = replace(album.config, settings_dir=settings)
    run(config)
    return replace(album, config=config)


def face_in(library: Library, client: TestClient, name: str) -> dict[str, Any]:
    """The only face in a shared photo"""
    with closing(sqlite3.connect(library.config.library_dir / DATABASE)) as connection:
        query = "SELECT id FROM photo WHERE area = 'shared' AND path = ?"
        [photo] = connection.execute(query, (f"Leute/{name}.png",)).fetchone()
    [face] = client.get(f"/api/photos/{photo}/info").json()["faces"]
    found: dict[str, Any] = face
    return found


def test_corrections_teach_the_next_run(mistaken: Library) -> None:
    with open_app(mistaken.config) as client:
        sign_in(client, "ben")
        [large] = [group for group in groups(client) if group["photos"] == 8]
        face = face_in(mistaken, client, "c0")
        other = face_in(mistaken, client, "a0")
        change(client, faces=[other["id"]], whole=True, name="Anna")
        assert people(client) == {"Anna": 8}
        change(client, faces=[face["id"]], name="Carla")
        assert people(client) == {"Anna": 7, "Carla": 1}
        text = (mistaken.folder / "settings" / FACE_EXAMPLES).read_text()
        assert "Carla" not in text and "Anna" not in text

        picture(mistaken.photos / "shared" / "Leute" / "c9.png", DOUBLE, (0, 0, 0))
        run(mistaken.config)
        assert people(client) == {"Anna": 5, "Carla": 4}
        assert face_in(mistaken, client, "c9")["name"] == "Carla"
        # Nobody has to be told that these look alike.
        assert not any("Anna" in group["similar"] for group in groups(client))

        # Those that followed the correction do so again, and the run divides nothing anymore.
        change(client, faces=[face["id"]], whole=False, name="Anna")
        assert people(client) == {"Anna": 9}
        run(mistaken.config)
        assert people(client) == {"Anna": 9}
        assert large["photos"] == 8


def test_not_this_person_teaches_the_next_run(mistaken: Library) -> None:
    with open_app(mistaken.config) as client:
        sign_in(client, "ben")
        anna = face_in(mistaken, client, "a0")["id"]
        change(client, faces=[anna], whole=True, name="Anna")
        change(client, faces=[face_in(mistaken, client, "c0")["id"]], name=None)
        run(mistaken.config)
        assert people(client) == {"Anna": 5}
        assert face_in(mistaken, client, "c1")["name"] is None


def test_corrections_in_private_stay_private(mistaken: Library) -> None:
    with open_app(mistaken.config) as client:
        sign_in(client, "anna")
        shared = face_in(mistaken, client, "a0")["id"]
        change(client, faces=[shared], whole=True, name="Anna")
        face = face_in(mistaken, client, "c0")["id"]
        change(client, faces=[face], name="Carla")
        run(mistaken.config)
        assert people(client)["Carla"] == 3
        id = random.randbytes(16).hex()
        body = {"id": id, "photos": [face.split("-")[0]], "area": "private-anna"}
        assert client.post("/api/areas", json=body).status_code == 200
        # Only the photo in the private area gets the new name.
        change(client, faces=[face], name="Geheim")
        sign_in(client, "ben")
        assert people(client) == {"Anna": 5, "Carla": 2}
        run(mistaken.config)
        assert "Geheim" not in people(client)
        assert people(client)["Carla"] == 2


def test_damaged_corrections_are_left_out(
    mistaken: Library, caplog: pytest.LogCaptureFixture
) -> None:
    file = mistaken.folder / "settings" / FACE_EXAMPLES
    for text in ("{", "[]", '{"faces": [{"photo": "x"}]}', '{"faces": [3]}'):
        caplog.clear()
        file.write_text(text)
        run(mistaken.config)
        assert "Corrected faces are left out" in caplog.text
    with open_app(mistaken.config) as client:
        sign_in(client, "ben")
        assert [group["photos"] for group in groups(client)] == [8, 5]


def unit(rows: Any) -> Any:
    return (rows / np.linalg.norm(rows, axis=-1, keepdims=True)).astype(np.float32)


def test_dividing_groups() -> None:
    rng = np.random.default_rng(1)
    common = unit(rng.normal(size=128))
    # Three people who look alike, in one group
    centers = unit(common + 0.75 * unit(rng.normal(size=(3, 128))))
    true = np.repeat([0, 1, 2], [200, 60, 12])
    features = unit(centers[true] + 0.7 * unit(rng.normal(size=(272, 128))))
    one = [0] * 272

    def shares(examples: dict[int, Example]) -> list[list[int]]:
        found = np.array(divide(features, one, examples, 0.45).groups)
        return [np.bincount(found[true == person], minlength=3).tolist() for person in range(3)]

    # One name, or a name and a correction that agree: nothing changes.
    assert divide(features, one, {}, 0.45).groups == one
    assert divide(features, one, {0: Example(whole=(7,))}, 0.45).groups == one
    agreeing = {0: Example(whole=(7,)), 5: Example(single=(7,))}
    assert divide(features, one, agreeing, 0.45).groups == one

    # A few corrections bring most faces of this person, and nobody else leaves.
    corrected = {0: Example(whole=(7,)), **{n: Example(single=(8,)) for n in (260, 261, 262)}}
    [first, second, third] = shares(corrected)
    assert first == [200, 0, 0]
    assert second[1] <= 1
    assert third[1] >= 9
    found = divide(features, one, corrected, 0.45)
    assert found.taught == {1: [260, 261, 262]}

    # Two names for the group, although one has far fewer examples
    named = {0: Example(whole=(7,)), **{n: Example(whole=(8,)) for n in range(200, 209)}}
    [first, second, _] = shares(named)
    assert first[0] >= 195
    assert second[1] >= 57


def test_a_named_face_with_a_correction_keeps_the_name_of_the_group() -> None:
    features = unit(np.array([[1, 0.1], [1, 0], [1, 0.05], [1, 0.02]]))
    examples = {0: Example(whole=(1,), single=(2,))}
    # The name of the group is attached to the first face.
    assert divide(features, [4] * 4, examples, 0.45).groups[0] == 4


def test_groups_of_similar_faces() -> None:
    rng = np.random.default_rng(1)
    centers = unit(rng.normal(size=(6, 128)))
    true = np.repeat(np.arange(6), 50)
    features = unit(centers[true] + 0.8 * unit(rng.normal(size=(300, 128))))
    order = rng.permutation(300)
    found = cluster(features[order], 0.45)
    pairs = set(zip(found, true[order].tolist(), strict=True))
    assert len(pairs) == len(set(found)) == 6
    assert cluster(features[:0], 0.45) == []
    assert cluster(features[:1], 0.45) == [0]

    near = unit(np.stack([centers[0], centers[0] + 1.5 * centers[1], centers[2]]))
    assert [pair[:2] for pair in similar_groups(near, [5, 7, 9], 0.3, 2)] == [(5, 7), (7, 5)]


def test_faces_are_turned_upright() -> None:
    source = np.array([[0, 0], [10, 0], [5, 5], [0, 10], [10, 10]], np.float32)
    turned = np.stack([20 - 2 * source[:, 1], 30 + 2 * source[:, 0]], 1).astype(np.float32)
    matrix = _similarity(source, turned)
    assert np.allclose(matrix, [[0, -2, 20], [2, 0, 30]], atol=1e-4)
    assert overlap((0, 0, 2, 2), (1, 0, 2, 2)) == pytest.approx(1 / 3)
    assert overlap((0, 0, 1, 1), (2, 2, 1, 1)) == 0


def raw_face(library: Library, client: TestClient, name: str) -> dict[str, Any]:
    photo = face_in(library, client, name)["id"].split("-")[0]
    answer = client.get(f"/api/photos/{photo}/raw").json()["faces"]
    assert answer["same"] == 0.5
    [face] = answer["found"]
    found: dict[str, Any] = face
    return found


def test_raw_data_says_why_a_face_has_its_name(mistaken: Library) -> None:
    with open_app(mistaken.config) as client:
        sign_in(client, "ben")
        face = raw_face(mistaken, client, "a0")
        assert (face["name"], face["namedBy"]) == (None, None)
        assert (face["score"], face["size"]) == (0.9, 104)
        # Four equal faces and three that are similar
        assert face["likeness"] == pytest.approx((4 + 3 * 0.8) / 7, abs=0.001)
        assert face["group"]["photos"] == 8
        [near] = face["near"]
        assert (near["name"], near["photos"], near["likeness"]) == (None, 5, 0)

        change(client, faces=[face["id"]], whole=True, name="Anna")
        assert raw_face(mistaken, client, "a1")["namedBy"] == "group"
        other = raw_face(mistaken, client, "c0")
        change(client, faces=[other["id"]], name="Carla")
        assert raw_face(mistaken, client, "c0")["namedBy"] == "face"

        run(mistaken.config)
        learned = raw_face(mistaken, client, "c1")
        assert (learned["name"], learned["namedBy"]) == ("Carla", "learned")
        assert learned["likeness"] == 1
        assert (learned["near"][0]["name"], learned["near"][0]["likeness"]) == ("Anna", 0.8)

        # A face without others like it has nothing to compare with.
        assert raw_face(mistaken, client, "once")["likeness"] is None


def test_raw_data_respects_areas(album: Library) -> None:
    with open_app(album.config) as client:
        sign_in(client, "anna")
        [private] = [group for group in groups(client) if group["photos"] == 3]
        address = f"/api/photos/{private['faces'][0].split('-')[0]}/raw"
        # Faces of other areas are not even compared.
        assert client.get(address).json()["faces"]["found"][0]["near"] == []
        sign_in(client, "ben")
        assert client.get(address).status_code == 404

        run(replace(album.config, faces=None))
        sign_in(client, "anna")
        assert client.get(address).json() == {"faces": None}
