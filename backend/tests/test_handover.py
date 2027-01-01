import json
import os
import shutil
import time
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from picstead.config import Contents, Faces, Helper
from picstead.library import open_snapshot
from picstead.nightly import analyzer, contents, faces, videos
from picstead.nightly.handover import Handover, hand_over, read_bundle
from picstead.nightly.run import run
from picstead.nightly.worker import ImageWorker

from .conftest import Library
from .test_contents import OneWord
from .test_people import use
from .test_videos import film

needs_ffmpeg = pytest.mark.skipif(not videos.available(), reason="FFmpeg is not installed")


@pytest.fixture
def pair(
    library: Library, tmp_path: Path, models_here: None, monkeypatch: pytest.MonkeyPatch
) -> tuple[Library, Library]:
    """A fast computer that already did everything, and the device that only has to fetch it"""
    use(monkeypatch)
    monkeypatch.setattr(contents, "_load", lambda _: ("a", OneWord))
    folder = tmp_path / "handover"
    folder.mkdir()
    both = replace(library.config, faces=Faces(), contents=Contents(), helper=Helper(folder))
    fast = Library(library.folder, replace(both, library_dir=tmp_path / "fast"))
    slow = Library(library.folder, both)
    return fast, slow


def work(fast: Library) -> int:
    assert run(replace(fast.config, helper=None)) == "ok"
    return hand_over(fast.config)


def tables(library: Library) -> dict[str, Any]:
    """Everything that should not depend on who did the work"""
    found = {}
    with open_snapshot(library.config.library_dir) as snapshot:
        assert snapshot
        for name, query in {
            "file": "SELECT * FROM file ORDER BY area, path",
            "claim": "SELECT * FROM claim ORDER BY area, path, field, source",
            "face": """SELECT path, x, y, width, height, quality FROM face JOIN photo
                ON photo.id = face.photo ORDER BY path, x""",
            "content": """SELECT path, word FROM content JOIN photo ON photo.id = photo
                ORDER BY path, word""",
        }.items():
            found[name] = [tuple(row) for row in snapshot.execute(query)]
    return found


def bundles(library: Library) -> list[Path]:
    assert library.config.helper
    return sorted(library.config.helper.folder.glob("*/*.zip"))


def test_same_result_without_the_work(
    pair: tuple[Library, Library], monkeypatch: pytest.MonkeyPatch
) -> None:
    fast, slow = pair
    new = work(fast)
    assert new == len(bundles(slow)) > 5
    assert hand_over(fast.config) == 0, "nothing new"
    expected = tables(fast)
    assert expected["face"] or expected["content"]

    def refuse(*_: object) -> None:
        raise AssertionError("This is the work of the helper")

    opened = []
    analyze = ImageWorker.analyze

    def count(self: ImageWorker, path: Path) -> analyzer.Facts:
        opened.append(path.name)
        return analyze(self, path)

    monkeypatch.setattr(ImageWorker, "analyze", count)
    monkeypatch.setattr(OneWord, "describe", refuse)
    monkeypatch.setattr(faces, "_faces", refuse)
    assert run(slow.config) == "ok"
    assert tables(slow) == expected
    damaged = {row[1] for row in expected["file"] if row[14]}
    assert all(any(path.endswith(name) for path in damaged) for name in opened)


def test_the_device_manages_without_the_helper(pair: tuple[Library, Library]) -> None:
    fast, slow = pair
    work(fast)
    assert slow.config.helper
    shutil.rmtree(slow.config.helper.folder)
    assert run(slow.config) == "ok"
    assert tables(slow) == tables(fast)


def test_models_can_be_left_to_the_helper(pair: tuple[Library, Library]) -> None:
    fast, slow = pair
    assert slow.config.helper
    config = replace(slow.config, helper=replace(slow.config.helper, only=True))
    assert run(config) == "ok"
    found = tables(slow)
    assert found["file"]
    assert not found["face"]
    assert not found["content"]
    work(fast)
    assert run(config) == "ok"
    assert tables(slow)["face"] == tables(fast)["face"]
    assert tables(slow)["content"] == tables(fast)["content"]


