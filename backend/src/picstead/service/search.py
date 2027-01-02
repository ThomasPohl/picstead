"""Search by date, place, folder name, file name, tag, caption and person.

Every word has to match, but a word may be several things at once: "Mai" is a
month and the start of "Mainz", and "Sommer" is a season and part of "Sommerfest".
Months, seasons and other words of the search itself are known in German and English.
"""

import json
import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from picstead.library import NEWEST_FIRST, UNDATED
from picstead.service import photographers
from picstead.service.tags import key_of
from picstead.text import fold

MAX_LENGTH = 100
MAX_RESULTS = 10_000

_MONTHS = (
    "januar", "februar", "maerz", "april", "mai", "juni",
    "juli", "august", "september", "oktober", "november", "dezember",
)  # fmt: skip
_ENGLISH_MONTHS = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)  # fmt: skip
_SEASONS = {
    "fruehling": (3, 4, 5),
    "fruehjahr": (3, 4, 5),
    "sommer": (6, 7, 8),
    "herbst": (9, 10, 11),
    "winter": (12, 1, 2),
    "spring": (3, 4, 5),
    "summer": (6, 7, 8),
    "autumn": (9, 10, 11),
    "fall": (9, 10, 11),
}
_IGNORED = frozenset(
    {"am", "an", "aus", "der", "die", "im", "in", "und", "von"}
    | {"and", "at", "from", "of", "on", "the", "to"}
)
_FAVORITES = frozenset({"favorit", "favoriten", "favorite", "favorites", "favourite", "favourites"})

_YEARS = re.compile(r"\b((?:19|20)\d\d)\s*(?:-|–|bis|to)\s*((?:19|20)\d\d)\b")
_ISO = re.compile(r"\b((?:19|20)\d\d)-(\d\d)(?:-(\d\d))?\b")
_DAY_MONTH = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.(?:\s?((?:19|20)\d\d))?(?!\d)")
_MONTH_YEAR = re.compile(r"\b(\d{1,2})[./]((?:19|20)\d\d)\b")
# "14. August", "14 August" or "14th of August"
_DAY_NAME = re.compile(r"\b(\d{1,2})(?:\.|st|nd|rd|th)?\s*(?:of\s+)?\b([a-z]{3,})")
# "August 14, 2027"
_NAME_DAY = re.compile(r"\b([a-z]{3,})\s+(\d{1,2})(?:st|nd|rd|th)?\b(?![.:/-]?\d)")

# "IMG_1234.JPG" or "dsc01234". Could also be a folder such as "Sommer2027".
_FILE = re.compile(r"(?<![\w-])(?=[\w-]*[a-z_])([\w-]*\d{3,}[\w-]*)(\.[a-z0-9]{3,4})?(?![\w-])")
# The part of a path after the last slash
_NAME = "lower(replace(path, rtrim(path, replace(path, '/', '')), ''))"

# Position of each photo. A town entered by hand counts more than the file.
SPOTS = """SELECT photo.id, coalesce(town.latitude, file.latitude) AS latitude,
        coalesce(town.longitude, file.longitude) AS longitude
    FROM photo JOIN file ON file.area = photo.area AND file.path = photo.path
    LEFT JOIN log.photo_place ON photo_place.photo = photo.id
    LEFT JOIN log.town ON town.id = photo_place.town"""

Condition = tuple[str, list[Any]]
# West, south, east and north in degrees
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Filters:
    """Exact choices from lists, in addition to the free text."""

    area: str | None = None
    camera: str | None = None
    media: Literal["image", "video"] | None = None
    unknown: Literal["place", "guess", "date", "conflict"] | None = None
    box: Box | None = None
    album: str | None = None
    tag: str | None = None
    # Photos that show the wanted person
    photos: Sequence[str] | None = None
    # Spellings of the wanted photographer
    by: Sequence[str] | None = None
    # Period, both as precise as wanted. Dates only known to the month count if the month fits.
    first: str | None = None
    last: str | None = None

    def conditions(self) -> list[Condition]:
        found: list[Condition] = []
        if self.area:
            found.append(("area = ?", [self.area]))
        if self.camera:
            found.append(("camera = ?", [self.camera]))
        if self.media:
            found.append(("media = ?", [self.media]))
        if self.unknown == "guess":
            found.append(("timeline.estimated", []))
        if self.unknown == "place":
            found.append(("coalesce(timeline.place, 0) = 0", []))
        if self.unknown == "date":
            found.append(("taken_at = ?", [UNDATED]))
        if self.unknown == "conflict":
            found.append(("conflict", []))
        for limit, comparison in ((self.first, ">="), (self.last, "<=")):
            if limit:
                sql = (
                    f"substr(taken_at, 1, {len(limit)}) {comparison} substr(?, 1, length(taken_at))"
                )
                found.append((f"(taken_at <> ? AND {sql})", [UNDATED, limit]))
        if self.tag:
            sql = "timeline.id IN (SELECT photo FROM log.photo_tag WHERE key = ?)"
            found.append((sql, [key_of(self.tag)]))
        if self.photos is not None:
            found.append(_among(self.photos))
        if self.by is not None:
            sql = f"{photographers.NAME} IN (SELECT value FROM json_each(?))"  # noqa: S608
            found.append((sql, [json.dumps(list(self.by))]))
        if self.album:
            sql = """(timeline.album = ? OR timeline.id IN (SELECT photo FROM log.own_album_photo
                JOIN log.own_album ON own_album.id = album
                WHERE album = ? AND own_album.area = timeline.area AND deleted = 0))"""
            found.append((sql, [self.album, self.album]))
        if self.box:
            west, south, east, north = self.box
            sql = f"""timeline.id IN (SELECT id FROM ({SPOTS})
                WHERE longitude BETWEEN ? AND ? AND latitude BETWEEN ? AND ?)"""  # noqa: S608
            found.append((sql, [west, east, south, north]))
        return found


