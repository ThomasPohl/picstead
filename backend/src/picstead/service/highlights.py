"""Small surprises on the first page: collages and earlier trips, other ones every day.

Everybody sees the same ones for a whole day, because chance depends on nothing but the day
and the theme. A theme that hurts or bores can be hidden for good, for each account.
"""

import hashlib
import json
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from picstead.database import transaction
from picstead.service.review import SCREENSHOTS
from picstead.service.trips import Trip

MAX_THEME = 120
PHOTOS = 6
_COLLAGES = 3
# Enough to choose from, and something that somebody takes photos of now and then
_LEAST_PHOTOS = 12
_LEAST_DAYS = 4
# The days around today in earlier years
_NEAR_DAYS = 4
# What the model recognizes contains a lot that nobody wants to look at again.
WORDS = frozenset(
    """Strand Meer Welle Klippe Insel Leuchtturm Hafen See Fluss Wasserfall Berg Gletscher Wald
    Wiese Garten Blume Rose Sonnenblume Tulpe Mohn Lavendel Laub Schnee Nebel Regenbogen Wolken
    Sonnenuntergang Sterne Mond Polarlicht Hund Katze Pferd Schaf Ziege Ente Schwan
    Meerschweinchen Eichhörnchen Igel Elefant Giraffe Löwe Affe Pinguin Robbe Delfin Fisch Vogel
    Möwe Storch Papagei Flamingo Schmetterling Gruppenfoto Selfie Weihnachten Weihnachtsmarkt
    Plätzchen Ostern Karneval Lagerfeuer Tanz Konzert Riesenrad Karussell Grillen Picknick Kuchen
    Waffel Eisbecher Oldtimer Zug Heißluftballon Schiff Segelboot Kanu Traktor Seilbahn Stadt Dorf
    Burg Ruine Brücke Windmühle Fachwerkhaus Hütte Zoo Spielplatz Zelt Schneemann Sandburg
    Drachen Brettspiel Wandern Klettern Skifahren Schlitten Schwimmen Tauchen
    Reiten""".split()  # noqa: SIM905
)


@dataclass(frozen=True)
class Source:
    """What the themes are made of, for the areas of one account"""

    snapshot: sqlite3.Connection
    areas: Sequence[str]
    # Names of people, and the photos of one
    people: Sequence[str]
    photos_of: Callable[[str], list[str]]
    trips: Sequence[Trip]
    hidden: Collection[str]


def of_day(source: Source, today: date) -> list[dict[str, Any]]:
    """Cards for the first page: an earlier trip at this time of year, then collages"""
    cards = []
    if earlier := _earlier_trips(source, today):
        cards.append(_card(source, _pick(earlier, f"{today}"), today))
    kinds: defaultdict[str, list[str]] = defaultdict(list)
    for theme in _themes(source, today):
        kinds[theme.split(":")[0]].append(theme)
    # Different kinds first, so that a day is not only about people.
    while kinds and len(cards) < _COLLAGES + 1:
        for kind in sorted(kinds, key=lambda kind: _chance(today, kind)):
            themes = kinds[kind]
            theme = _pick(themes, f"{today}")
            themes.remove(theme)
            if not themes:
                del kinds[kind]
            if len(cards) < _COLLAGES + 1 and (card := _card(source, theme, today)):
                cards.append(card)
    return [card for card in cards if card]


