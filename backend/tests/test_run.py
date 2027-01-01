import os
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path, PurePosixPath

import pytest
from PIL import Image

from picstead.config import Area
from picstead.library import MIGRATIONS, SNAPSHOTS, open_library, open_snapshot
from picstead.nightly.dates import from_file_name, from_folder
from picstead.nightly.run import RunError, _only_run, run
from picstead.nightly.scan import list_area
from picstead.nightly.worker import ImageWorker

from .conftest import Library

EVENT = "gemeinsam/2027/20270802_Urlaub_Hallstatt"


def numbers(library: Library) -> dict[str, str]:
    """Visible photos in the snapshot: path including area -> photo number."""
    with open_snapshot(library.config.library_dir) as snapshot:
        assert snapshot is not None
        rows = snapshot.execute("SELECT * FROM photo WHERE missing_since IS NULL").fetchall()
    return {f"{row['area']}/{row['path']}": row["id"] for row in rows}


def file_states(folder: Path) -> dict[Path, tuple[int, int]]:
    return {
        path: (path.stat().st_size, path.stat().st_mtime_ns)
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_finds_what_the_manifest_promises(library: Library) -> None:
    before = file_states(library.photos)
    assert run(library.config) == "ok"
    assert file_states(library.photos) == before, "originals must stay untouched"

    with open_snapshot(library.config.library_dir) as snapshot:
        assert snapshot is not None
        rows = snapshot.execute("SELECT * FROM photo JOIN file USING (area, path)").fetchall()
    found = {f"{row['area']}/{row['path']}": row for row in rows}
    expected = {
        entry["path"]: entry
        for entry in library.manifest()
        if entry["case"] not in ("other", "ignored")
    }
    assert found.keys() == expected.keys()
    assert any(path.endswith(".HEIC") for path in found)
    for path, entry in expected.items():
        row = found[path]
        damaged = entry["case"] in ("damaged", "truncated")
        if row["media"] == "image":  # the videos are only stand-ins, which FFmpeg notices
            assert (row["error"] is not None) == damaged, path
        assert (row["color"] is not None) == (row["media"] == "image" and not damaged), path
        if entry["taken_at"]:
            assert (row["taken_at"], row["taken_source"]) == (entry["taken_at"], entry["source"])
        if entry["width"]:
            assert (row["width"], row["height"]) == (entry["width"], entry["height"]), path
            assert row["camera"] == entry["camera"]
            assert row["latitude"] == pytest.approx(entry["latitude"], abs=1e-5)
            assert row["longitude"] == pytest.approx(entry["longitude"], abs=1e-5)


def test_contradictions_are_kept(library: Library) -> None:
    run(library.config)
    path = next(e["path"] for e in library.manifest() if e["case"] == "wrong-clock")
    with open_snapshot(library.config.library_dir) as snapshot:
        assert snapshot is not None
        claims = snapshot.execute(
            "SELECT source, value FROM claim WHERE field = 'taken_at' AND path = ?",
            (path.removeprefix("gemeinsam/"),),
        )
        assert dict(claims.fetchall())["folder"] == "2027-08-02"


def test_moves_keep_numbers_and_duplicates_stay_separate(library: Library) -> None:
    run(library.config)
    before = numbers(library)
    assert len(set(before.values())) == len(before)

    (library.photos / EVENT).rename(library.photos / "gemeinsam/2027/20270802_Neu")
    assert run(library.config) == "ok"
    after = numbers(library)
    assert after == {path.replace("Urlaub_Hallstatt", "Neu"): id for path, id in before.items()}


def test_deleted_photo_disappears_and_returns_with_its_number(library: Library) -> None:
    run(library.config)
    path = f"{EVENT}/ohne Daten & 'ß'.jpg"
    number = numbers(library)[path]
    file = library.photos / path
    aside = library.folder / "aside.jpg"
    file.rename(aside)
    run(library.config)
    assert path not in numbers(library)
    aside.rename(file)
    run(library.config)
    assert numbers(library)[path] == number


def test_vanished_folder_does_not_empty_the_library(library: Library) -> None:
    run(library.config)
    before = numbers(library)
    shutil.rmtree(library.photos / "gemeinsam")
    assert run(library.config) == "failed"  # folder is gone
    (library.photos / "gemeinsam").mkdir()
    assert run(library.config) == "failed"  # mount point is there, but empty
    assert numbers(library) == before
    assert run(library.config, accept_missing=True) == "ok"
    assert all(path.startswith("privat-anna/") for path in numbers(library))


def test_run_without_time_continues_later(library: Library) -> None:
    assert run(library.config, max_minutes=0) == "partial"
    assert numbers(library) == {}
    assert run(library.config) == "ok"
    assert numbers(library)


def test_fresh_files_wait(library: Library) -> None:
    config = replace(library.config, settle_seconds=3600)
    fresh = library.photos / "gemeinsam/Eingang/IMG_kopie.JPG"
    os.utime(fresh)
    assert run(config) == "partial"
    assert "gemeinsam/Eingang/IMG_kopie.JPG" not in numbers(library)


def test_only_one_run_at_a_time(library: Library) -> None:
    with _only_run(library.config.library_dir), pytest.raises(RunError):
        run(library.config)


def test_snapshots_are_read_only_and_old_ones_go(library: Library) -> None:
    for _ in range(4):
        run(library.config)
    assert len(list((library.config.library_dir / SNAPSHOTS).glob("*.db"))) == 2
    with open_snapshot(library.config.library_dir) as snapshot:
        assert snapshot is not None
        with pytest.raises(sqlite3.OperationalError):
            snapshot.execute("DELETE FROM photo")


@pytest.mark.skipif(os.name == "nt", reason="links need special rights on Windows")
def test_snapshots_of_other_versions_are_ignored(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(library.config)
    monkeypatch.setattr("picstead.library.MIGRATIONS", [*MIGRATIONS, "SELECT 1"])
    with open_snapshot(library.config.library_dir) as snapshot:
        assert snapshot is None
    run(library.config)
    with open_snapshot(library.config.library_dir) as snapshot:
        assert snapshot is not None


def test_links_do_not_leave_the_area(library: Library) -> None:
    area = library.photos / "gemeinsam"
    (area / "link").symlink_to(library.photos / "privat-anna", target_is_directory=True)
    assert not [item for item in list_area(area).found if item.path.startswith("link/")]


def test_area_ids_separate_equal_paths(library: Library) -> None:
    shared, private = library.config.areas
    twin = Area("zwilling", "Zwilling", library.photos / "zwilling", private.members)
    shutil.copytree(private.path, twin.path)
    run(replace(library.config, areas=(shared, private, twin)))
    found = numbers(library)
    path = "2027/2027-08/IMG_kopie.JPG"
    assert found[f"zwilling/{path}"] != found[f"privat-anna/{path}"]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("IMG-20270711-WA0003.jpg", "2027-07-11"),
        ("PXL_20270711_081530123.jpg", "2027-07-11"),
        ("2027-07-11 08.15.30.jpg", "2027-07-11T08:15:30"),
        ("IMG_20271399.jpg", None),
        ("IMG_4200.HEIC", None),
        ("120270711.jpg", None),
        ("20270711_081530.jpg", "2027-07-11T08:15:30"),
        ("20270711_081530123.jpg", "2027-07-11T08:15:30"),
        ("signal-2027-07-11-08-15-30-123.jpg", "2027-07-11T08:15:30"),
        ("WhatsApp Image 2027-07-11 at 08.15.30 (1).jpeg", "2027-07-11T08:15:30"),
        ("Bildschirmfoto 2027-07-11 um 08.15.30.png", "2027-07-11T08:15:30"),
        ("Screenshot 2027-07-11 at 8.15.30\u202fPM.png", "2027-07-11T20:15:30"),
        ("2027-07-11 12.05 AM.jpg", "2027-07-11T00:05:00"),
        ("2027.07.11 08h15.jpg", "2027-07-11T08:15:00"),
        ("Zoo 11.07.2027.jpg", "2027-07-11"),
        ("1.7.2027 8.15 Zoo.jpg", "2027-07-01T08:15:00"),
        ("07-25-2027.jpg", "2027-07-25"),
        ("20270711_999999.jpg", "2027-07-11"),
        ("2027-07-11_12-15.jpg", "2027-07-11"),
        ("20271399 2027-07-11.jpg", "2027-07-11"),
        ("32.07.2027.jpg", None),
        ("FB_IMG_9628934567890.jpg", None),
        ("DSC_1920x1080.jpg", None),
    ],
)
def test_dates_in_file_names(name: str, expected: str | None) -> None:
    assert from_file_name(PurePosixPath(name)) == expected