def find(
    snapshot: sqlite3.Connection,
    areas: Sequence[str],
    query: str,
    filters: Filters = Filters(),
    people: Callable[[str], Sequence[str]] | None = None,
) -> tuple[int, list[sqlite3.Row]]:
    """Number of matches and the newest of them. Without any condition, nothing is found.

    `people` names the photos of all people with a name that starts with a word.
    """
    conditions = parse(query, people) + filters.conditions()
    if not conditions:
        return 0, []
    snapshot.create_function("known_word", 2, known_word, deterministic=True)
    marks = ", ".join("?" * len(areas))
    where = " AND ".join([f"area IN ({marks})", *(sql for sql, _ in conditions)])
    values = [*areas, *(value for _, values in conditions for value in values)]
    rows = snapshot.execute(
        f"""SELECT timeline.*, place.name AS place_name, count(*) OVER () AS total
        FROM visible AS timeline LEFT JOIN place ON place.id = timeline.place
        WHERE {where} ORDER BY {NEWEST_FIRST} LIMIT {MAX_RESULTS}""",  # noqa: S608
        values,
    ).fetchall()
    return (rows[0]["total"] if rows else 0), rows


def positions(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[list[Any]]:
    """Where photos were taken, as [longitude, latitude, number of photos, newest photo].

    Photos within about a kilometer are one entry, so that the answer stays small.
    """
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        # SQLite takes the photo from the row with the maximum.
        f"""SELECT avg(longitude), avg(latitude), count(*), visible.id, max(visible.taken_at)
        FROM visible JOIN ({SPOTS}) AS spot ON spot.id = visible.id
        WHERE visible.area IN ({marks}) AND latitude IS NOT NULL
            AND visible.color IS NOT NULL
        GROUP BY round(longitude * 100), round(latitude * 100)""",  # noqa: S608
        areas,
    )
    return [[round(row[0], 4), round(row[1], 4), row[2], row[3]] for row in rows]


def places(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[str]:
    """Towns with photos, those with the most photos first."""
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT name
        FROM visible AS timeline JOIN place ON place.id = timeline.place
        WHERE area IN ({marks}) GROUP BY name ORDER BY count(*) DESC, name LIMIT 30""",  # noqa: S608
        areas,
    )
    return [row["name"] for row in rows]


def cameras(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[str]:
    """Cameras with photos, those with the most photos first."""
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT camera FROM visible WHERE camera IS NOT NULL AND area IN ({marks})
        GROUP BY camera ORDER BY count(*) DESC, camera LIMIT 100""",  # noqa: S608
        areas,
    )
    return [row["camera"] for row in rows]


