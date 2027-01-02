"""Separates people in groups of similar faces with the help of corrections by hand.

The groups come from clusters.py, which knows no names. People name whole groups and correct
single faces, and both are examples here:

- If a group got two names, its faces are divided among them.
- A face that looks clearly more like a corrected one than like its own group follows the
  correction. So the same mistake does not come back with the next photo.

Without an example that contradicts a group, the group stays exactly as it is.
"""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from picstead.nightly.clusters import Floats

_ROUNDS = 10
_BLOCK = 1000
# A correction has to fit better than the own group by this much. Blurred faces are a little
# similar to all other blurred ones.
_MARGIN = 0.05


@dataclass(frozen=True)
class Example:
    """What people said about a face. A person is a number, None stands for nobody."""

    # The name is for the whole group with this face. A tuple, because None is an answer too.
    whole: tuple[int | None] | None = None
    # Only for this face. It is stronger.
    single: tuple[int | None] | None = None

    @property
    def shows(self) -> int | None:
        found = self.single or self.whole
        return found[0] if found else None


@dataclass
class Divided:
    groups: list[int]
    # Faces whose correction made a group, by the number of this group
    taught: dict[int, list[int]] = field(default_factory=dict)


def divide(
    features: Floats, groups: list[int], examples: Mapping[int, Example], same: float
) -> Divided:
    """`examples` has the positions of faces. New groups get numbers that were not used yet."""
    result = Divided(list(groups))
    members: defaultdict[int, list[int]] = defaultdict(list)
    for position, number in enumerate(groups):
        members[number].append(position)
    named = {groups[position] for position, example in examples.items() if example.whole}
    unused = max(groups, default=0) + 1
    corrected = sorted(position for position, example in examples.items() if example.single)
    for number in sorted(named):
        for person, part in _by_name(features, members[number], examples):
            if part[0] != members[number][0]:
                for position in part:
                    result.groups[position] = unused
                unused += 1
            followers = _followers(features, part, person, examples, corrected, same)
            for other, moving in followers.items():
                for position in moving:
                    result.groups[position] = unused
                if other is not None:
                    result.taught[unused] = [
                        position for position in corrected if examples[position].shows == other
                    ]
                unused += 1
    return result


def _by_name(
    features: Floats, members: list[int], examples: Mapping[int, Example]
) -> list[tuple[int | None, list[int]]]:
    """One part for each name that the whole group got. Every part keeps the order."""
    fixed: dict[int, int | None] = {}
    seeds: defaultdict[int | None, list[int]] = defaultdict(list)
    for position in members:
        example = examples.get(position)
        if example and example.whole:
            fixed[position] = example.whole[0]
            if example.shows == example.whole[0]:
                seeds[example.whole[0]].append(position)
    names = list(dict.fromkeys(fixed.values()))
    if len(names) == 1 or len(seeds) < len(names):
        # Without a face that really shows the person, there is nothing to compare with.
        return [(names[0], members)] if len(names) == 1 else []
    own = features[members]
    middles = np.stack([_middle(features[seeds[name]]) for name in names])
    must = {row: names.index(fixed[pos]) for row, pos in enumerate(members) if pos in fixed}
    chosen = np.full(len(members), -1)
    for _ in range(_ROUNDS):
        before = chosen
        chosen = (own @ middles.T).argmax(axis=1)
        chosen[list(must)] = list(must.values())
        if np.array_equal(before, chosen):
            break
        middles = np.stack([_middle(own[chosen == index]) for index in range(len(names))])
    return [
        (name, [position for position, to in zip(members, chosen, strict=True) if to == index])
        for index, name in enumerate(names)
    ]


def _followers(
    features: Floats,
    part: list[int],
    person: int | None,
    examples: Mapping[int, Example],
    corrected: list[int],
    same: float,
) -> dict[int | None, list[int]]:
    """Faces that leave a part, by the person they show instead"""
    found: defaultdict[int | None, list[int]] = defaultdict(list)
    others = [position for position in corrected if examples[position].shows != person]
    if not others:
        return found
    free = []
    own = []
    for position in part:
        example = examples.get(position)
        if example is None:
            free.append(position)
        elif example.shows == person:
            own.append(position)
        elif not example.whole:
            # With a name for the group as well, it stays, because the name is attached to it.
            found[example.shows].append(position)
    if not free:
        return found
    rest = [_middle(features[free + own])[None]]
    if own:
        rest.append(features[own])
    here = np.concatenate(rest)
    for start in range(0, len(free), _BLOCK):
        block = free[start : start + _BLOCK]
        stay = (features[block] @ here.T).max(axis=1)
        similar = features[block] @ features[others].T
        nearest = similar.argmax(axis=1)
        best = similar.max(axis=1)
        for row in np.flatnonzero((best >= same) & (best > stay + _MARGIN)).tolist():
            found[examples[others[nearest[row]]].shows].append(block[row])
    return found


def _middle(features: Floats) -> Floats:
    total = features.sum(axis=0)
    length = float(np.linalg.norm(total))
    middle: Floats = total / length if length else total
    return middle
