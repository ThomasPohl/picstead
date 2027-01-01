"""Stacks as the app shows them: found by the nightly run, corrected by hand.

A stack is only a view. The timeline shows its cover, the search and all other pages
show every photo. Corrections belong to photos and not to stacks, so they survive when
the nightly run finds other members:

- `cover` makes a photo the cover of its stack. The latest choice counts.
- `split` starts a new stack at a photo. Splitting at every photo dissolves the stack.
"""

import sqlite3
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import groupby


@dataclass
class Stacks:
    # Photos below a cover
    hidden: set[str] = field(default_factory=set)
    # Number of hidden photos by area and month
    months: Counter[tuple[str, str]] = field(default_factory=Counter)
    # Members in order of time, by cover
    members: dict[str, list[str]] = field(default_factory=dict)
    cover_of: dict[str, str] = field(default_factory=dict)

    def size(self, photo: str) -> int:
        return len(self.members.get(photo, ()))


def load(snapshot: sqlite3.Connection) -> Stacks:
    """All stacks of all areas. A stack never spans several areas, also not by hand."""
    rows = snapshot.execute(
        """SELECT stack.stack, visible.id, visible.area, visible.taken_at,
            visible.id IN (SELECT photo FROM log.edit WHERE field = 'split' AND value = 1)
                AS split,
            coalesce(chosen.number, 0) AS chosen, stack.rank
        FROM stack JOIN visible ON visible.id = stack.photo
        LEFT JOIN (SELECT photo, max(number) AS number FROM log.change
            WHERE field = 'cover' GROUP BY photo) AS chosen ON chosen.photo = visible.id
        ORDER BY stack.stack, visible.area, visible.taken_at, visible.id"""
    )
    stacks = Stacks()
    for _, found in groupby(rows, key=lambda row: (row["stack"], row["area"])):
        part: list[sqlite3.Row] = []
        for row in found:
            if row["split"]:
                _add(stacks, part)
                part = []
            part.append(row)
        _add(stacks, part)
    return stacks


def photos(
    snapshot: sqlite3.Connection, stacks: Stacks, areas: Sequence[str], photo: str
) -> list[sqlite3.Row]:
    """The whole stack of a photo, newest first. A photo without a stack stands alone."""
    ids = stacks.members.get(stacks.cover_of.get(photo, ""), [photo])
    return snapshot.execute(
        f"""SELECT timeline.*, place.name AS place_name
        FROM visible AS timeline LEFT JOIN place ON place.id = timeline.place
        WHERE timeline.id IN ({", ".join("?" * len(ids))})
            AND area IN ({", ".join("?" * len(areas))})
        ORDER BY taken_at DESC, timeline.id DESC""",  # noqa: S608
        (*ids, *areas),
    ).fetchall()


def _add(stacks: Stacks, part: list[sqlite3.Row]) -> None:
    if len(part) < 2:
        return
    # Without a choice an edited version, otherwise the first one
    cover = max(part, key=lambda row: (int(row["chosen"]), int(row["rank"])))["id"]
    stacks.members[cover] = [row["id"] for row in part]
    for row in part:
        stacks.cover_of[row["id"]] = cover
        if row["id"] != cover:
            stacks.hidden.add(row["id"])
            stacks.months[row["area"], row["taken_at"][:7]] += 1
