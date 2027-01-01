import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.nightly import run as nightly
from picstead.nightly import scan, videos
from picstead.nightly.worker import ImageWorker

from .conftest import Library, sign_in

needs_ffmpeg = pytest.mark.skipif(not videos.available(), reason="FFmpeg is not installed")


def film(path: Path, *options: str, seconds: float = 2) -> Path:
    source = f"testsrc=size=320x180:rate=10:duration={seconds}"
    path.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source, *options, str(path)]
    subprocess.run(command, check=True)
    return path


@needs_ffmpeg
def test_reads_metadata_and_draws_a_frame(tmp_path: Path) -> None:
    tags = {
        "com.apple.quicktime.creationdate": "2027-08-14T09:30:00+0900",
        "com.apple.quicktime.make": "Apple",
        "com.apple.quicktime.model": "iPhone 14",
        "com.apple.quicktime.location.ISO6709": "+53.5511+009.9937+012.0/",
    }
    options = [part for key, value in tags.items() for part in ("-metadata", f"{key}={value}")]
    path = film(
        tmp_path / "a.mov",
        *("-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "use_metadata_tags"),
        *options,
    )
    with ImageWorker(30) as worker:
        facts = videos.analyze(path, worker, 30)
    assert facts.error is None
    assert (facts.width, facts.height, facts.duration, facts.playable) == (320, 180, 2.0, True)
    assert facts.images and facts.color
    # The clock at the place of the recording counts, not the time zone of the server.
    assert facts.claims["taken_at", "video"] == "2027-08-14T09:30:00"
    assert facts.claims["camera", "video"] == "Apple iPhone 14"
    assert (facts.latitude, facts.longitude) == (53.5511, 9.9937)
    everything = videos.tags(path, 30)
    assert ("Datei", "com.apple.quicktime.model", "iPhone 14") in everything
    assert ("Video", "frame_rate") in {entry[:2] for entry in everything}
    path.write_bytes(b"no video")
    assert videos.tags(path, 30) == []


@needs_ffmpeg
def test_playlists_cannot_reach_other_files(tmp_path: Path) -> None:
    secret = film(tmp_path / "secret.ts", "-c:v", "mpeg2video")
    trap = tmp_path / "trap.avi"
    trap.write_text(f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n{secret}\n#EXT-X-ENDLIST\n")
    with ImageWorker(30) as worker:
        assert videos.analyze(trap, worker, 30).error
        trap.write_text(f"ffconcat version 1.0\nfile '{secret}'\n")
        assert videos.analyze(trap, worker, 30).error


@needs_ffmpeg
def test_videos_in_the_service(client: TestClient, library: Library) -> None:
    folder = library.photos / "gemeinsam" / "2001" / "20010203_Filme"
    modern = film(folder / "neu.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    film(folder / "alt.avi", "-c:v", "mpeg4", seconds=3)
    assert nightly.run(library.config) == "ok"

    sign_in(client, "anna")
    rows = client.get("/api/years/2001").json()["photos"]
    # Newest first is undefined for equal days, the length tells them apart.
    ids = {row[7]: row[0] for row in rows}
    assert set(ids) == {2.0, 3.0}
    assert all(row[2] and row[3] for row in rows)

    direct = client.get(f"/api/photos/{ids[2.0]}/original")
    assert direct.content == modern.read_bytes()
    assert direct.headers["content-type"] == "video/mp4"
    part = client.get(f"/api/photos/{ids[2.0]}/original", headers={"Range": "bytes=4-7"})
    assert (part.status_code, part.content) == (206, b"ftyp")

    converted = client.get(f"/api/photos/{ids[3.0]}/original")
    assert converted.headers["content-type"] == "video/mp4"
    assert converted.content[4:8] == b"ftyp"


@needs_ffmpeg
def test_impossible_conversions_are_tried_once(
    client: TestClient, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    film(library.photos / "gemeinsam" / "2001" / "20010203_Filme" / "alt.avi", "-c:v", "mpeg4")
    tried = []

    def fail(source: Path, target: Path, timeout: float) -> None:
        tried.append(source)
        target.write_bytes(b"half a video")
        raise subprocess.CalledProcessError(1, "ffmpeg", stderr=b"broken")

    monkeypatch.setattr(videos, "_convert", fail)
    nightly.run(library.config)
    nightly.run(library.config)
    assert len(tried) == 1
    sign_in(client, "anna")
    row = client.get("/api/years/2001").json()["photos"][0]
    assert client.get(f"/api/photos/{row[0]}/original").status_code == 404


@needs_ffmpeg
def test_interrupted_conversions_continue_the_next_night(
    client: TestClient, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    film(library.photos / "gemeinsam" / "2001" / "20010203_Filme" / "alt.avi", "-c:v", "mpeg4")
    convert = videos._convert

    def interrupt(source: Path, target: Path, timeout: float) -> None:
        target.write_bytes(b"half a video")
        raise subprocess.TimeoutExpired("ffmpeg", timeout)

    monkeypatch.setattr(videos, "_convert", interrupt)
    nightly.run(library.config, max_minutes=10)
    assert not list(library.config.library_dir.rglob("*.video.mp4*"))
    monkeypatch.setattr(videos, "_convert", convert)
    nightly.run(library.config, max_minutes=10)
    assert len(list(library.config.library_dir.rglob("*.video.mp4"))) == 1


@needs_ffmpeg
def test_videos_are_read_again_once_ffmpeg_is_there(
    client: TestClient, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    film(library.photos / "gemeinsam" / "2001" / "20010203_Filme" / "neu.mp4", "-c:v", "libx264")
    monkeypatch.setattr(videos, "available", lambda: False)
    nightly.run(library.config)
    sign_in(client, "anna")
    row = client.get("/api/years/2001").json()["photos"][0]
    assert row[2] is None
    # The name says that browsers can probably play it.
    assert client.get(f"/api/photos/{row[0]}/original").status_code == 200

    reads: list[Path] = []

    def read(path: Path) -> str:
        reads.append(path)
        return scan.fingerprint(path)

    monkeypatch.setattr(nightly, "fingerprint", read)
    nightly.run(library.config)
    assert not reads
    monkeypatch.setattr(videos, "available", lambda: True)
    nightly.run(library.config)
    assert reads and all(path.suffix.lower() in (".mp4", ".mov", ".avi") for path in reads)
    assert client.get("/api/years/2001").json()["photos"][0][2]


def test_originals_stay_inside_the_area(client: TestClient, library: Library) -> None:
    target = library.photos / "gemeinsam" / "2001" / "20010203_Bild" / "a.png"
    target.parent.mkdir(parents=True)
    Image.new("RGB", (60, 40), "red").save(target)
    nightly.run(library.config)
    sign_in(client, "anna")
    [row] = client.get("/api/years/2001").json()["photos"]
    url = f"/api/photos/{row[0]}/original"
    answer = client.get(url)
    assert answer.content == target.read_bytes()
    assert answer.headers["content-type"] == "image/png"
    assert "private" in answer.headers["cache-control"]

    info = client.get(f"/api/photos/{row[0]}/info").json()
    assert (info["name"], info["folder"]) == ("a.png", "2001/20010203_Bild")
    assert info["size"] == target.stat().st_size
    assert {"field": "taken_at", "source": "folder", "value": "2001-02-03"} in info["claims"]

    file = f"/api/photos/{row[0]}/file"
    answer = client.get(file)
    assert answer.content == target.read_bytes()
    assert answer.headers["content-disposition"] == 'attachment; filename="a.png"'

    outside = library.folder / "outside.jpg"
    target.rename(outside)
    assert client.get(url).status_code == client.get(file).status_code == 503
    target.symlink_to(outside)
    assert client.get(url).status_code == client.get(file).status_code == 503
    target.unlink()
    target.write_bytes(b"something else")
    assert client.get(url).status_code == client.get(file).status_code == 503


def test_private_originals_stay_private(client: TestClient, library: Library) -> None:
    nightly.run(library.config)

    def photos() -> set[str]:
        months = client.get("/api/overview").json()["months"]
        years = {month[:4] for month, _ in months}
        return {
            row[0] for year in years for row in client.get(f"/api/years/{year}").json()["photos"]
        }

    sign_in(client, "anna")
    mine = photos()
    sign_in(client, "ben")
    private = mine - photos()
    assert len(private) == 2
    for photo in private:
        assert client.get(f"/api/photos/{photo}/original").status_code == 404
        assert client.get(f"/api/photos/{photo}/file").status_code == 404
        assert client.get(f"/api/photos/{photo}/info").status_code == 404
    sign_in(client, "anna")
    for photo in private:
        assert client.get(f"/api/photos/{photo}/info").status_code == 200
