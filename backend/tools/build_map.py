"""Builds web/src/data/map.json from Natural Earth (public domain).

    uv run python tools/build_map.py countries_50m.geojson lakes_50m.geojson places_10m.geojson

The files are ne_50m_admin_0_countries, ne_50m_lakes and ne_10m_populated_places from
https://github.com/nvkelso/natural-earth-vector (folder geojson). Coordinates become
hundredths of a degree. Each ring is a flat list of steps: x, y, dx, dy, dx, dy, …
"""

import json
import sys
from pathlib import Path
from typing import Any

TARGET = Path(__file__).parents[2] / "web" / "src" / "data" / "map.json"
SCALE = 100
# Lakes smaller than this in both directions are left out, in degrees.
SMALLEST_LAKE = 0.3
# The source has the official names.
COMMON_NAMES = {"Volksrepublik China": "China", "Republik Zypern": "Zypern"}


def features(path: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads(Path(path).read_text(encoding="utf-8"))["features"]
    return found


def rings(geometry: dict[str, Any]) -> list[list[int]]:
    polygons = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        polygons = [polygons]
    return [steps for polygon in polygons for ring in polygon if len(steps := encode(ring)) > 6]


def encode(ring: list[list[float]]) -> list[int]:
    steps: list[int] = []
    last = (0, 0)
    for point in ring:
        x, y = round(point[0] * SCALE), round(point[1] * SCALE)
        if steps and (x, y) == last:
            continue
        steps += [x - last[0], y - last[1]]
        last = (x, y)
    return steps


def is_large(geometry: dict[str, Any]) -> bool:
    ring = geometry["coordinates"][0]
    points = ring if geometry["type"] == "Polygon" else ring[0]
    return any(
        max(point[axis] for point in points) - min(point[axis] for point in points) > SMALLEST_LAKE
        for axis in (0, 1)
    )


def main(countries: str, lakes: str, places: str) -> None:
    lands = []
    names = []
    for country in features(countries):
        facts = country["properties"]
        lands.append(rings(country["geometry"]))
        position = [round(facts["LABEL_X"], 1), round(facts["LABEL_Y"], 1)]
        name = COMMON_NAMES.get(facts["NAME_DE"], facts["NAME_DE"])
        names.append([name, *position, facts["MIN_LABEL"]])
    cities = [
        [
            place["properties"]["NAME_DE"] or place["properties"]["NAME"],
            *(round(value, 2) for value in place["geometry"]["coordinates"][:2]),
            place["properties"]["MIN_ZOOM"],
        ]
        for place in features(places)
    ]
    content = {
        "lands": lands,
        "lakes": [
            ring
            for lake in features(lakes)
            if is_large(lake["geometry"])
            for ring in rings(lake["geometry"])
        ],
        # Name, longitude, latitude and the zoom from which on it is shown, the largest first
        "countries": sorted(names, key=lambda name: name[3]),
        "cities": sorted(cities, key=lambda city: city[3]),
    }
    text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    TARGET.write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
