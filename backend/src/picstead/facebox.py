"""Places of faces in photos: left, top, width and height"""

from collections.abc import Sequence

Box = tuple[int, int, int, int]

_MIN_OVERLAP = 0.3


def best_match(box: Box, others: Sequence[Sequence[int]]) -> int | None:
    """Which one is the same face. Another model finds it at a slightly different place."""
    shared = [_overlap(box, other) for other in others]
    best = max(range(len(shared)), key=shared.__getitem__, default=None)
    return best if best is not None and shared[best] >= _MIN_OVERLAP else None


def _overlap(first: Sequence[int], second: Sequence[int]) -> float:
    width = min(first[0] + first[2], second[0] + second[2]) - max(first[0], second[0])
    height = min(first[1] + first[3], second[1] + second[3]) - max(first[1], second[1])
    if width <= 0 or height <= 0:
        return 0.0
    shared = width * height
    return shared / (first[2] * first[3] + second[2] * second[3] - shared)
