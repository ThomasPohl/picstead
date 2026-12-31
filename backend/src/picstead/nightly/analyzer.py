"""Reads a single image and draws its previews. Runs only in the image worker process."""

import io
import math
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pi_heif
from PIL import ExifTags, Image, ImageCms, ImageOps

from picstead.previews import Images

# Increase when the analysis finds more than before. The next run then re-reads all files.
VERSION = 3

_MAX_TEXT = 200
# Needs up to 3 bytes of memory per pixel. Large panoramas have about 65 million.
_MAX_PIXELS = 150_000_000
TILE_EDGE = 320
# Exactly half of a 12 megapixel photo, which JPEG decoders can produce directly.
PREVIEW_EDGE = 2016
# Browsers other than Safari do not show these, so zooming needs a complete JPEG version.
_FOREIGN_FORMATS = frozenset({"HEIF", "TIFF", "DNG"})

pi_heif.register_heif_opener()
Image.MAX_IMAGE_PIXELS = _MAX_PIXELS


@dataclass
class Facts:
    """What the image itself says. Everything here is untrusted input."""

    width: int | None = None
    height: int | None = None
    # (field, source) -> value
    claims: dict[tuple[str, str], str] = field(default_factory=dict)
    latitude: float | None = None
    longitude: float | None = None
    error: str | None = None
    color: str | None = None  # average as rrggbb
    images: Images | None = None
    # Only for videos
    duration: float | None = None  # in seconds
    playable: bool | None = None  # whether browsers know the format


def analyze(path: Path) -> Facts:
    try:
        with warnings.catch_warnings():
            # Slightly broken metadata is common and not worth a message per photo.
            warnings.simplefilter("ignore")
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as image:
                facts = _read(image)
                try:
                    facts.images, facts.color = _draw(image)
                except Exception as error:
                    # The picture is damaged, but its metadata may still be useful.
                    facts.error = type(error).__name__
                return facts
    except Exception as error:
        # A damaged image must never stop the run, whatever the library raises.
        return Facts(error=type(error).__name__)


def _read(image: Image.Image) -> Facts:
    facts = Facts(width=image.width, height=image.height)
    exif = image.getexif()
    # HEIC files are already turned upright by the decoder.
    if image.format != "HEIF" and exif.get(ExifTags.Base.Orientation) in (5, 6, 7, 8):
        facts.width, facts.height = image.height, image.width

    details = exif.get_ifd(ExifTags.IFD.Exif)
    if taken := _date(details.get(ExifTags.Base.DateTimeOriginal)):
        facts.claims["taken_at", "exif"] = taken
    if offset := clean_text(details.get(ExifTags.Base.OffsetTimeOriginal)):
        facts.claims["utc_offset", "exif"] = offset
    if artist := clean_text(exif.get(ExifTags.Base.Artist)):
        facts.claims["photographer", "exif"] = artist
    make, model = (
        clean_text(exif.get(ExifTags.Base.Make)),
        clean_text(exif.get(ExifTags.Base.Model)),
    )
    if model:
        # Some models already start with the name of the maker.
        known = not make or model.casefold().startswith(make.casefold())
        facts.claims["camera", "exif"] = model if known else f"{make} {model}"

    if place := _position(exif.get_ifd(ExifTags.IFD.GPSInfo)):
        facts.latitude, facts.longitude = place
        facts.claims["position", "gps"] = f"{place[0]:.6f},{place[1]:.6f}"
    return facts


def _draw(image: Image.Image) -> tuple[Images, str]:
    """Shrink first and do everything else on the small copy. That saves most of the time."""
    profile = image.info.get("icc_profile")
    upright = image.format == "HEIF"
    full = None
    if image.format in _FOREIGN_FORMATS and max(image.size) > PREVIEW_EDGE:
        whole = image.copy() if upright else ImageOps.exif_transpose(image)
        full = _jpeg(_to_srgb(whole, profile), 88)
        del whole
    if image.mode == "P":
        image = image.convert("RGBA")  # palettes cannot be scaled smoothly
    # For JPEG this also makes the decoder skip detail that nobody would see.
    image.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE), Image.Resampling.LANCZOS, reducing_gap=1)
    small = image if upright else ImageOps.exif_transpose(image)
    small = _to_srgb(small, profile)

    tile = ImageOps.fit(small, (TILE_EDGE, TILE_EDGE), Image.Resampling.LANCZOS)
    color = bytes(tile.resize((1, 1), Image.Resampling.BOX).tobytes()).hex()
    return Images(_jpeg(tile, 75), _jpeg(small, 82), full), color


def _to_srgb(image: Image.Image, profile: bytes | None) -> Image.Image:
    """Phones store wide colors. Without conversion they would look pale."""
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        layer = image.convert("RGBA")
        image = Image.new("RGB", layer.size, "white")
        image.paste(layer, mask=layer.getchannel("A"))
    elif profile and image.mode in ("RGB", "CMYK"):
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            converted = ImageCms.profileToProfile(
                image, source, ImageCms.createProfile("sRGB"), outputMode="RGB"
            )
        except (ImageCms.PyCMSError, OSError, ValueError):
            converted = None  # broken profile: plain colors are better than no picture
        if converted is not None:
            return converted
    return image.convert("RGB")


def _jpeg(image: Image.Image, quality: int) -> bytes:
    # A new image has no metadata, so previews never contain a position.
    clean = Image.new("RGB", image.size)
    clean.paste(image)
    buffer = io.BytesIO()
    clean.save(buffer, "JPEG", quality=quality, optimize=True)
    return buffer.getvalue()


def clean_text(value: Any) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    if not isinstance(value, str):
        return None
    clean = "".join(char for char in value if char.isprintable()).strip()
    # Lone surrogates cannot be stored as UTF-8.
    return clean.encode("utf-8", "replace").decode("utf-8")[:_MAX_TEXT] or None


def _date(value: Any) -> str | None:
    try:
        return datetime.strptime(clean_text(value) or "", "%Y:%m:%d %H:%M:%S").isoformat()
    except ValueError:
        return None


def _position(gps: dict[int, Any]) -> tuple[float, float] | None:
    latitude = _angle(gps, ExifTags.GPS.GPSLatitude, ExifTags.GPS.GPSLatitudeRef, "S")
    longitude = _angle(gps, ExifTags.GPS.GPSLongitude, ExifTags.GPS.GPSLongitudeRef, "W")
    if latitude is None or longitude is None:
        return None
    # Devices without a fix often write exactly zero.
    if (latitude, longitude) == (0, 0) or abs(latitude) > 90 or abs(longitude) > 180:
        return None
    return latitude, longitude


def _angle(gps: dict[int, Any], key: int, reference: int, negative: str) -> float | None:
    try:
        degrees, minutes, seconds = (float(part) for part in gps[key])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    angle = degrees + minutes / 60 + seconds / 3600
    if not math.isfinite(angle):
        return None
    return -angle if clean_text(gps.get(reference)) == negative else angle
