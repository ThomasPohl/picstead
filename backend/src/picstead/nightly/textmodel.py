"""The models that find and read text in pictures, run by ONNX Runtime.

One model marks where text is, the other one reads a single line. The steps in between follow
PaddleOCR, for which the models were made.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
import onnxruntime
from PIL import Image

Floats = npt.NDArray[np.float32]
Point = tuple[float, float]

_SHORT_EDGE = 736
_THRESHOLD = 0.3
_MIN_SCORE = 0.5
_GROW = 1.6
_LINE_HEIGHT = 48
_LINE_WIDTH = 320
_LONGEST = 3200
# Upright text in a box that is this much higher than wide runs up or down.
_VERTICAL = 1.5


@dataclass(frozen=True)
class Line:
    text: str
    score: float
    # Top left, top right, bottom right, bottom left
    corners: tuple[Point, Point, Point, Point]

    @property
    def left(self) -> float:
        return min(x for x, _ in self.corners)

    @property
    def right(self) -> float:
        return max(x for x, _ in self.corners)

    @property
    def top(self) -> float:
        return (self.corners[0][1] + self.corners[1][1]) / 2

    @property
    def bottom(self) -> float:
        return (self.corners[2][1] + self.corners[3][1]) / 2

    @property
    def height(self) -> float:
        return math.dist(self.corners[0], self.corners[3])


class TextModel:
    def __init__(self, finder: Path, reader: Path, threads: int = 0) -> None:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        self._finder, self._reader = (
            onnxruntime.InferenceSession(str(file), options, providers=["CPUExecutionProvider"])
            for file in (finder, reader)
        )
        signs = self._reader.get_modelmeta().custom_metadata_map["character"].split("\n")
        # The first one stands for "nothing new here".
        self._signs = ["", *signs, " "]

    def lines(self, image: Image.Image) -> list[Line]:
        """All text in a picture"""
        found = []
        for corners in self._find(image):
            cut = _cut(image, corners)
            options = [cut]
            if cut.height > _VERTICAL * cut.width:
                options = [cut.transpose(way) for way in _TURNS]
            text, score = max(self.read(options), key=lambda result: result[1])
            if text.strip():
                found.append(Line(text.strip(), score, corners))
        return found

    def read(self, images: Sequence[Image.Image]) -> list[tuple[str, float]]:
        """The text of pictures that each show one line, and how sure that is"""
        return [self._read(image) for image in images]

    def _find(self, image: Image.Image) -> list[tuple[Point, Point, Point, Point]]:
        scale = max(1.0, _SHORT_EDGE / min(image.size))
        width, height = (max(32, round(edge * scale / 32) * 32) for edge in image.size)
        small = image.convert("RGB").resize((width, height), Image.Resampling.BILINEAR)
        name = self._finder.get_inputs()[0].name
        marks: Floats = self._finder.run(None, {name: _pixels(small)[None]})[0][0, 0]
        across, down = image.width / width, image.height / height
        found = []
        for points in _regions(marks > _THRESHOLD):
            corners = smallest_rectangle(points)
            if corners is None or _average(marks, points) < _MIN_SCORE:
                continue
            grown = _grow(corners)
            if min(math.dist(grown[0], grown[1]), math.dist(grown[0], grown[3])) < 5:
                continue
            first, second, third, fourth = ((x * across, y * down) for x, y in grown)
            found.append((first, second, third, fourth))
        return sorted(found, key=lambda corners: (corners[0][1], corners[0][0]))

    def _read(self, image: Image.Image) -> tuple[str, float]:
        width = math.ceil(_LINE_HEIGHT * image.width / max(1, image.height))
        width = min(_LONGEST, max(8, width))
        small = image.convert("RGB").resize((width, _LINE_HEIGHT), Image.Resampling.BILINEAR)
        pixels = np.zeros((1, 3, _LINE_HEIGHT, max(width, _LINE_WIDTH)), np.float32)
        pixels[0, :, :, :width] = _pixels(small)
        name = self._reader.get_inputs()[0].name
        chances: Floats = self._reader.run(None, {name: pixels})[0][0]
        best = chances.argmax(axis=1)
        text, scores = "", []
        for position, sign in enumerate(best):
            if sign and (position == 0 or sign != best[position - 1]):
                text += self._signs[sign]
                scores.append(float(chances[position, sign]))
        return text, float(np.mean(scores)) if scores else 0.0


_TURNS = (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270)


def _pixels(image: Image.Image) -> Floats:
    """Blue, green and red from -1 to 1"""
    values: Floats = np.asarray(image, np.float32)[:, :, ::-1] / 127.5 - 1
    return values.transpose(2, 0, 1)


def _cut(image: Image.Image, corners: Sequence[Point]) -> Image.Image:
    """The content of a tilted rectangle, upright"""
    first, second, third, fourth = corners
    width = max(1, round(max(math.dist(first, second), math.dist(fourth, third))))
    height = max(1, round(max(math.dist(first, fourth), math.dist(second, third))))
    return image.transform(
        (width, height),
        Image.Transform.QUAD,
        (*first, *fourth, *third, *second),
        Image.Resampling.BICUBIC,
    )


def _regions(mask: npt.NDArray[np.bool_]) -> list[npt.NDArray[np.int64]]:
    """Connected areas, each as rows of y, first x and last x"""
    padded = np.pad(mask, ((0, 0), (1, 1))).astype(np.int8)
    change = np.diff(padded, axis=1)
    rows, starts = np.nonzero(change == 1)
    ends = np.nonzero(change == -1)[1] - 1
    parent = list(range(len(rows)))

    def root(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    first_of_row = np.searchsorted(rows, np.arange(len(mask) + 1))
    for row in range(1, len(mask)):
        above, last_above = first_of_row[row - 1], first_of_row[row]
        for item in range(first_of_row[row], first_of_row[row + 1]):
            while above < last_above and ends[above] < starts[item] - 1:
                above += 1
            other = above
            while other < last_above and starts[other] <= ends[item] + 1:
                parent[root(int(other))] = root(int(item))
                other += 1
    groups: dict[int, list[int]] = {}
    for item in range(len(rows)):
        groups.setdefault(root(item), []).append(item)
    runs = np.stack([rows, starts, ends], axis=1)
    return [runs[items] for items in groups.values()]


def _average(marks: Floats, runs: npt.NDArray[np.int64]) -> float:
    values = [marks[row, start : end + 1] for row, start, end in runs]
    return float(np.concatenate(values).mean())


def smallest_rectangle(
    runs: npt.NDArray[np.int64],
) -> tuple[Point, Point, Point, Point] | None:
    """The smallest rectangle around a region, tilted if necessary"""
    points = np.concatenate([runs[:, [1, 0]], runs[:, [2, 0]]]).astype(float)
    hull = _hull(points)
    if len(hull) < 3:
        return None
    best: tuple[float, npt.NDArray[np.float64]] | None = None
    for index in range(len(hull)):
        edge = hull[(index + 1) % len(hull)] - hull[index]
        along = edge / np.hypot(*edge)
        axes = np.stack([along, [-along[1], along[0]]])
        turned = hull @ axes.T
        low, high = turned.min(axis=0), turned.max(axis=0)
        area = float(np.prod(high - low))
        if best is None or area < best[0]:
            box = [[low[0], low[1]], [high[0], low[1]], [high[0], high[1]], [low[0], high[1]]]
            best = area, np.array(box) @ axes
    if best is None:
        return None
    # The two on the left first, then each pair from top to bottom
    left, right = np.split(best[1][np.argsort(best[1][:, 0], kind="stable")], 2)
    (top_left, bottom_left), (top_right, bottom_right) = (
        side[np.argsort(side[:, 1], kind="stable")] for side in (left, right)
    )
    first, second, third, fourth = (
        (float(x), float(y)) for x, y in (top_left, top_right, bottom_right, bottom_left)
    )
    return first, second, third, fourth


def _hull(points: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    ordered = [(float(x), float(y)) for x, y in np.unique(points, axis=0)]

    def half(found: Sequence[Point]) -> list[Point]:
        chain: list[Point] = []
        for x, y in found:
            while len(chain) > 1:
                (ax, ay), (bx, by) = chain[-2:]
                if (bx - ax) * (y - ay) - (by - ay) * (x - ax) > 0:
                    break
                chain.pop()
            chain.append((x, y))
        return chain[:-1]

    return np.array(half(ordered) + half(ordered[::-1]))


def _grow(corners: Sequence[Point]) -> list[Point]:
    """The model marks only the middle of the letters."""
    first, second, third, fourth = (np.array(corner) for corner in corners)
    across, down = second - first, fourth - first
    width, height = float(np.hypot(*across)) or 1.0, float(np.hypot(*down)) or 1.0
    margin = width * height * _GROW / (2 * (width + height))
    x, y = across / width * margin, down / height * margin
    grown = (first - x - y, second + x - y, third + x + y, fourth - x + y)
    return [(float(point[0]), float(point[1])) for point in grown]
