"""Finds the number that a meter shows in a photo of it.

The printed text around it is easy to read, the number itself is not: displays reflect, and
rolling digits stand between two numbers. So the unit next to it shows where to look. Then
that place is read several times, cut a little differently each time, and the most frequent
result counts. If the results disagree, somebody has to check it.
"""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

import numpy as np
import numpy.typing as npt
from PIL import Image, ImageOps

from picstead.nightly.textmodel import Line

Kind = Literal["power", "gas", "water"]
Box = tuple[float, float, float, float]

_POWER_UNIT = re.compile(r"(?P<digits>[\d.,\s]*?)[iIl|]?\s*[kK][wW][hH]")
_POWER_DIGITS = re.compile(r"[\d.,\s]{3,}k?")
_VOLUME_UNIT = re.compile(r"m\s?[3³]?")
# 1.8.0 is what came from the grid, 2.8.0 what went there.
_REGISTER = re.compile(r"([12])[.,:·]?8[.,:·]?([0-2])")
# German numbers for electricity meters: 1 ABC12 3456 7890
_POWER_NUMBER = re.compile(r"1[A-Z]{3}\d{10}")
_NUMBER = re.compile(r"\d{6,10}")
_GAS = re.compile(r"\bbar\b|DVGW|Gas|\bG\s?[1246]\b|Qmax", re.IGNORECASE)
_WATER = re.compile(r"\bQ\s?[n3]\b|\bR\s?\d{2,3}\b|Wasser|\bM?WM\b|\bWG\b|°C.*MAP", re.IGNORECASE)
# The share of readings that have to agree
_SURE = 0.6
_MIN_SCORE = 0.8


class Reader(Protocol):
    def lines(self, image: Image.Image) -> list[Line]: ...
    def read(self, images: Sequence[Image.Image]) -> list[tuple[str, float]]: ...


@dataclass(frozen=True)
class Reading:
    kind: Kind | None
    # As printed, without zeros in front: "24315.627". None if it cannot be read
    value: str | None
    # Which of several numbers a power meter shows: "1.8.0"
    register: str | None
    # The number of the meter itself
    meter: str | None
    sure: bool


def read_meter(image: Image.Image, reader: Reader) -> Reading:
    lines = reader.lines(image)
    text = "\n".join(line.text for line in lines)
    if power := _power(image, lines, reader):
        value, register, sure = power
        texts = (re.sub(r"\s", "", line.text) for line in lines)
        meter = next((text for text in texts if _POWER_NUMBER.fullmatch(text)), None)
        return Reading("power", value, register, meter, sure)
    kind: Kind | None = "gas" if _GAS.search(text) else "water" if _WATER.search(text) else None
    value, sure = _volume(image, lines, reader) or (None, False)
    return Reading(kind, value, None, _printed_number(lines, value), sure)


def _printed_number(lines: Sequence[Line], value: str | None) -> str | None:
    """The one in the largest letters, and if it is there twice, this one"""
    shown = re.sub(r"\D", "", value or "")
    sizes: defaultdict[str, float] = defaultdict(float)
    for line in lines:
        if not _NUMBER.fullmatch(line.text) or line.score < _MIN_SCORE:
            continue
        # A line with zeros in front or the same digits is the reading itself.
        if line.text.startswith("00") or (shown and line.text.startswith(shown[:5])):
            continue
        sizes[line.text] += line.height
    return max(sizes, key=lambda number: sizes[number], default=None)


def _power(
    image: Image.Image, lines: Sequence[Line], reader: Reader
) -> tuple[str | None, str | None, bool] | None:
    """None if this is no power meter"""
    found = None
    for unit in lines:
        match = _POWER_UNIT.fullmatch(unit.text)
        if not match:
            continue
        if re.search(r"\d{3}", match["digits"]):
            # The digits and the smaller unit are one line.
            area = (unit.left, unit.top, unit.right, unit.bottom)
            height = unit.height
            digits_left = unit.left
            cuts = _vary(area, height * 0.04)
        else:
            height = 2 * unit.height
            right = unit.left + 0.1 * unit.height
            beside = [
                line
                for line in lines
                if _POWER_DIGITS.fullmatch(line.text)
                and not _code(line.text)
                and line.height > 1.1 * unit.height
                and line.bottom > unit.top
                and line.top < unit.bottom
                and unit.left - 9 * unit.height < line.left < unit.left
            ]
            digits_left = min((line.left for line in beside), default=unit.left - 6.2 * unit.height)
            top, bottom = unit.bottom - 1.95 * unit.height, unit.bottom + 0.2 * unit.height
            cuts = _vary((digits_left, top, right, bottom), height * 0.06)
        value, sure = _vote(image, reader, cuts, _whole_number)
        register = _register(image, lines, reader, digits_left, unit.bottom, height)
        found = value, register, sure and register is not None
        if value:
            break
    return found


def _register(
    image: Image.Image,
    lines: Sequence[Line],
    reader: Reader,
    right: float,
    bottom: float,
    height: float,
) -> str | None:
    """The small code left of the number. A display without one shows only one number."""
    for line in lines:
        near = right - 2 * height < line.right < right + 0.2 * height
        if near and abs(line.bottom - bottom) < height and (code := _code(line.text)):
            return code
    # The distance depends on whether the unit belongs to the line with the number.
    for far, close in ((0.75, 0.1), (1.05, 0.25)):
        box = (
            *(right - far * height, bottom - 0.65 * height),
            *(right - close * height, bottom - 0.12 * height),
        )
        # Anything else that is read there is no code at all, so a few votes are enough.
        code, sure = _vote(image, reader, _vary(box, height * 0.05), _code, 0.25)
        if sure:
            return code
    return None


