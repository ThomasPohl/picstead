import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from picstead.cli import main
from picstead.nightly import restore_test
from picstead.nightly.restore_test import CheckError, Report, check, summary
from picstead.nightly.run import run
from picstead.run_status import restore_test as restore_test_result
from picstead.service import accounts

from .conftest import Library, sign_in
from .test_import_preview import save


@pytest.fixture
def backup(library: Library, tmp_path: Path) -> Path:
    """A copy of all files as they were before the run"""
    shared = library.photos / "gemeinsam"
    for number in range(3):
        save(shared / "2001" / f"{number}.jpg", (400 + number, 300))
    save(shared / "2002" / "a" / "x.jpg", (500, 300))
    shutil.copytree(shared, tmp_path / "backup")
    run(library.config)
    return tmp_path / "backup"


def test_one_folder_brought_back(library: Library, backup: Path, tmp_path: Path) -> None:
    for target in ("plain", "plain/2001", "volume/photo/2001"):
        folder = tmp_path / "out"
        shutil.copytree(backup / "2001", folder / target)
        report = check(library.config, folder)
        assert report.passed
        assert (report.same, report.missing, report.unknown) == (3, [], [])
        assert report.areas == ["gemeinsam"]
        shutil.rmtree(folder)


def test_everything_brought_back(library: Library, backup: Path) -> None:
    report = check(library.config, backup)
    assert report.passed
    assert report.same == report.files
    assert not report.missing and not report.unknown and not report.different


def test_problems(library: Library, backup: Path, tmp_path: Path) -> None:
    folder = tmp_path / "out"
    shutil.copytree(backup / "2001", folder / "2001")
    (folder / "2001" / "0.jpg").write_bytes(b"damaged")
    (folder / "2001" / "1.jpg").unlink()
    (folder / "2001" / "new.jpg").write_bytes(b"new")
    (folder / "2001" / "2.jpg").rename(folder / "2001" / "renamed.jpg")
    save(folder / "2001" / "other.jpg", (77, 55))
    # Nothing has kept its name, so nobody knows where the folder belongs.
    assert check(library.config, folder).unknown

    shutil.copy(backup / "2001" / "2.jpg", folder / "2001")
    report = check(library.config, folder)
    assert not report.passed
    assert report.different == ["2001/0.jpg"]
    assert report.missing == ["gemeinsam/2001/1.jpg"]
    assert report.unknown == ["2001/new.jpg", "2001/other.jpg"]
    assert report.same == 2
    text = summary(report)
    assert "Compared with gemeinsam/2001" in text
    assert "2001/new.jpg" in text and "Not passed" in text


def test_only_a_complete_folder_passes(library: Library, backup: Path, tmp_path: Path) -> None:
    folder = tmp_path / "out"
    shutil.copytree(backup / "2001", folder)
    (folder / "1.jpg").unlink()
    report = check(library.config, folder)
    assert report.missing and not report.passed
    stored = restore_test_result(library.config.library_dir)
    assert stored and not stored["passed"]

    shutil.copy(backup / "2001" / "1.jpg", folder)
    save(folder / "other.jpg", (77, 55))
    report = check(library.config, folder)
    assert report.unknown and not report.missing and not report.passed
    report.incomplete = True
    assert "has not read all files" in summary(report)
    (folder / "other.jpg").unlink()
    assert check(library.config, folder).passed


def test_all_names() -> None:
    report = Report(files=30, missing=[f"{number}.jpg" for number in range(30)])
    assert "29.jpg" not in summary(report)
    assert "29.jpg" in summary(report, None)


def test_names_cannot_control_the_terminal() -> None:
    assert "a??b.jpg" in summary(Report(files=1, unknown=["a\n\x1bb.jpg"]))


def test_unreadable(library: Library, backup: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(path: Path) -> str:
        raise OSError

    monkeypatch.setattr(restore_test, "fingerprint", fail)
    report = check(library.config, backup)
    assert len(report.unreadable) == report.files
    assert not report.passed


def test_only_other_folders(library: Library, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(CheckError, match="picstead run"):
        check(library.config, empty)
    with pytest.raises(CheckError, match="somewhere else"):
        check(library.config, library.photos / "gemeinsam")
    with pytest.raises(CheckError, match="no folder"):
        check(library.config, empty / "missing")


def test_command_and_app(
    library: Library,
    backup: Path,
    tmp_path: Path,
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    connection = accounts.open_accounts(library.config.service_dir)
    accounts.set_admin(connection, "anna", True)
    connection.close()
    sign_in(client, "anna")
    assert client.get("/api/admin").json()["restoreTest"] is None

    command = ["--config", str(library.folder / "config.toml"), "check-backup"]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main([*command, str(empty)]) == 1
    assert client.get("/api/admin").json()["restoreTest"] is None
    assert main([*command, str(backup)]) == 0
    assert "Passed" in capsys.readouterr().out
    answer = client.get("/api/admin").json()["restoreTest"]
    assert answer["passed"] and answer["same"] == answer["files"]
    assert answer["areas"] == ["Gemeinsam"]
    assert "jpg" not in json.dumps(answer)
