import csv
import io
import shutil
from pathlib import Path

import pytest
from PIL import Image

from picstead.cli import main
from picstead.nightly.import_preview import PreviewError, compare, summary
from picstead.nightly.run import run

from .conftest import Library
from .test_review import scene


def save(path: Path, size: tuple[int, int], taken: str = "2001:02:03 12:00:00") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9003] = taken
    scene().resize(size).save(path, quality=80, exif=exif)


@pytest.fixture
def export(library: Library, tmp_path: Path) -> Path:
    shared = library.photos / "gemeinsam"
    save(shared / "2001" / "medium.jpg", (1000, 750))
    run(library.config)
    folder = tmp_path / "export"
    folder.mkdir()
    shutil.copy(shared / "2001" / "medium.jpg", folder / "a-same.jpg")
    save(folder / "b-small.jpg", (800, 600))
    save(folder / "c-large.jpg", (1600, 1200))
    save(folder / "d-later.jpg", (1600, 1200), "2001:02:03 12:00:05")
    save(folder / "e-later-small.jpg", (800, 600), "2001:02:03 12:00:05")
    shutil.copy(folder / "d-later.jpg", folder / "f-copy.jpg")
    (folder / "g-broken.jpg").write_bytes(b"nothing")
    (folder / "h.mp4").write_bytes(b"video")
    (folder / "metadata.json").write_text("{}")
    return folder


def test_what_an_import_would_bring(library: Library, export: Path) -> None:
    before = {path: path.stat().st_mtime_ns for path in export.iterdir()}
    checked = list(compare(library.config, export))
    assert [(one.path[2], one.result, one.same_as) for one in checked] == [
        ("a", "known", "gemeinsam/2001/medium.jpg"),
        ("b", "version", "gemeinsam/2001/medium.jpg"),
        ("c", "better", "gemeinsam/2001/medium.jpg"),
        ("d", "new", ""),
        ("e", "repeated", "./d-later.jpg"),
        ("f", "repeated", "./d-later.jpg"),
        ("g", "unreadable", ""),
        ("h", "new", ""),
    ]
    assert "2  new" in summary(checked)
    assert before == {path: path.stat().st_mtime_ns for path in export.iterdir()}


def test_command(library: Library, export: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = str(library.folder / "config.toml")
    assert main(["--config", config, "compare", str(export), "--csv"]) == 0
    out, err = capsys.readouterr()
    rows = list(csv.DictReader(io.StringIO(out.removeprefix("\ufeff")), delimiter=";"))
    assert len(rows) == 8
    assert rows[0]["same as"] == "gemeinsam/2001/medium.jpg"
    assert "already there" in err
    assert main(["--config", config, "compare", str(export / "missing")]) == 1


def test_only_other_folders(library: Library, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(PreviewError, match="picstead run"):
        compare(library.config, other)
    for folder in (library.photos, library.photos / "gemeinsam" / "2001"):
        folder.mkdir(exist_ok=True)
        with pytest.raises(PreviewError, match="belongs to"):
            compare(library.config, folder)
