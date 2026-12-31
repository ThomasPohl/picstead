"""Finds faces and describes each one with a list of numbers, its features.

Both steps are neural networks in the ONNX format, run by ONNX Runtime. The second one can
be replaced by any model with the usual input: 112 x 112 pixels with the eyes, the nose and
the mouth in fixed places. Features of different models cannot be compared.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
from PIL import Image

Floats = npt.NDArray[np.float32]

_STRIDES = (8, 16, 32)
_MIN_SCORE = 0.8
_MAX_OVERLAP = 0.3
# The detector knows faces from about 10 to 300 pixels. Two sizes cover groups and portraits.
_EDGES = (1008, 320)
# Where the model expects both eyes, the nose and the corners of the mouth
_PLACES = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    np.float32,
)
_FACE = 112


@dataclass(frozen=True)
class Recognizer:
    """How to use a model for features"""

    file: Path
    # Pixels go into the model as (value - mean) / scale.
    mean: float = 0.0
    scale: float = 1.0
    bgr: bool = False


@dataclass(frozen=True)
class Face:
    # Left, top, width and height as parts of the picture
    box: tuple[float, float, float, float]
    score: float
    # Shorter side in pixels of the preview
    size: float
    # Length 1, so that the product of two is their similarity
    features: Floats


class FaceModel:
    def __init__(self, detector: Path, recognizer: Recognizer, threads: int = 0) -> None:
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.log_severity_level = 3
        providers = ["CPUExecutionProvider"]
        self._recognizer = recognizer
        self._detector: Any = onnxruntime.InferenceSession(detector, options, providers=providers)
        self._features: Any = onnxruntime.InferenceSession(
            recognizer.file, options, providers=providers
        )

    def find(self, image: Image.Image, min_size: float) -> list[Face]:
        """All faces that are large enough, from left to right."""
        image = image.convert("RGB")
        found = [self._detect(image, edge) for edge in _EDGES]
        rows = _without_overlaps(np.concatenate(found))
        faces = []
        for row in rows[np.argsort(rows[:, 0])]:
            left, top, width, height = (float(value) for value in row[:4])
            if min(width, height) < min_size:
                continue
            box = (left / image.width, top / image.height, width / image.width)
            faces.append(
                Face(
                    (*box, height / image.height),
                    float(row[14]),
                    min(width, height),
                    self._describe(image, row[4:14].reshape(5, 2)),
                )
            )
        return faces

    def _detect(self, image: Image.Image, edge: int) -> Floats:
        """Rows of left, top, width, height, five points and the score, in pixels"""
        factor = min(1.0, edge / max(image.size))
        size = (max(1, round(image.width * factor)), max(1, round(image.height * factor)))
        small = image.resize(size, Image.Resampling.BILINEAR, reducing_gap=2)
        # The input has to be a multiple of 32.
        width, height = (-(-side // 32) * 32 for side in size)
        pixels = np.zeros((height, width, 3), np.float32)
        pixels[: size[1], : size[0]] = np.asarray(small)[:, :, ::-1]
        outputs = [output.name for output in self._detector.get_outputs()]
        results = dict(
            zip(
                outputs,
                self._detector.run(
                    outputs, {self._detector.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]}
                ),
                strict=True,
            )
        )
        found = []
        for stride in _STRIDES:
            certain, there = (results[f"{kind}_{stride}"].reshape(-1) for kind in ("cls", "obj"))
            score = np.sqrt(np.clip(certain, 0, 1) * np.clip(there, 0, 1))
            good = np.flatnonzero(score >= _MIN_SCORE)
            grid = np.stack([good % (width // stride), good // (width // stride)], 1)
            box = results[f"bbox_{stride}"].reshape(-1, 4)[good]
            points = results[f"kps_{stride}"].reshape(-1, 5, 2)[good]
            extent = np.exp(box[:, 2:]) * stride
            corner = (grid + box[:, :2]) * stride - extent / 2
            points = (points + grid[:, None]) * stride
            found.append(
                np.concatenate([corner, extent, points.reshape(-1, 10), score[good, None]], 1)
            )
        rows = np.concatenate(found).astype(np.float32)
        rows[:, :14] /= factor
        return rows

    def _describe(self, image: Image.Image, points: Floats) -> Floats:
        # Image.transform asks where each pixel of the result comes from.
        matrix = _similarity(_PLACES, points)
        # Without shrinking first, large faces would lose their detail in a coarse grid.
        shrink = max(1, int(np.hypot(matrix[0, 0], matrix[0, 1])))
        if shrink > 1:
            left, top = np.maximum(0, np.floor(points.min(0) - 60 * shrink)).astype(int)
            right, bottom = np.ceil(points.max(0) + 60 * shrink).astype(int)
            area = image.crop((left, top, min(right, image.width), min(bottom, image.height)))
            image = area.reduce(shrink)
            matrix[:, 2] -= (left, top)
            matrix /= shrink
        face = image.transform(
            (_FACE, _FACE),
            Image.Transform.AFFINE,
            tuple(float(value) for value in matrix.reshape(-1)),
            Image.Resampling.BILINEAR,
        )
        pixels = np.asarray(face, np.float32)
        if self._recognizer.bgr:
            pixels = pixels[:, :, ::-1]
        pixels = (pixels - self._recognizer.mean) / self._recognizer.scale
        [result] = self._features.run(
            None, {self._features.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]}
        )
        features = result.reshape(-1).astype(np.float32)
        length = float(np.linalg.norm(features))
        return np.asarray(features / length if length > 0 else features, np.float32)


def _similarity(source: Floats, target: Floats) -> Floats:
    """The 2 x 3 matrix that moves, turns and scales the source points best onto the target."""
    middle, goal = source.mean(0), target.mean(0)
    a, b = source - middle, target - goal
    # A turn with scale is a complex number, so the least squares have a simple solution.
    first, second = a[:, 0] + 1j * a[:, 1], b[:, 0] + 1j * b[:, 1]
    turn = (np.conj(first) * second).sum() / (np.abs(first) ** 2).sum()
    linear = np.array([[turn.real, -turn.imag], [turn.imag, turn.real]])
    return np.concatenate([linear, (goal - linear @ middle)[:, None]], 1).astype(np.float32)


def _without_overlaps(rows: Floats) -> Floats:
    """Of several boxes around one face, only the most certain one stays."""
    kept: list[int] = []
    for index in np.argsort(-rows[:, 14]):
        if all(overlap(rows[index, :4], rows[other, :4]) <= _MAX_OVERLAP for other in kept):
            kept.append(int(index))
    return rows[kept]


def overlap(first: Sequence[float] | Floats, second: Sequence[float] | Floats) -> float:
    """Shared part of two boxes, from 0 to 1"""
    width = min(first[0] + first[2], second[0] + second[2]) - max(first[0], second[0])
    height = min(first[1] + first[3], second[1] + second[3]) - max(first[1], second[1])
    if width <= 0 or height <= 0:
        return 0.0
    shared = float(width * height)
    return shared / (float(first[2] * first[3] + second[2] * second[3]) - shared)
