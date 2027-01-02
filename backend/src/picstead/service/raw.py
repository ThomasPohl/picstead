"""What the nightly run has calculated about a photo, for the expert mode of the page.

Everything here is only for looking at it. Each kind of data has a key of its own in the
answer, so that more can follow.
"""

import json
import sqlite3
from collections.abc import Collection
from typing import Any

from picstead.service.people import UNIT, Face, People


def faces(
    snapshot: sqlite3.Connection, people: People, areas: Collection[str], photo: str
) -> dict[str, Any] | None:
    """Why faces have their names, in the order of `people.in_photo`.

    None if the run does not search for faces, or has not done so since this was added.
    """
    model = snapshot.execute("SELECT name, same FROM face_model").fetchone()
    if model is None:
        return None
    known = {
        f"{row['photo']}-{row['x']}-{row['y']}": row
        for row in snapshot.execute("SELECT * FROM face_raw WHERE photo = ?", (photo,))
    }
    found = []
    for face in sorted(people.by_photo.get(photo, []), key=lambda face: face.x):
        row = known.get(face.id)
        if row is None:
            continue
        # After a move to another area, the face no longer belongs to the group of the run.
        grouped = face.group > 0
        found.append(
            {
                "id": face.id,
                "name": people.name_of(face),
                "namedBy": _named_by(people, face),
                "box": [value * 100 / UNIT for value in face.box],
                "score": row["score"],
                "size": round(row["size"]),
                "group": _group(people, face.group) if grouped else None,
                "likeness": row["likeness"] if grouped else None,
                "near": [
                    {**_group(people, number), "likeness": likeness}
                    for number, likeness in json.loads(row["near"])
                    if grouped and _visible(people, number, areas)
                ],
            }
        )
    return {"model": model["name"], "same": model["same"], "found": found}


def _visible(people: People, number: int, areas: Collection[str]) -> bool:
    members = people.by_group.get(number)
    return members is not None and members[0].area in areas


def _group(people: People, number: int) -> dict[str, Any]:
    return {
        "number": number,
        "name": people.groups.get(number),
        "photos": len({face.photo for face in people.by_group[number]}),
    }


def _named_by(people: People, face: Face) -> str | None:
    """Where the name comes from. Also for "nobody", which is an entry by hand too."""
    if face.id in people.single:
        return "face"
    if face.group not in people.groups:
        return None
    labeled = any((member.id, True) in people.labels for member in people.by_group[face.group])
    return "group" if labeled else "learned"