def rewrite(path: Path, name: str, content: bytes, how: int = zipfile.ZIP_STORED) -> None:
    with zipfile.ZipFile(path) as bundle:
        files = {entry: bundle.read(entry) for entry in bundle.namelist()}
    files[name] = content
    with zipfile.ZipFile(path, "w", how) as bundle:
        for entry, data in files.items():
            bundle.writestr(entry, data)


def facts_of(path: Path) -> dict[str, Any]:
    with zipfile.ZipFile(path) as bundle:
        facts: dict[str, Any] = json.loads(bundle.read("facts.json"))
    return facts


def test_manipulated_results_are_not_used(pair: tuple[Library, Library]) -> None:
    fast, slow = pair
    work(fast)
    expected = tables(fast)
    found = bundles(slow)
    facts = facts_of(found[0])
    for path, name, content in (
        (found[0], "facts.json", json.dumps({**facts, "color": "red;"}).encode()),
        (found[1], "facts.json", json.dumps({**facts, "latitude": 1e9, "longitude": 1}).encode()),
        (found[2], "tile.jpg", b"<svg onload=alert(1)>"),
        (found[3], "facts.json", json.dumps({**facts, "claims": [["x", "y", "z"]]}).encode()),
    ):
        rewrite(path, name, content)
        with pytest.raises((ValueError, OSError)):
            read_bundle(path)
    found[4].write_bytes(b"no zip")
    rewrite(found[5], "tile.jpg", b"0" * 10_000, zipfile.ZIP_DEFLATED)
    with pytest.raises(ValueError, match="not as expected"):
        read_bundle(found[5])
    for path in found[6:]:
        rewrite(path, "faces.json", json.dumps({"model": "a", "faces": [[1, 2]]}).encode())
        rewrite(path, "contents.json", json.dumps({"model": "a", "features": "AAAA"}).encode())
    assert run(slow.config) == "ok"
    assert tables(slow) == expected, "the device did it again itself"


def test_results_of_another_version_or_model_wait(pair: tuple[Library, Library]) -> None:
    fast, slow = pair
    work(fast)
    path = bundles(slow)[0]
    facts = facts_of(path)
    rewrite(path, "facts.json", json.dumps({**facts, "analyzer": 1}).encode())
    assert read_bundle(path) is None
    handed = Handover(slow.config)
    for path in bundles(slow):
        assert handed.faces(path.stem, "other model") is None
        assert handed.contents(path.stem, "other model", 1024) is None


def test_old_results_are_removed(pair: tuple[Library, Library]) -> None:
    fast, slow = pair
    work(fast)
    old, *rest = bundles(slow)
    foreign = old.with_name("notes.txt")
    foreign.write_text("mine", encoding="utf-8")
    past = time.time() - 40 * 86400
    for path in (old, foreign):
        os.utime(path, (past, past))
    assert hand_over(fast.config) == 0
    assert bundles(slow) == rest
    assert foreign.exists()
    assert hand_over(fast.config, again=True) == len(rest) + 1


@needs_ffmpeg
def test_converted_videos(pair: tuple[Library, Library], monkeypatch: pytest.MonkeyPatch) -> None:
    fast, slow = pair
    path = film(slow.photos / "gemeinsam" / "alt.avi", "-c:v", "mpeg4")
    past = time.time() - 1000
    os.utime(path, (past, past))
    work(fast)
    assert slow.config.helper
    [video] = slow.config.helper.folder.glob("*/*.mp4")

    def refuse(*_: object) -> None:
        raise AssertionError("This is the work of the helper")

    monkeypatch.setattr(videos, "_convert", refuse)
    assert run(slow.config) == "ok"
    [copy] = slow.config.library_dir.glob("previews/*/*.video.mp4")
    assert copy.read_bytes() == video.read_bytes()


def test_command(library: Library, capsys: pytest.CaptureFixture[str]) -> None:
    from picstead import cli

    file = library.folder / "config.toml"
    command = ["--config", str(file), "assist"]
    assert cli.main(command) == 1
    (library.folder / "out").mkdir()
    file.write_text('helper.folder = "out"\n' + file.read_text("utf-8"), encoding="utf-8")
    assert cli.main(command) == 0
    assert "Handed over the results for" in capsys.readouterr().out
