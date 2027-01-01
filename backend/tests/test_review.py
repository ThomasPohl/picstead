import io
import random
import shutil

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter

from picstead.nightly.run import run
from picstead.nightly.sharpness import measure
from picstead.service.review import _BLURRY

from .conftest import Library, sign_in


def scene(blur: int = 0) -> Image.Image:
    """Many small shapes, like leaves or a street."""
    rng = random.Random(1)
    image = Image.new("RGB", (1600, 1200), "#556677")
    draw = ImageDraw.Draw(image)
    for _ in range(3000):
        x, y, size = rng.randrange(1600), rng.randrange(1200), rng.randrange(5, 60)
        color = tuple(rng.randrange(256) for _ in range(3))
        draw.rectangle((x, y, x + size, y + size), fill=color)
    return image.filter(ImageFilter.GaussianBlur(blur))


def sharpness(image: Image.Image) -> float:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=82)
    return measure(buffer.getvalue())


def test_sharpness() -> None:
    assert sharpness(scene()) > 0.15
    assert sharpness(scene(blur=6)) < _BLURRY
    assert sharpness(scene(blur=25)) < _BLURRY
    # A sharp person in front of a soft background is fine.
    portrait = scene(blur=15)
    portrait.paste(scene().crop((600, 300, 1100, 900)), (600, 300))
    assert sharpness(portrait) > 0.15
    # An empty sky cannot be judged.
    assert sharpness(Image.new("RGB", (1600, 1200), "skyblue")) == 1


def test_suggestions(client: TestClient, library: Library) -> None:
    folder = library.photos / "gemeinsam" / "2001" / "20010203_Test"
    folder.mkdir(parents=True)
    scene(blur=8).save(folder / "blurry.jpg")
    scene().save(folder / "sharp.jpg")
    Image.new("RGB", (1170, 2532), "white").save(folder / "IMG_0001.PNG")
    Image.new("RGB", (1200, 1000), "white").save(folder / "drawing.png")
    run(library.config)
    sign_in(client, "ben")

    def names(kind: str) -> list[str]:
        answer = client.get(f"/api/review/{kind}").json()
        assert answer["total"] == len(answer["photos"])
        assert client.get("/api/cleanup").json()["review"][kind] == answer["total"]
        infos = [client.get(f"/api/photos/{photo[0]}/info") for photo in answer["photos"]]
        return sorted(info.json()["name"] for info in infos)

    def change(field: str, photo: str, **more: bool) -> int:
        body = {"id": random.randbytes(16).hex(), "photo": photo, "field": field, "value": 1}
        return client.post("/api/changes", json={**body, **more}).status_code

    assert "blurry.jpg" in names("blurry")
    assert "sharp.jpg" not in names("blurry")
    screenshots = names("screenshots")
    assert screenshots == ["IMG_0001.PNG", "Screenshot_20270712-081530.png"]
    assert client.get("/api/review/other").status_code == 422

    keep, away = (photo[0] for photo in client.get("/api/review/screenshots").json()["photos"])
    assert change("keep", keep) == 204
    # Only with a clear statement, because there is no other copy.
    assert change("trash", away) == 409
    assert change("trash", away, last_copy=True) == 204
    assert names("screenshots") == []
    trash = client.get("/api/cleanup").json()["trash"]
    assert [photo["id"] for photo in trash["photos"]] == [away]


def test_gaps_are_the_same_as_in_the_search(library: Library, client: TestClient) -> None:
    shared = library.photos / "gemeinsam"
    Image.new("RGB", (40, 30), "red").save(shared / "ohne-datum.png")
    shutil.copy(shared / "ohne-datum.png", shared / "kopie.png")
    run(library.config)
    sign_in(client, "ben")
    [gaps] = client.get("/api/gaps").json()
    assert gaps["id"] == "gemeinsam"
    assert gaps["undated"] >= 2
    assert gaps["copies"] >= 1
    for field, unknown in (
        ("undated", "date"),
        ("placeless", "place"),
        ("guessed", "guess"),
        ("conflicts", "conflict"),
    ):
        assert gaps[field] == client.get(f"/api/search?unknown={unknown}").json()["total"], field
    sign_in(client, "anna")
    assert [area["id"] for area in client.get("/api/gaps").json()] == ["gemeinsam", "privat-anna"]