def _code(text: str) -> str | None:
    match = _REGISTER.fullmatch(text.strip(" .,:"))
    return f"{match[1]}.8.{match[2]}" if match else None


def _volume(image: Image.Image, lines: Sequence[Line], reader: Reader) -> tuple[str, bool] | None:
    """Rolling digits left of "m³", the decimals often on red"""
    units = [line for line in lines if _VOLUME_UNIT.fullmatch(line.text) and line.score > 0.5]
    for unit in sorted(units, key=lambda line: -line.height):
        strip = _strip(image, unit)
        if strip is None:
            continue
        left, top, right, bottom, red = strip
        height = bottom - top
        value, sure = _vote(
            image, reader, _vary((left, top, red or right, bottom), height * 0.1), _rolling_digits
        )
        if not value:
            continue
        if red is None:
            return value, sure
        decimals, sure_too = _vote(
            image,
            reader,
            _vary((red + 0.05 * height, top, right, bottom), height * 0.1),
            _decimals,
        )
        return (f"{value}.{decimals}" if decimals and sure_too else value), sure
    return None


def _strip(
    image: Image.Image, unit: Line
) -> tuple[float, float, float, float, float | None] | None:
    """The dark strip with the digits, and where its red part begins"""
    size = unit.height
    frame = (
        max(0, int(unit.left - 14 * size)),
        max(0, int(unit.top - 1.2 * size)),
        max(1, int(unit.left + 0.1 * size)),
        min(image.height, int(unit.bottom + 1.2 * size)),
    )
    if frame[2] - frame[0] < 20 or frame[3] - frame[1] < 10:
        return None
    pixels = np.asarray(image.convert("RGB").crop(frame), np.float32)
    colors = pixels[:, :, 0], pixels[:, :, 1]
    middle = slice(int(1.3 * size), int(2.1 * size))
    # Red and black are both dark in green, the label around them is bright.
    columns = np.median(colors[1][middle], axis=0)
    bright = np.percentile(colors[1], 90)
    dark = _smooth(columns, int(size / 8)) < 0.72 * bright
    ends = np.nonzero(dark)[0]
    if not len(ends) or len(columns) - ends[-1] > 2.5 * size:
        return None
    right = int(ends[-1])
    # Reflections may interrupt it for a moment.
    gap = int(0.5 * size)
    left = right
    for column in ends[::-1]:
        if left - column > gap:
            break
        left = int(column)
    if right - left < 3 * size:
        return None
    rows = np.median(colors[1][:, left:right], axis=1) < 0.72 * bright
    center = int(1.7 * size)
    top = bottom = min(center, len(rows) - 1)
    while top > 0 and rows[top - 1]:
        top -= 1
    while bottom < len(rows) - 1 and rows[bottom + 1]:
        bottom += 1
    if not 0.6 * size < bottom - top < 3 * size:
        return None
    redness = np.median((colors[0] - colors[1])[top:bottom, left:right], axis=0) > 45
    reds = np.nonzero(_smooth(redness.astype(np.float32), int(size / 8)) > 0.5)[0]
    red = left + int(reds[0]) if len(reds) > size else None
    x, y = frame[0], frame[1]
    return x + left, y + top, x + right, y + bottom, None if red is None else x + red


def _smooth(values: npt.NDArray[np.float32], width: int) -> npt.NDArray[np.float32]:
    width = max(1, width)
    padded = np.pad(values, width // 2, mode="edge")
    smooth = np.convolve(padded, np.ones(width) / width, "same")
    return smooth[width // 2 : width // 2 + len(values)].astype(np.float32)


def _vary(box: Box, step: float) -> Iterator[Box]:
    """The same place, cut a little differently"""
    left, top, right, bottom = box
    for across in (0.0, 1.0, 2.0):
        for up, down in ((0, 0), (1, 1), (-1, 1), (1, -1), (-1, -1)):
            yield left - across * step, top - up * step, right, bottom + down * step


def _vote(
    image: Image.Image,
    reader: Reader,
    boxes: Iterable[Box],
    understand: Callable[[str], str | None],
    enough: float = _SURE,
) -> tuple[str | None, bool]:
    cuts = []
    for left, top, right, bottom in boxes:
        box = (
            max(0, round(left)),
            max(0, round(top)),
            min(image.width, round(right)),
            min(image.height, round(bottom)),
        )
        if box[2] - box[0] > 4 and box[3] - box[1] > 4:
            cut = image.crop(box)
            cuts += [cut, ImageOps.autocontrast(cut.convert("L"), cutoff=1)]
    votes: defaultdict[str, float] = defaultdict(float)
    for text, score in reader.read(cuts):
        if value := understand(text):
            votes[value] += score
    if not votes:
        return None, False
    best = max(votes, key=lambda value: votes[value])
    agree = votes[best] >= 0.8 * sum(votes.values())
    return best, agree and votes[best] >= enough * len(cuts)


def _whole_number(text: str) -> str | None:
    text = re.sub(r"\s*[kK]?[wW]?[hH]?$", "", text).replace(" ", "").strip(".,-")
    if not re.fullmatch(r"\d{3,8}", text):
        return None
    return text.lstrip("0") or "0"


def _rolling_digits(text: str) -> str | None:
    """Meters for gas and water have at least five, so with fewer the first ones are missing."""
    match = re.fullmatch(r"(\d{5,6})(?:[.,]+(\d\d)?\d*)?", text.replace(" ", "").strip("-"))
    if not match:
        return None
    return (match[1].lstrip("0") or "0") + (f".{match[2]}" if match[2] else "")


def _decimals(text: str) -> str | None:
    """The first two. The next one is usually moving, and nobody needs single liters."""
    match = re.match(r"[.,]?(\d\d)", text.replace(" ", ""))
    return match[1] if match else None