def test_moments_in_file_names() -> None:
    taken = datetime(2021, 8, 14, 9, 30)
    name = f"FB_IMG_{int(taken.timestamp()) * 1000 + 7}.jpg"
    assert from_file_name(PurePosixPath(name)) == "2021-08-14T09:30:00"


def test_better_rules_reach_known_files(library: Library) -> None:
    Image.new("RGB", (40, 30), "red").save(library.photos / "gemeinsam" / "Zoo 11.07.2027.png")
    run(library.config)
    connection = open_library(library.config.library_dir)
    # As stored by earlier versions
    connection.execute("DELETE FROM claim WHERE path LIKE 'Zoo%' AND source = 'filename'")
    connection.execute(
        "UPDATE file SET taken_at = NULL, taken_source = NULL WHERE path LIKE 'Zoo%'"
    )
    connection.close()
    run(library.config)
    connection = open_library(library.config.library_dir)
    row = connection.execute("SELECT * FROM file WHERE path LIKE 'Zoo%'").fetchone()
    claims = connection.execute("SELECT source FROM claim WHERE path LIKE 'Zoo%'").fetchall()
    connection.close()
    assert (row["taken_at"], row["taken_source"]) == ("2027-07-11", "filename")
    assert sorted(claim["source"] for claim in claims) == ["file", "filename"]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("2027/20270802_Urlaub/a.jpg", "2027-08-02"),
        ("2027/20270802_Urlaub/Auswahl/a.jpg", "2027-08-02"),
        ("2027/2027-08/a.jpg", "2027-08"),
        ("2027/a.jpg", None),
        ("2027/2027-13/a.jpg", None),
    ],
)
def test_dates_in_folders(path: str, expected: str | None) -> None:
    assert from_folder(PurePosixPath(path)) == expected


