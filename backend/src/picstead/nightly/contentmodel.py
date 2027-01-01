"""The model that describes pictures with numbers, run by ONNX Runtime."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt
import onnxruntime
from PIL import Image, ImageOps

Floats = npt.NDArray[np.float32]

_EDGE = 224
# The same average and spread of colors as in the training of the model
_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
_SPREAD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)


class ContentModel:
    def __init__(self, file: Path, threads: int = 0) -> None:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        self._session = onnxruntime.InferenceSession(
            str(file), options, providers=["CPUExecutionProvider"]
        )
        self._input = self._session.get_inputs()[0].name

    def describe(self, images: Sequence[Image.Image]) -> Floats:
        pixels = np.stack([_pixels(image) for image in images])
        features: Floats = self._session.run(None, {self._input: pixels})[0]
        lengths: Floats = np.linalg.norm(features, axis=1, keepdims=True).astype(np.float32)
        return features / lengths


def _pixels(image: Image.Image) -> Floats:
    square = ImageOps.fit(image.convert("RGB"), (_EDGE, _EDGE), Image.Resampling.BICUBIC)
    values: Floats = ((np.asarray(square, np.float32) / 255 - _MEAN) / _SPREAD).astype(np.float32)
    return values.transpose(2, 0, 1)
