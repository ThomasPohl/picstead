from pathlib import Path

from picstead.nightly.worker import ImageWorker

from .conftest import Library


def test_worker_survives_a_crash(library: Library) -> None:
    good = library.photos / "gemeinsam/Eingang/IMG_kopie.JPG"
    with ImageWorker(timeout=30) as worker:
        assert worker.analyze(good).error is None
        assert worker._process is not None
        worker._process.kill()
        worker._process.join()
        assert worker.analyze(good).error == "DecoderCrash"
        assert worker.analyze(good).error is None


def test_slow_image_is_given_up(library: Library) -> None:
    good = library.photos / "gemeinsam/Eingang/IMG_kopie.JPG"
    with ImageWorker(timeout=0) as worker:
        assert worker.analyze(good).error == "Timeout"


def test_missing_file_is_an_error_not_a_crash(tmp_path: Path) -> None:
    with ImageWorker(timeout=30) as worker:
        assert worker.analyze(tmp_path / "none.jpg").error == "FileNotFoundError"