def test_previews_follow_the_photos(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    run(library.config)
    previews = library.config.library_dir / "previews"
    before = {path.name for path in previews.rglob("*.jpg")}
    assert before

    # Moved photos are recognized by content and need no decoding.
    def refuse(*_: object) -> None:
        raise AssertionError("decoded again")

    event = library.photos / EVENT
    for damaged in ("kaputt.jpg", "leer.jpg", "abgeschnitten.jpg"):
        (event / damaged).unlink()
    event.rename(library.photos / "gemeinsam/2027/20270802_Neu")
    with monkeypatch.context() as patch:
        patch.setattr(ImageWorker, "analyze", refuse)
        assert run(library.config) == "ok"
    assert {path.name for path in previews.rglob("*.jpg")} == before

    # Lost previews come back, those of deleted photos go.
    shutil.rmtree(previews)
    (library.photos / "gemeinsam/2027/2027-07/IMG-20270711-WA0003.jpg").unlink()
    run(library.config)
    after = {path.name for path in previews.rglob("*.jpg")}
    assert after < before
    assert len(before - after) == 2


def test_snapshot_can_change_threads(library: Library) -> None:
    """The service opens it in one thread and may use and close it in others."""
    run(library.config)
    with ThreadPoolExecutor(1) as pool:
        opened = open_snapshot(library.config.library_dir)
        snapshot = pool.submit(opened.__enter__).result()
        assert snapshot is not None
        assert snapshot.execute("SELECT count(*) FROM timeline").fetchone()[0] > 0
        opened.__exit__(None, None, None)
