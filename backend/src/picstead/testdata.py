"""Creates a folder of artificial photos that covers the awkward cases of real ones.

No real photo is involved, so the result can be shared and used in public tests.
`manifest.json` lists every file with the facts the indexer is expected to find.
"""

import io
import json
import math
import os
import random
import shutil
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from PIL import ExifTags, Image, ImageDraw


class TestDataError(Exception):
    """The test data cannot be created."""

    __test__ = False  # not a pytest class


@dataclass(frozen=True)
class Place:
    name: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class Camera:
    make: str
    model: str
    extension: str
    gps: bool


@dataclass
class Entry:
    """Expected facts about one file."""

    path: str
    case: str
    taken_at: str | None = None
    source: str | None = None
    camera: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    width: int | None = None
    height: int | None = None


PLACES = (
    Place("Hallstatt", 47.5622, 13.6493),
    Place("Hamburg", 53.5461, 9.9661),
    Place("Köln", 50.9413, 6.9583),
    Place("Ostsee", 54.1536, 11.7419),
    Place("Harz", 51.7991, 10.6156),
    Place("Rio", -22.9519, -43.2105),
)
EVENTS = ("Urlaub", "Wanderung", "Geburtstag", "Ausflug_Fähre", "Wochenende")
PHONE = Camera("Apple", "iPhone 16", ".HEIC", True)
OLD_PHONE = Camera("Apple", "iPhone 13", ".JPG", True)
COMPACT = Camera("Panasonic", "DMC-GX80", ".JPG", False)

_CONFIG = """\
# Created by `picstead testdata`. For local tests only.
[storage]
library = "data/library"
service = "data/service"

[server]
secure_cookies = false
{web}
[run]
settle_seconds = 0

[[areas]]
id = "gemeinsam"
name = "Gemeinsam"
path = "fotos/gemeinsam"
members = ["anna", "ben"]

[[areas]]
id = "privat-anna"
name = "Privat Anna"
path = "fotos/privat-anna"
members = ["anna"]
"""


