import io
from pathlib import Path

import pytest
from PIL import ExifTags, Image, ImageCms

from picstead.nightly.analyzer import Facts, analyze


def draw(path: Path) -> tuple[Facts, Image.Image, Image.Image]:
    facts = analyze(path)
    assert facts.images is not None, facts.error
    tile, preview = (
        Image.open(io.BytesIO(data)) for data in (facts.images.tile, facts.images.preview)
    )
    return facts, tile, preview


def test_jpeg_previews_are_upright(tmp_path: Path) -> None:
    # Stored lying on its side: the red left edge belongs at the top.
    image = Image.new("RGB", (3000, 2000), "blue")
    image.paste("red", (0, 0, 1500, 2000))
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    image.save(tmp_path / "a.jpg", exif=exif)

    facts, tile, preview = draw(tmp_path / "a.jpg")
    assert (facts.width, facts.height) == (2000, 3000)
    assert tile.size == (320, 320)
    assert preview.size == (1344, 2016)
    assert_red_on_top(preview)
    assert not preview.getexif()


def test_heic_previews_are_turned_only_once() -> None:
    # Like files from phones, this one states its rotation twice: in the container and in EXIF.
    # Artificial image, made with heif-enc because pillow-heif only writes the EXIF part.
    facts, _, preview = draw(Path(__file__).parent / "data" / "rotated.heic")
    assert (facts.width, facts.height) == (200, 300) == preview.size
    assert_red_on_top(preview)


def assert_red_on_top(image: Image.Image) -> None:
    red, _, blue = image.convert("RGB").getpixel((100, 50))  # type: ignore[misc]
    assert red > 200 and blue < 60


def test_small_images_are_not_enlarged(tmp_path: Path) -> None:
    Image.new("RGB", (400, 300), "#204060").save(tmp_path / "a.png")
    facts, _, preview = draw(tmp_path / "a.png")
    assert preview.size == (400, 300)
    assert facts.color == "204060"


def test_transparency_becomes_white(tmp_path: Path) -> None:
    for mode in ("RGBA", "LA", "P"):
        image = Image.new("RGBA", (100, 100), (0, 0, 0, 0)).convert(mode)
        image.save(tmp_path / f"{mode}.png")
        assert draw(tmp_path / f"{mode}.png")[0].color == "ffffff"


def test_color_profiles(tmp_path: Path) -> None:
    lab = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    for name, profile in (("good", lab), ("broken", b"nonsense" * 40)):
        Image.new("RGB", (64, 64), "#808080").save(tmp_path / f"{name}.png", icc_profile=profile)
        color = draw(tmp_path / f"{name}.png")[0].color
        assert color is not None
        assert abs(int(color[:2], 16) - 0x80) <= 2


def test_damaged_picture_keeps_its_metadata(tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[ExifTags.Base.Model] = "Test"
    path = tmp_path / "a.jpg"
    Image.effect_noise((400, 400), 50).save(path, exif=exif)
    path.write_bytes(path.read_bytes()[:5000])
    facts = analyze(path)
    assert facts.error and facts.images is None
    assert facts.claims["camera", "exif"] == "Test"


def test_formats_unknown_to_browsers_get_a_complete_version(tmp_path: Path) -> None:
    pillow_heif = pytest.importorskip("pillow_heif")
    image = Image.new("RGB", (2400, 1600), "blue")
    image.paste("red", (0, 0, 2400, 800))
    pillow_heif.from_pillow(image).save(tmp_path / "a.heic")
    image.save(tmp_path / "a.jpg")

    heic, jpeg = analyze(tmp_path / "a.heic").images, analyze(tmp_path / "a.jpg").images
    assert heic and heic.full and jpeg and jpeg.full is None
    full = Image.open(io.BytesIO(heic.full))
    assert (full.format, full.size) == ("JPEG", (2400, 1600))
    assert_red_on_top(full)
