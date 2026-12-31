from pathlib import Path

import pytest

from picstead import testdata


def test_same_seed_same_files(tmp_path: Path) -> None:
    for name in ("one", "two"):
        testdata.create(tmp_path / name, count=2, size=96, heic=False)
    photos = (path for path in (tmp_path / "one").rglob("*.JPG") if path.is_file())
    files = sorted(path.relative_to(tmp_path / "one") for path in photos)
    assert files
    for file in files:
        assert (tmp_path / "one" / file).read_bytes() == (tmp_path / "two" / file).read_bytes()


def test_existing_files_are_never_overwritten(tmp_path: Path) -> None:
    (tmp_path / "photo.jpg").write_bytes(b"mine")
    with pytest.raises(testdata.TestDataError):
        testdata.create(tmp_path, count=1, size=96)
    assert [path.name for path in tmp_path.iterdir()] == ["photo.jpg"]
