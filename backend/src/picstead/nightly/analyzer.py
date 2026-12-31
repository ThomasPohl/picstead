"""Reads facts out of a single image. Runs only inside the image worker process."""

import math
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pi_heif
from PIL import ExifTags, Image

# Increase when the analysis finds more than before. The next run then re-reads all files.
VERSION = 1

_MAX_TEXT = 200
_MAX_PIXELS = 250_000_000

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


def analyze(path: Path) -> Facts:
    try:
        with warnings.catch_warnings():
            # Slightly broken metadata is common and not worth a message per photo.
            warnings.simplefilter("ignore")
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path) as image:
                return _read(image)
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
    if offset := _text(details.get(ExifTags.Base.OffsetTimeOriginal)):
        facts.claims["utc_offset", "exif"] = offset
    if artist := _text(exif.get(ExifTags.Base.Artist)):
        facts.claims["photographer", "exif"] = artist
    make, model = _text(exif.get(ExifTags.Base.Make)), _text(exif.get(ExifTags.Base.Model))
    if model:
        # Some models already start with the name of the maker.
        known = not make or model.casefold().startswith(make.casefold())
        facts.claims["camera", "exif"] = model if known else f"{make} {model}"

    if place := _position(exif.get_ifd(ExifTags.IFD.GPSInfo)):
        facts.latitude, facts.longitude = place
        facts.claims["position", "gps"] = f"{place[0]:.6f},{place[1]:.6f}"
    return facts


def _text(value: Any) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    if not isinstance(value, str):
        return None
    clean = "".join(char for char in value if char.isprintable()).strip()
    # Lone surrogates cannot be stored as UTF-8.
    return clean.encode("utf-8", "replace").decode("utf-8")[:_MAX_TEXT] or None


def _date(value: Any) -> str | None:
    try:
        return datetime.strptime(_text(value) or "", "%Y:%m:%d %H:%M:%S").isoformat()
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
    return -angle if _text(gps.get(reference)) == negative else angle
