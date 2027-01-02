"""Photos whose sources name very different dates, and what people decided about them.

A decision is either made for some photos, see taken.py, or it is a rule for an area: one source
counts more than another one whenever both contradict each other. Rules also count for photos
that arrive later. A date by hand counts more than every rule.

What the rules mean for each photo is kept in a table. Like in nearby.py, the service fills it
once after every run and every change that matters, because the nightly run knows no rules.
"""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Literal, get_args

from picstead.conflicts import contradict
from picstead.database import transaction
from picstead.service.changes import DATABASE

# The most exact one first. The date of the file is no source here: it changes with every copy.
Source = Literal["exif", "video", "filename", "container", "export", "folder"]
SOURCES: tuple[Source, ...] = get_args(Source)

_MAX_GROUPS = 100
_COVERS = 4


def set_rule(
    log: sqlite3.Connection,
    *,
    id: str,
    user: str,
    area: str,
    prefer: Source,
    over: Source,
    active: bool,
) -> None:
    """Sending the same change again has no effect."""
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with transaction(log):
        added = log.execute(
            """INSERT INTO date_rule_change (id, made_at, user, area, prefer, over, active)
            VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING""",
            (id, now, user, area, prefer, over, active),
        ).rowcount
        if not added:
            return
        log.execute(
            """DELETE FROM date_rule WHERE area = ?
                AND (prefer = ? AND over = ? OR prefer = ? AND over = ?)""",
            (area, prefer, over, over, prefer),
        )
        if active:
            log.execute(
                "INSERT INTO date_rule (area, prefer, over) VALUES (?, ?, ?)",
                (area, prefer, over),
            )


def update(snapshot: sqlite3.Connection, folder: Path) -> None:
    """Brings the table `ruled_date` up to date. Nearly always there is nothing to do."""
    state = snapshot.execute(
        """SELECT (SELECT coalesce(max(id), 0) FROM main.run)
            || '-' || (SELECT coalesce(max(number), 0) FROM log.date_rule_change)
            || '-' || (SELECT coalesce(max(number), 0) FROM log.area_change)"""
    ).fetchone()[0]
    known = snapshot.execute("SELECT state FROM log.ruled_state").fetchone()
    if known and known[0] == state:
        return
    found = list(_ruled(snapshot))
    connection = sqlite3.connect(folder / DATABASE, timeout=10, isolation_level=None)
    with closing(connection) as log, transaction(log):
        log.execute("DELETE FROM ruled_date")
        log.executemany("INSERT INTO ruled_date (photo, value, source) VALUES (?, ?, ?)", found)
        log.execute("DELETE FROM ruled_state")
        log.execute("INSERT INTO ruled_state (state) VALUES (?)", (state,))


def _ruled(snapshot: sqlite3.Connection) -> Iterator[tuple[str, str, str]]:
    rules = {tuple(row) for row in snapshot.execute("SELECT area, prefer, over FROM log.date_rule")}
    if not rules:
        return
    # Not the view `dated`, because that one already knows what the rules say.
    photos = snapshot.execute(
        """SELECT timeline.id, coalesce(photo_area.area, timeline.area) AS area,
            taken_at, taken_source, json_group_object(source, value) AS claims
        FROM main.timeline JOIN main.photo ON photo.id = timeline.id
        JOIN main.claim ON claim.area = photo.area AND claim.path = photo.path
            AND field = 'taken_at'
        LEFT JOIN log.photo_area ON photo_area.photo = timeline.id
        WHERE conflict GROUP BY timeline.id"""
    )
    for row in photos:
        area, value, source = row["area"], row["taken_at"], row["taken_source"]
        claims = json.loads(row["claims"])
        others = _against(claims, value, source)
        if better := next((name for name in others if (area, name, source) in rules), None):
            yield row["id"], claims[better], better
        elif all((area, source, name) in rules for name in others):
            yield row["id"], value, source


def _against(claims: dict[str, str], value: str, source: str) -> list[Source]:
    return [
        name
        for name in SOURCES
        if name != source and name in claims and contradict(claims[name], name, value, source)
    ]


def count(snapshot: sqlite3.Connection, areas: Sequence[str]) -> int:
    marks = ", ".join("?" * len(areas))
    return int(
        snapshot.execute(
            f"SELECT count(*) FROM visible WHERE conflict AND area IN ({marks})",  # noqa: S608
            areas,
        ).fetchone()[0]
    )


def find(snapshot: sqlite3.Connection, areas: Sequence[str]) -> dict[str, Any]:
    """Photos that wait for a decision. Those with the same folder, camera and sources together."""
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT visible.id, visible.area, photo.area AS home, photo.path, camera,
            taken_at, taken_source, json_group_object(claim.source, claim.value) AS claims
        FROM visible JOIN main.photo ON photo.id = visible.id
        JOIN main.claim ON claim.area = photo.area AND claim.path = photo.path
            AND field = 'taken_at'
        WHERE conflict AND visible.area IN ({marks})
        GROUP BY visible.id ORDER BY taken_at, visible.id""",  # noqa: S608
        areas,
    )
    groups: defaultdict[tuple[Any, ...], list[tuple[sqlite3.Row, dict[str, str]]]]
    groups = defaultdict(list)
    for row in rows:
        claims = {
            name: value for name, value in json.loads(row["claims"]).items() if name in SOURCES
        }
        # The folders of an area are only for its members.
        parent = str(PurePosixPath(row["path"]).parent) if row["home"] in areas else ""
        against = _against(claims, row["taken_at"], row["taken_source"])
        key = (
            row["area"],
            "" if parent == "." else parent,
            row["camera"],
            row["taken_source"],
            tuple(name for name in SOURCES if name in claims),
            tuple(against),
        )
        groups[key].append((row, claims))
    # The largest ones first, because one decision does most there.
    ordered = sorted(groups.items(), key=lambda item: -len(item[1]))
    return {
        "total": sum(map(len, groups.values())),
        "groups": [_group(key, photos) for key, photos in ordered[:_MAX_GROUPS]],
        "more": max(0, len(ordered) - _MAX_GROUPS),
        "rules": [
            dict(row)
            for row in snapshot.execute(
                f"""SELECT area, prefer, over FROM log.date_rule
                WHERE area IN ({marks}) ORDER BY area, prefer, over""",  # noqa: S608
                areas,
            )
        ],
    }


def _group(
    key: tuple[Any, ...], photos: list[tuple[sqlite3.Row, dict[str, str]]]
) -> dict[str, Any]:
    area, folder, camera, source, known, against = key
    dates = {name: sorted(claims[name] for _, claims in photos) for name in known}
    return {
        "area": area,
        "folder": folder,
        "camera": camera,
        # The one that counts until somebody decides
        "source": source,
        "against": against,
        "choices": [
            {"source": name, "first": values[0], "last": values[-1]}
            for name, values in dates.items()
        ],
        "photos": [row["id"] for row, _ in photos],
        "covers": [row["id"] for row, _ in photos[:: max(1, len(photos) // _COVERS)]][:_COVERS],
    }
