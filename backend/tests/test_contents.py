import hashlib
import json
from collections.abc import Sequence
from dataclasses import replace
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.config import Contents
from picstead.nightly import contents
from picstead.nightly.models import FOLDER, Model, ModelError, download, find
from picstead.nightly.run import run
from picstead.service.search import known_word

from .conftest import Library, sign_in

DATA = resources.files("picstead").joinpath("data")
WORDS: list[dict[str, Any]] = json.loads(DATA.joinpath("words.json").read_text("utf-8"))


class OneWord:
    """Describes every picture exactly like a word, red ones as a dog, others as a beach."""

    calls = 0

    def describe(self, images: Sequence[Image.Image]) -> Any:
        OneWord.calls += len(images)
        with DATA.joinpath("words.npy").open("rb") as file:
            table = np.load(file).astype(np.float32)[:, :-1]
        names = [word["name"] for word in WORDS]
        rows = []
        for image in images:
            pixel = image.resize((1, 1)).getpixel((0, 0))
            assert isinstance(pixel, tuple)
            row = table[names.index("Hund" if pixel[0] > 200 and pixel[1] < 60 else "Strand")]
            rows.append(row / np.linalg.norm(row))
        return np.stack(rows)


@pytest.fixture
def shown(library: Library, models_here: None, monkeypatch: pytest.MonkeyPatch) -> Library:
    monkeypatch.setattr(contents, "_load", lambda _: ("a", OneWord))
    monkeypatch.setattr(OneWord, "calls", 0)
    for area in ("shared", "private-anna"):
        Image.new("RGB", (40, 30), (240, 20, 20)).save(library.photos / area / f"{area}.png")
    library = replace(library, config=replace(library.config, contents=Contents()))
    run(library.config)
    return library


def test_words_find_photos(shown: Library, client: TestClient) -> None:
    def total(**parameters: str) -> int:
        return int(client.get("/api/search", params=parameters).json()["total"])

    sign_in(client, "ben")
    [photo] = client.get("/api/search?q=hund").json()["photos"]
    info = client.get(f"/api/photos/{photo[0]}/info").json()
    assert info["name"] == "shared.png"
    assert "Hund" in info["contents"]
    assert total(q="Hunde") == total(q="welpe") == 1
    assert total(q="dogs") == total(q="puppy") == 1
    assert total(q="Hund Strand") == 0
    assert total(q="Strand") > 1
    assert "Strand" in client.get("/api/suggestions").json()["contents"]
    sign_in(client, "anna")
    assert total(q="hund") == 2

    before = OneWord.calls
    run(shown.config)
    assert OneWord.calls == before  # everything is known already
    run(replace(shown.config, contents=None))
    assert not (shown.config.library_dir / contents.DATABASE).exists()
    assert total(q="hund") == 0
    assert client.get("/api/suggestions").json()["contents"] == []


def test_words_match_with_short_endings() -> None:
    search = " eis bahnhof hunde mohn hai"
    assert known_word(search, "hund")
    assert known_word(search, "hunde")
    assert not known_word(search, "hun d")
    assert not known_word(search, "ei")
    assert not known_word(search, "bahn")


def test_the_list_of_words_is_complete() -> None:
    with DATA.joinpath("words.npy").open("rb") as file:
        table = np.load(file, allow_pickle=False)
    assert table.shape == (len(WORDS), 513)
    assert len({word["name"] for word in WORDS}) == len(WORDS)
    assert np.isfinite(table).all()
    lines = (Path(__file__).parents[1] / "tools" / "words.txt").read_text("utf-8").splitlines()
    parts = [line.split(" | ")[:2] for line in lines if line and not line.startswith("#")]
    assert parts == [
        [", ".join([word["name"], *word["others"]]), ", ".join(word["english"])] for word in WORDS
    ]


def test_a_missing_model_does_not_stop_the_run(library: Library) -> None:
    assert run(replace(library.config, contents=Contents())) == "ok"


def test_only_the_expected_models_are_stored(tmp_path: Path) -> None:
    model = Model("https://example.org/x", hashlib.sha256(b"right").hexdigest(), "x.onnx")
    with pytest.raises(ModelError, match="missing"):
        find(tmp_path, model)
    with pytest.raises(ModelError, match="expected"):
        download(tmp_path, [model], get=lambda _: [b"wrong"])
    assert list((tmp_path / FOLDER).iterdir()) == []
    assert download(tmp_path, [model], get=lambda _: [b"ri", b"ght"]) == 1
    assert download(tmp_path, [model], get=lambda _: [b"wrong"]) == 0
    path = find(tmp_path, model)
    path.write_bytes(b"damaged")
    with pytest.raises(ModelError, match="damaged"):
        find(tmp_path, model)
