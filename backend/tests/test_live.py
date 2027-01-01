import pytest
from fastapi.testclient import TestClient
from PIL import Image

from picstead.nightly.run import run

from .conftest import Library, sign_in
from .test_videos import film, needs_ffmpeg

_VIDEO = ("-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "use_metadata_tags")


@needs_ffmpeg
def test_picture_and_video_are_one(client: TestClient, library: Library) -> None:
    folder = library.photos / "gemeinsam" / "2001" / "20010203_Zoo"

    def picture(name: str, color: str, clock: str = "12:00:00") -> None:
        exif = Image.Exif()
        exif.get_ifd(0x8769)[0x9003] = f"2001:02:03 {clock}"
        folder.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (60, 40), color).save(folder / name, exif=exif)

    def video(name: str, clock: str = "12:00:01", seconds: float = 2) -> None:
        taken = f"com.apple.quicktime.creationdate=2001-02-03T{clock}+0900"
        film(folder / name, *_VIDEO, "-metadata", taken, seconds=seconds)

    picture("IMG_1.JPG", "red")
    video("img_1.mov")
    picture("IMG_2.JPG", "green")
    video("IMG_2_HEVC.MOV", seconds=1)
    picture("IMG_3.JPG", "blue")
    video("IMG_3.MOV", clock="15:00:00")
    picture("IMG_4.JPG", "white")
    video("IMG_4.MOV", seconds=8)
    run(library.config)

    sign_in(client, "ben")
    rows = client.get("/api/years/2001").json()["photos"]
    names = {client.get(f"/api/photos/{row[0]}/info").json()["name"]: row for row in rows}
    assert {name: row[9] for name, row in names.items()} == {
        "IMG_1.JPG": 1,
        "IMG_2.JPG": 1,
        "IMG_3.JPG": 0,
        "IMG_3.MOV": 0,  # three hours later
        "IMG_4.JPG": 0,
        "IMG_4.MOV": 0,  # too long
    }
    url = f"/api/photos/{names['IMG_1.JPG'][0]}"
    answer = client.get(f"{url}/live")
    assert answer.content == (folder / "img_1.mov").read_bytes()
    assert answer.headers["content-type"] == "video/mp4"
    assert client.get(f"{url}/original").headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/photos/{names['IMG_3.JPG'][0]}/live").status_code == 404

    # Without the picture, the video stands alone again.
    (folder / "IMG_1.JPG").unlink()
    run(library.config)
    rows = client.get("/api/years/2001").json()["photos"]
    names = {client.get(f"/api/photos/{row[0]}/info").json()["name"]: row for row in rows}
    assert "img_1.mov" in names


@needs_ffmpeg
def test_private_videos_stay_private(client: TestClient, library: Library) -> None:
    folder = library.photos / "privat-anna" / "2001" / "20010203_Zoo"
    film(folder / "a.mov", *_VIDEO)
    Image.new("RGB", (60, 40), "red").save(folder / "a.png")
    run(library.config)
    sign_in(client, "anna")
    [row] = client.get("/api/years/2001").json()["photos"]
    assert client.get(f"/api/photos/{row[0]}/live").status_code == 200
    sign_in(client, "ben")
    assert client.get(f"/api/photos/{row[0]}/live").status_code == 404


def test_without_ffmpeg_videos_stay_visible(
    client: TestClient, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("picstead.nightly.videos.available", lambda: False)
    folder = library.photos / "gemeinsam" / "2001" / "20010203_Zoo"
    folder.mkdir(parents=True)
    Image.new("RGB", (60, 40), "red").save(folder / "a.png")
    (folder / "a.mov").write_bytes(b"video")
    run(library.config)
    sign_in(client, "ben")
    assert len(client.get("/api/years/2001").json()["photos"]) == 2
