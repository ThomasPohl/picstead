"""Groups faces that probably show the same person.

First, every face takes over the group of its most similar neighbors, again and again until
nothing changes ("Chinese whispers"). This needs no number of persons. Then groups are
joined as long as their faces are similar on average.
"""

import random

import numpy as np
import numpy.typing as npt

Floats = npt.NDArray[np.float32]

_NEIGHBORS = 20
_ROUNDS = 20
_BLOCK = 1000
# Smaller groups are too uncertain to join others.
_MIN_JOIN = 3


def cluster(features: Floats, same: float) -> list[int]:
    """The number of a group for every row. Rows have the length 1."""
    if not len(features):
        return []
    edges = _edges(features, same)
    groups = list(range(len(features)))
    order = list(groups)
    # Always the same order, so that equal faces give equal groups.
    random.Random(1).shuffle(order)  # noqa: S311
    for _ in range(_ROUNDS):
        changed = False
        for face in order:
            votes: dict[int, float] = {}
            for other, similarity in edges[face].items():
                votes[groups[other]] = votes.get(groups[other], 0.0) + similarity
            if votes:
                best = max(votes, key=lambda group: (votes[group], -group))
                if votes[best] > votes.get(groups[face], 0.0):
                    groups[face] = best
                    changed = True
        if not changed:
            break
    return _join(features, groups, same)


def _edges(features: Floats, same: float) -> list[dict[int, float]]:
    """The most similar faces of each one, in both directions"""
    edges: list[dict[int, float]] = [{} for _ in features]
    count = min(_NEIGHBORS + 1, len(features))
    for start in range(0, len(features), _BLOCK):
        similar = features[start : start + _BLOCK] @ features.T
        nearest = np.argpartition(-similar, count - 1, axis=1)[:, :count]
        for row, others in enumerate(nearest):
            face = start + row
            for other in others.tolist():
                similarity = float(similar[row, other])
                if other != face and similarity >= same:
                    edges[face][other] = edges[other][face] = similarity
    return edges


def _join(features: Floats, groups: list[int], same: float) -> list[int]:
    names, members = np.unique(np.array(groups), return_inverse=True)
    sizes = np.bincount(members)
    large = np.flatnonzero(sizes >= _MIN_JOIN)
    target = np.arange(len(names))
    if len(large) > 1:
        sums = np.zeros((len(names), features.shape[1]), np.float32)
        np.add.at(sums, members, features)
        middles = sums[large] / sizes[large, None]
        counts = sizes[large].astype(np.float32)
        # The product of two middles is the average similarity of all pairs.
        similar = middles @ middles.T
        np.fill_diagonal(similar, -1)
        while True:
            first, second = divmod(int(similar.argmax()), len(large))
            if similar[first, second] < same:
                break
            total = counts[first] + counts[second]
            middles[first] = (
                middles[first] * counts[first] + middles[second] * counts[second]
            ) / total
            counts[first] = total
            target[target == large[second]] = large[first]
            similar[second, :] = similar[:, second] = -1
            gone = similar[first] == -1
            similar[first] = np.where(gone, -1, middles @ middles[first])
            similar[:, first] = similar[first]
    return [int(group) for group in target[members]]


def likeness(
    features: Floats, groups: list[int], least: int, most: int
) -> list[tuple[float | None, list[tuple[int, float]]]]:
    """How similar every face is to its group and to the nearest other ones.

    Each value is the average similarity to the faces of a group. Other groups need at least
    `least` faces to be listed.
    """
    if not groups:
        return []
    names, members = np.unique(np.array(groups), return_inverse=True)
    sizes = np.bincount(members)
    sums = np.zeros((len(names), features.shape[1]), np.float32)
    np.add.at(sums, members, features)
    large = np.flatnonzero(sizes >= least)
    middles = sums[large] / sizes[large, None]
    found: list[tuple[float | None, list[tuple[int, float]]]] = []
    for start in range(0, len(features), _BLOCK):
        block = features[start : start + _BLOCK]
        similar = block @ middles.T
        for row, face in enumerate(block):
            group = members[start + row]
            others = sizes[group] - 1
            own = float(face @ (sums[group] - face)) / others if others else None
            similar[row, large == group] = -1
            best = np.argsort(-similar[row])[:most]
            near = [
                (int(names[large[column]]), round(float(similar[row, column]), 3))
                for column in best
                if large[column] != group
            ]
            found.append((None if own is None else round(own, 3), near))
    return found


def similar_groups(
    features: Floats, groups: list[int], least: float, most: int
) -> list[tuple[int, int, float]]:
    """Pairs of groups that are similar, but not similar enough to be one."""
    names, members = np.unique(np.array(groups), return_inverse=True)
    if len(names) < 2:
        return []
    sums = np.zeros((len(names), features.shape[1]), np.float32)
    np.add.at(sums, members, features)
    similar = sums / np.bincount(members)[:, None]
    similar = similar @ similar.T
    np.fill_diagonal(similar, -1)
    found = []
    for row, name in enumerate(names.tolist()):
        for other in np.argsort(-similar[row])[:most].tolist():
            if similar[row, other] >= least:
                found.append((name, int(names[other]), round(float(similar[row, other]), 3)))
    return found