def parse(query: str, people: Callable[[str], Sequence[str]] | None = None) -> list[Condition]:
    """Translate a query to SQL conditions. Input only ever ends up in the values."""
    text = query[:MAX_LENGTH].casefold()
    for umlaut, letters in (("ä", "ae"), ("ö", "oe"), ("ü", "ue")):
        # Only for the names of months and seasons. Other words keep their spelling below.
        text = re.sub(rf"\b(m|fr){umlaut}", rf"\1{letters}", text)
    conditions: list[Condition] = []

    def take(pattern: re.Pattern[str], build: Any) -> None:
        nonlocal text

        def replace(match: re.Match[str]) -> str:
            condition = build(*match.groups())
            if condition is None:
                return match[0]
            conditions.append(condition)
            return " "

        text = pattern.sub(replace, text)

    take(_YEARS, lambda first, last: ("substr(taken_at, 1, 4) BETWEEN ? AND ?", [first, last]))
    take(_ISO, lambda year, month, day: _date(year, month, day))
    take(_DAY_MONTH, lambda day, month, year: _date(year, month, day))
    take(_MONTH_YEAR, lambda month, year: _date(year, month, None))
    take(_DAY_NAME, _day_and_name)
    take(_NAME_DAY, lambda name, day: _day_and_name(day, name))

    def file(name: str, ending: str | None) -> Condition:
        whole = [_word(word, people(word) if people else ()) for word in fold(name).split()]
        sql = " AND ".join(sql for sql, _ in whole)
        values = [value for _, values in whole for value in values]
        return f"(instr({_NAME}, ?) > 0 OR ({sql}))", [name + (ending or ""), *values]

    take(_FILE, file)
    words = fold(text).split()
    useful = [word for word in words if word not in _IGNORED]
    # "Die" is also a town in France.
    conditions += [
        _word(word, people(word) if people else ())
        for word in useful or (words if not conditions else [])
    ]
    return conditions


def _date(year: str | None, month: str, day: str | None) -> Condition:
    parts = [(1, 4, year), (6, 2, month.zfill(2)), (9, 2, day.zfill(2) if day else None)]
    known = [part for part in parts if part[2]]
    sql = " AND ".join(f"substr(taken_at, {start}, {length}) = ?" for start, length, _ in known)
    return f"({sql})", [value for _, _, value in known]


def _day_and_name(day: str, name: str) -> Condition | None:
    months = _months(name)
    return _date(None, str(months[0]), day) if len(months) == 1 else None


def _months(word: str) -> tuple[int, ...]:
    if len(word) < 3:
        return ()
    for name, season in _SEASONS.items():
        if name == word:
            return season
    # "mrz" and "sept" are common, everything else is the start of the name.
    word = {"mrz": "maerz", "marz": "maerz", "mar": "maerz"}.get(word, word)
    names = enumerate(zip(_MONTHS, _ENGLISH_MONTHS, strict=True), 1)
    return tuple(number for number, both in names if any(name.startswith(word) for name in both))


def known_word(search: str, word: str) -> bool:
    """Whether a word for contents is meant. "Hund" also finds "Hunde", but "Ei" no "Eis".

    Endings of more than two letters make another word, such as "Bahn" and "Bahnhof".
    """
    ending = 2 if len(word) > 2 else 0
    return any(
        known.startswith(word) and len(known) <= len(word) + ending for known in search.split()
    )


def contents(snapshot: sqlite3.Connection, areas: Sequence[str]) -> list[str]:
    """What photos show, the most frequent first"""
    marks = ", ".join("?" * len(areas))
    rows = snapshot.execute(
        f"""SELECT word FROM content JOIN visible ON visible.id = photo
        WHERE visible.area IN ({marks}) GROUP BY word ORDER BY count(*) DESC, word LIMIT 40""",  # noqa: S608
        areas,
    )
    return [row["word"] for row in rows]


def _among(photos: Sequence[str]) -> Condition:
    return "timeline.id IN (SELECT value FROM json_each(?))", [json.dumps(list(photos))]


def _word(word: str, photos: Sequence[str]) -> Condition:
    sql = """instr(folders, ?) > 0
        OR timeline.place IN (SELECT id FROM place WHERE instr(search, ?) > 0)
        OR timeline.id IN (SELECT photo FROM log.photo_tag WHERE instr(search, ?) > 0)
        OR timeline.id IN (SELECT photo FROM log.photo_caption WHERE instr(search, ?) > 0)
        OR timeline.sha256 IN (SELECT sha256 FROM caption WHERE instr(search, ?) > 0)
        OR timeline.id IN (SELECT photo FROM content WHERE word IN
            (SELECT name FROM content_word WHERE known_word(search, ?)))"""
    values: list[Any] = [*[f" {word}"] * 5, word]
    if re.fullmatch(r"(19|20)\d{0,2}", word):
        sql += f" OR substr(taken_at, 1, {len(word)}) = ?"
        values.append(word)
    elif re.fullmatch(r"\d{3,}", word):
        sql += f" OR instr({_NAME}, ?) > 0"
        values.append(word)
    if word in _FAVORITES:
        sql += """ OR timeline.id IN
            (SELECT photo FROM log.edit WHERE field = 'favorite' AND value = 1)"""
    if photos:
        among, found = _among(photos)
        sql += f" OR {among}"
        values += found
    if months := _months(word):
        sql += f" OR substr(taken_at, 6, 2) IN ({', '.join('?' * len(months))})"
        values += [f"{month:02}" for month in months]
    return f"({sql})", values