def collage(source: Source, theme: str, seed: str) -> list[str]:
    """Photos for a theme. Another seed chooses other ones."""
    rows = good(source, theme)
    if len(rows) < _LEAST_PHOTOS:
        return []
    # One photo from each part of the time, so that they do not all show the same moment.
    chosen = []
    for part in range(PHOTOS):
        some = rows[part * len(rows) // PHOTOS : (part + 1) * len(rows) // PHOTOS]
        best = max(
            some,
            key=lambda row: (
                0.5 * row["favorite"]
                + min(row["sharpness"] or 0, 0.3)
                + _chance(seed, theme, row["id"])
            ),
        )
        chosen.append(best["id"])
    return chosen


def hide(log: sqlite3.Connection, *, id: str, user: str, theme: str, value: bool) -> None:
    """Never suggest a theme to somebody again, or do so again"""
    with transaction(log):
        if log.execute("SELECT 1 FROM theme_change WHERE id = ?", (id,)).fetchone():
            return
        now = datetime.now(UTC).isoformat(timespec="seconds")
        log.execute(
            "INSERT INTO theme_change (id, made_at, user, theme, hidden) VALUES (?, ?, ?, ?, ?)",
            (id, now, user, theme, value),
        )
        log.execute("DELETE FROM hidden_theme WHERE user = ? AND theme = ?", (user, theme))
        if value:
            log.execute("INSERT INTO hidden_theme (user, theme) VALUES (?, ?)", (user, theme))


def hidden(snapshot: sqlite3.Connection, user: str) -> list[str]:
    rows = snapshot.execute(
        "SELECT theme FROM log.hidden_theme WHERE user = ? ORDER BY theme", (user,)
    )
    return [row["theme"] for row in rows]


def _card(source: Source, theme: str, today: date) -> dict[str, Any] | None:
    photos = collage(source, theme, today.isoformat())
    return {"theme": theme, "photos": photos, **describe(source, theme)} if photos else None


def describe(source: Source, theme: str) -> dict[str, Any]:
    """Dates and places of a trip, for its name"""
    kind, _, value = theme.partition(":")
    trip = _trip(source, value) if kind == "trip" else None
    return describe_trip(trip) if trip else {}


def describe_trip(trip: Trip) -> dict[str, Any]:
    return {
        "first": trip.first.isoformat(),
        "last": trip.last.isoformat(),
        "kind": trip.kind,
        "stops": [[stop.name, stop.country] for stop in trip.stops],
    }


def _trip(source: Source, number: str) -> Trip | None:
    return next((trip for trip in source.trips if trip.id == number), None)


def _earlier_trips(source: Source, today: date) -> list[str]:
    found = []
    for trip in source.trips:
        if trip.last.year >= today.year or f"trip:{trip.id}" in source.hidden:
            continue
        near = timedelta(days=_NEAR_DAYS)
        # Two years if the trip was at the turn of the year
        days = {_same_day(today, year) for year in (trip.first.year, trip.last.year)}
        if any(trip.first - near <= day <= trip.last + near for day in days):
            found.append(f"trip:{trip.id}")
    return found


def _same_day(today: date, year: int) -> date:
    try:
        return today.replace(year=year)
    except ValueError:  # February 29
        return today.replace(year=year, day=28)


def _themes(source: Source, today: date) -> list[str]:
    """Everything that could be shown today"""
    themes = [f"person:{name}" for name in source.people]
    marks = ", ".join("?" * len(source.areas))
    # Counting days and not only photos leaves out a single birthday with a hundred photos.
    enough = f"HAVING count(*) >= {_LEAST_PHOTOS} AND count(DISTINCT substr(taken_at, 1, 10))"
    words = source.snapshot.execute(
        f"""SELECT word FROM content JOIN visible ON visible.id = content.photo
        WHERE area IN ({marks}) AND word IN ({", ".join("?" * len(WORDS))})
        GROUP BY word {enough} >= {_LEAST_DAYS}""",  # noqa: S608
        (*source.areas, *WORDS),
    )
    themes += [f"word:{row['word']}" for row in words]
    months = source.snapshot.execute(
        f"""SELECT substr(taken_at, 1, 7) AS month FROM visible
        WHERE area IN ({marks}) AND substr(taken_at, 6, 2) = ? AND taken_at < ?
        GROUP BY month {enough} >= {_LEAST_DAYS}""",  # noqa: S608
        (*source.areas, f"{today:%m}", f"{today.year}"),
    )
    themes += [f"month:{row['month']}" for row in months]
    years = source.snapshot.execute(
        f"""SELECT substr(taken_at, 1, 4) AS year FROM visible
        WHERE area IN ({marks}) AND taken_at < ? AND taken_at > '1'
            AND id IN (SELECT photo FROM log.edit WHERE field = 'favorite' AND value = 1)
        GROUP BY year {enough} >= {_LEAST_DAYS}""",  # noqa: S608
        (*source.areas, f"{today.year}"),
    )
    themes += [f"favorites:{row['year']}" for row in years]
    return [theme for theme in themes if theme not in source.hidden]


def good(source: Source, theme: str) -> list[sqlite3.Row]:
    """Photos of a theme that are worth showing, in order of time"""
    kind, _, value = theme.partition(":")
    condition, values = "visible.id IN (SELECT value FROM json_each(?))", [value]
    if kind == "person":
        values = [json.dumps(source.photos_of(value))]
    elif kind == "trip":
        trip = _trip(source, value)
        values = [json.dumps(trip.photos if trip else ())]
    elif kind == "word":
        condition = "visible.id IN (SELECT photo FROM content WHERE word = ?)"
        values = [value]
    elif kind in ("month", "year"):
        # The inner query is only a fast preselection, see timeline.py.
        condition = """visible.taken_at BETWEEN ? AND ? AND visible.id IN
            (SELECT id FROM main.timeline WHERE taken_at BETWEEN ? AND ?
            UNION ALL SELECT photo FROM log.taken WHERE value BETWEEN ? AND ?)"""
        values = [value, f"{value}~"] * 3
    elif kind == "favorites":
        condition, values = "substr(visible.taken_at, 1, 4) = ? AND favorite", [value]
    else:
        return []
    marks = ", ".join("?" * len(source.areas))
    rows = source.snapshot.execute(
        f"""SELECT visible.id, visible.sha256, visible.taken_at, file.sharpness,
            visible.id IN (SELECT photo FROM log.edit WHERE field = 'favorite' AND value = 1)
                AS favorite
        FROM visible JOIN photo ON photo.id = visible.id
        JOIN file ON file.area = photo.area AND file.path = photo.path
        LEFT JOIN version ON version.photo = visible.id
        WHERE visible.area IN ({marks}) AND {condition}
            AND visible.media = 'image' AND visible.color IS NOT NULL
            AND coalesce(file.sharpness, 1) >= 0.1 AND NOT {SCREENSHOTS}
            AND coalesce(version.original, visible.id) = visible.id
            AND visible.id NOT IN (SELECT id FROM meter_photo WHERE value IS NOT NULL)
        ORDER BY visible.taken_at, visible.id""",  # noqa: S608
        (*source.areas, *values),
    ).fetchall()
    seen: set[str] = set()
    found = []
    for row in rows:
        if row["sha256"] not in seen:
            seen.add(row["sha256"])
            found.append(row)
    return found


def _chance(*parts: object) -> float:
    """Between 0 and 1, always the same for the same parts"""
    digest = hashlib.sha256("\0".join(map(str, parts)).encode()).digest()
    return int.from_bytes(digest[:6]) / 2**48


def _pick(themes: Sequence[str], seed: str) -> str:
    return max(themes, key=lambda theme: _chance(seed, theme))
