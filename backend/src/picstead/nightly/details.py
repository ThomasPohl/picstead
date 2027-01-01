"""Reads all metadata of an image. Runs only in the image worker process.

Every entry is a section, a name as in the standard, and a value as text. All of it is
untrusted input.
"""

import contextlib
import warnings
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pi_heif
from PIL import ExifTags, Image, IptcImagePlugin
from PIL.TiffImagePlugin import IFDRational

pi_heif.register_heif_opener()

Entry = tuple[str, str, str]

_MOST_ENTRIES = 300
_LONGEST_VALUE = 1000
_LONGEST_LIST = 16
# Blocks with other metadata, and how the picture is stored
_SKIPPED = frozenset(
    {
        "ExifOffset",
        "GPSInfo",
        "MakerNote",
        "XMLPacket",
        "IPTCNAA",
        "ImageResources",
        "InterColorProfile",
        "PrintImageMatching",
        "DNGPrivateData",
        "StripOffsets",
        "StripByteCounts",
        "TileOffsets",
        "TileByteCounts",
        "JpegIFOffset",
        "JpegIFByteCount",
        "ExifInteroperabilityOffset",
    }
)
_IPTC = {
    5: "ObjectName",
    15: "Category",
    25: "Keywords",
    40: "SpecialInstructions",
    55: "DateCreated",
    60: "TimeCreated",
    62: "DigitalCreationDate",
    63: "DigitalCreationTime",
    80: "By-line",
    90: "City",
    92: "Sub-location",
    95: "Province-State",
    101: "Country",
    105: "Headline",
    110: "Credit",
    115: "Source",
    116: "CopyrightNotice",
    120: "Caption-Abstract",
}
_ENCODINGS = {b"ASCII": "ascii", b"JIS": "iso2022_jp"}


def details(path: Path) -> list[Entry]:
    entries: list[Entry] = []
    with warnings.catch_warnings(), contextlib.suppress(Exception):
        warnings.simplefilter("ignore")
        with Image.open(path) as image:
            for read in (_exif, _iptc, _xmp, _texts):
                # One damaged block must not hide the others, whatever the library raises.
                with contextlib.suppress(Exception):
                    for section, name, value in read(image):
                        if (text := _text(value)) and len(entries) < _MOST_ENTRIES:
                            entry = (section, _clean(name, 100), text)
                            if entry not in entries:
                                entries.append(entry)
    return entries


def _exif(image: Image.Image) -> Iterator[tuple[str, str, Any]]:
    exif = image.getexif()
    names = ExifTags.TAGS
    for block in (exif, exif.get_ifd(ExifTags.IFD.Exif)):
        for tag, value in block.items():
            name = names.get(tag, f"0x{tag:04x}")
            if name in _SKIPPED:
                continue
            if name == "UserComment" and isinstance(value, bytes):
                code = value[:8].rstrip(b"\0")
                encoding = _ENCODINGS.get(code, "utf-8")
                if code == b"UNICODE":
                    encoding = "utf-16-be" if exif.endian == ">" else "utf-16-le"
                value = value[8:].decode(encoding, "replace")
            elif name.startswith("XP"):  # written by Windows
                raw = value if isinstance(value, bytes) else bytes(value)
                value = raw.decode("utf-16-le", "replace")
            yield "EXIF", name, value
    for tag, value in exif.get_ifd(ExifTags.IFD.GPSInfo).items():
        name = ExifTags.GPSTAGS.get(tag, f"0x{tag:04x}")
        if name == "GPSVersionID":
            continue
        if name == "GPSProcessingMethod" and isinstance(value, bytes):
            value = value[8:]
        yield "GPS", name, value


def _iptc(image: Image.Image) -> Iterator[tuple[str, str, Any]]:
    found = IptcImagePlugin.getiptcinfo(image) or {}  # type: ignore[arg-type]
    for (record, number), value in found.items():
        if record != 2 or number == 0:
            continue
        values = value if isinstance(value, list) else [value]
        yield "IPTC", _IPTC.get(number, str(number)), ", ".join(_decode(item) for item in values)


def _xmp(image: Image.Image) -> Iterator[tuple[str, str, Any]]:
    for root in image.getxmp().values():
        blocks = root.get("RDF", {}).get("Description", [])
        for block in blocks if isinstance(blocks, list) else [blocks]:
            for name, value in block.items():
                if name != "about":
                    yield from _flat(name, value)


def _flat(name: str, value: Any) -> Iterator[tuple[str, str, Any]]:
    """Lists of texts become one text. Structures get names like "Flash/Fired"."""
    if isinstance(value, dict):
        for container in ("Seq", "Bag", "Alt", "li", "Description"):
            if container in value:
                yield from _flat(name, value[container])
                return
        if "text" in value:
            yield "XMP", name, value["text"]
            return
        for part, inner in value.items():
            if part not in ("lang", "parseType"):
                yield from _flat(f"{name}/{part}", inner)
    elif isinstance(value, list):
        texts = [item.get("text") if isinstance(item, dict) else item for item in value]
        if all(isinstance(text, str) for text in texts):
            yield "XMP", name, ", ".join(str(text) for text in texts)
        else:
            for number, item in enumerate(value, 1):
                yield from _flat(f"{name}/{number}", item)
    else:
        yield "XMP", name, value


def _texts(image: Image.Image) -> Iterator[tuple[str, str, Any]]:
    """Comments in JPEG files and text blocks in PNG files"""
    yield "Datei", "Format", image.format
    yield "Datei", "Comment", image.info.get("comment")
    for name, value in getattr(image, "text", {}).items():
        if not name.startswith(("XML:", "Raw profile")):
            yield "PNG", name, str(value)


def _decode(value: bytes) -> str:
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("cp1252", "replace")


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        text = _decode(value.rstrip(b"\0 "))
        # Only texts. Everything else would be unreadable.
        return _clean(text, _LONGEST_VALUE) if all(_readable(char) for char in text) else ""
    if isinstance(value, tuple | list):
        if len(value) > _LONGEST_LIST:
            return ""
        return ", ".join(filter(None, (_text(item) for item in value)))
    if isinstance(value, IFDRational | float):
        number = float(value)
        return f"{number:.6g}" if number == number and abs(number) != float("inf") else ""
    return "" if value is None else _clean(str(value), _LONGEST_VALUE)


def _readable(char: str) -> bool:
    return char.isprintable() or char in "\r\n\t"


def _clean(text: str, longest: int) -> str:
    clean = "".join(char if char.isprintable() else " " for char in text.replace("\0", ""))
    # Lone surrogates cannot be stored as UTF-8.
    return " ".join(clean.encode("utf-8", "replace").decode("utf-8").split())[:longest]