def create(folder: Path, *, count: int, size: int, seed: int = 1, heic: bool = True) -> None:
    if count < 1 or not 64 <= size <= 12000:
        raise TestDataError("count must be positive and size between 64 and 12000")
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise TestDataError(f"{folder} already exists and is not an empty folder")
    if heic:
        try:
            import pillow_heif
        except ImportError as error:
            raise TestDataError(
                "HEIC needs pillow-heif (uv sync --group testdata), or use --no-heic"
            ) from error
        pillow_heif.register_heif_opener()
    folder.mkdir(parents=True, exist_ok=True)
    entries = _Builder(folder, size, random.Random(seed), heic).build(count)
    (folder / "manifest.json").write_text(
        json.dumps([asdict(entry) for entry in entries], ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    web = Path(__file__).resolve().parents[3] / "web" / "dist"
    # A JSON string is also a valid TOML string, including Windows backslashes.
    line = f"web = {json.dumps(str(web), ensure_ascii=False)}\n" if web.is_dir() else ""
    (folder / "config.toml").write_text(_CONFIG.format(web=line), encoding="utf-8")


class _Builder:
    def __init__(self, folder: Path, size: int, rng: random.Random, heic: bool) -> None:
        self.photos = folder / "fotos"
        self.size, self.rng, self.heic = size, rng, heic
        self.entries: list[Entry] = []
        self.number = 1000
        # Real photos contain noise. Without it, files are far too small for speed tests.
        self.noise = Image.frombytes("L", (256, 256), rng.randbytes(256 * 256))

    def build(self, count: int) -> list[Entry]:
        for folder, day, place, camera in self._albums(count):
            self._photo("gemeinsam", folder, "ordinary", day, place, camera)
        self._special_cases()
        return self.entries

    def _albums(self, count: int) -> Iterator[tuple[str, datetime, Place, Camera]]:
        year = 2027
        while count > 0:
            start = datetime(year, self.rng.randint(1, 12), self.rng.randint(1, 25), 9)
            place = self.rng.choice(PLACES)
            camera = self.rng.choice((PHONE, PHONE, OLD_PHONE, COMPACT))
            event = f"{start:%Y%m%d}_{self.rng.choice(EVENTS)}_{place.name}"
            name = event if self.rng.random() < 0.75 else f"{start:%Y-%m}"
            for _ in range(min(count, self.rng.randint(8, 40))):
                when = start + timedelta(minutes=self.rng.randint(0, 3 * 24 * 60 - 1))
                yield f"{year}/{name}", when, place, camera
                count -= 1
            year = year - 1 if year > 2012 else 2027

    def _special_cases(self) -> None:
        event = "2027/20270802_Urlaub_Hallstatt"
        lake = PLACES[0]
        noon = datetime(2027, 8, 3, 12)

        original = self._photo("gemeinsam", event, "duplicate", noon, lake, OLD_PHONE)
        self._copy(original, "gemeinsam/Eingang/IMG_kopie.JPG")
        # The same file in a private area must stay a separate photo.
        self._copy(original, "privat-anna/2027/2027-08/IMG_kopie.JPG")

        scene = self.rng.getrandbits(32)
        for step in range(4):
            when = noon + timedelta(minutes=5, seconds=step)
            self._photo("gemeinsam", event, "series", when, lake, PHONE, scene=scene, shift=step)

        for orientation in (3, 6, 8):
            self._photo(
                "gemeinsam", event, "rotated", noon, lake, OLD_PHONE, orientation=orientation
            )
        self._photo("gemeinsam", event, "wrong-clock", datetime(2020, 1, 1), None, COMPACT)
        self._photo("gemeinsam", "Eingang", "inbox", datetime(2027, 8, 14, 15, 30), lake, PHONE)
        self._photo("privat-anna", "2027/2027-08", "private", noon, PLACES[2], PHONE)

        # Messengers remove all metadata, so only names are left.
        self._bare("gemeinsam/2027/2027-07/IMG-20270711-WA0003.jpg", "messenger", "2027-07-11")
        self._bare(
            "gemeinsam/2027/2027-07/Screenshot_20270712-081530.png",
            "screenshot",
            "2027-07-12T08:15:30",
        )
        self._bare(f"gemeinsam/{event}/ohne Daten & 'ß'.jpg", "folder-date", "2027-08-02", "folder")

        live = self._photo("gemeinsam", event, "live-photo", noon, lake, PHONE)
        movie = Path(live.path).with_suffix(".MOV").as_posix()
        # Placeholders: right names and signature, but not playable.
        self._raw(movie, "live-photo-video", b"\0\0\0\x14ftypqt  \0\0\0\0qt  ")
        self._raw(f"gemeinsam/{event}/P1000999.MP4", "video", b"\0\0\0\x14ftypisom\0\0\0\0isom")
        self._raw("gemeinsam/2012/20120505_Ausflug/MOV01.AVI", "video", b"RIFF\4\0\0\0AVI ")

        intact = (self.photos / original.path).read_bytes()
        self._raw(f"gemeinsam/{event}/kaputt.jpg", "damaged", b"not an image at all")
        self._raw(f"gemeinsam/{event}/leer.jpg", "damaged", b"")
        self._raw(f"gemeinsam/{event}/abgeschnitten.jpg", "truncated", intact[: len(intact) // 2])

        for name in ("Thumbs.db", ".picasa.ini", "Notizen.pdf"):
            self._raw(f"gemeinsam/{event}/{name}", "other", b"placeholder")
        self._raw(f"gemeinsam/{event}/@eaDir/IMG_1.JPG/SYNOPHOTO_THUMB_M.jpg", "ignored", intact)
        self._raw("gemeinsam/#recycle/alt.jpg", "ignored", intact)

    def _photo(
        self,
        area: str,
        folder: str,
        case: str,
        when: datetime,
        place: Place | None,
        camera: Camera,
        *,
        scene: int | None = None,
        shift: int = 0,
        orientation: int = 1,
    ) -> Entry:
        self.number += 1
        extension = ".JPG" if camera.extension == ".HEIC" and not self.heic else camera.extension
        prefix = "P100" if camera is COMPACT else "IMG_"
        path = f"{area}/{folder}/{prefix}{self.number}{extension}"
        size = (self.size, self.size * 3 // 4)
        if self.rng.random() < 0.25:
            size = size[::-1]
        picture = self._draw(size, scene if scene is not None else self.rng.getrandbits(32), shift)

        exif = Image.Exif()
        exif[ExifTags.Base.Make] = camera.make
        exif[ExifTags.Base.Model] = camera.model
        exif[ExifTags.Base.Orientation] = orientation
        exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] = (
            f"{when:%Y:%m:%d %H:%M:%S}"
        )
        entry = Entry(path, case, when.isoformat(), "exif", f"{camera.make} {camera.model}")
        if camera.gps:
            exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.OffsetTimeOriginal] = "+01:00"
        if camera.gps and place is not None:
            entry.latitude = round(place.latitude + self.rng.uniform(-0.02, 0.02), 4)
            entry.longitude = round(place.longitude + self.rng.uniform(-0.02, 0.02), 4)
            exif.get_ifd(ExifTags.IFD.GPSInfo).update(_gps(entry.latitude, entry.longitude))
        # Orientations from 5 on swap the edges for the viewer.
        entry.width, entry.height = size if orientation < 5 else size[::-1]
        self._save(path, picture, when, exif)
        self.entries.append(entry)
        return entry

    def _bare(self, path: str, case: str, taken: str, source: str = "filename") -> None:
        picture = self._draw((self.size, self.size * 3 // 4), self.rng.getrandbits(32), 0)
        # The file date is wrong on purpose: it only says when the file was copied.
        self._save(path, picture, datetime(2028, 1, 5, 18))
        self.entries.append(
            Entry(path, case, taken, source, width=picture.width, height=picture.height)
        )

    def _save(
        self, path: str, picture: Image.Image, modified: datetime, exif: Image.Exif | None = None
    ) -> None:
        target = self._target(path)
        kind = {".heic": "HEIF", ".png": "PNG"}.get(target.suffix.lower(), "JPEG")
        extra = {"exif": exif} if exif is not None else {}
        buffer = io.BytesIO()
        picture.save(buffer, kind, quality=85, **extra)
        target.write_bytes(buffer.getvalue())
        _set_time(target, modified)

    def _copy(self, original: Entry, path: str) -> None:
        shutil.copy2(self.photos / original.path, self._target(path))
        self.entries.append(Entry(**{**asdict(original), "path": path}))

    def _raw(self, path: str, case: str, content: bytes) -> None:
        target = self._target(path)
        target.write_bytes(content)
        _set_time(target, datetime(2027, 8, 3, 12))
        self.entries.append(Entry(path, case))

    def _target(self, path: str) -> Path:
        target = self.photos / path
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def _draw(self, size: tuple[int, int], scene: int, shift: int) -> Image.Image:
        """A simple landscape: sky, sun, hills. `shift` moves the camera a little."""
        rng = random.Random(scene)
        width, height = size
        offset = shift * width // 200
        top = tuple(rng.randint(20, 140) for _ in range(3))
        bottom = tuple(rng.randint(150, 255) for _ in range(3))
        ramp = Image.linear_gradient("L").resize(size)
        image = Image.composite(Image.new("RGB", size, bottom), Image.new("RGB", size, top), ramp)
        draw = ImageDraw.Draw(image)
        radius = height * rng.uniform(0.04, 0.1)
        x, y = width * rng.uniform(0.15, 0.85) + offset, height * rng.uniform(0.1, 0.3)
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(255, 240, 200))
        for layer in range(4):
            base, swing = height * (0.45 + layer * 0.13), height * rng.uniform(0.03, 0.12)
            waves, phase = rng.uniform(1, 4), rng.uniform(0, math.tau)
            color = tuple(rng.randint(20, 190 - layer * 35) for _ in range(3))
            points = [
                (px, base + swing * math.sin(phase + waves * math.tau * (px - offset) / width))
                for px in range(0, width + 16, 16)
            ]
            draw.polygon([(0, height), *points, (width, height)], fill=color)
        grain = Image.new("L", size)
        for left in range(0, width, 256):
            for upper in range(0, height, 256):
                grain.paste(self.noise, (left, upper))
        return Image.blend(image, Image.merge("RGB", (grain, grain, grain)), 0.06)


def _gps(latitude: float, longitude: float) -> dict[int, object]:
    def angle(value: float) -> tuple[float, float, float]:
        degrees, rest = divmod(abs(value), 1)
        minutes, rest = divmod(rest * 60, 1)
        return degrees, minutes, round(rest * 60, 3)

    return {
        ExifTags.GPS.GPSLatitudeRef: "N" if latitude >= 0 else "S",
        ExifTags.GPS.GPSLatitude: angle(latitude),
        ExifTags.GPS.GPSLongitudeRef: "E" if longitude >= 0 else "W",
        ExifTags.GPS.GPSLongitude: angle(longitude),
    }


def _set_time(path: Path, modified: datetime) -> None:
    os.utime(path, (modified.timestamp(), modified.timestamp()))
