"""Builds src/picstead/data/names_de.json from Natural Earth (public domain).

    uv run python tools/build_german_names.py populated_places.geojson admin_0_countries.geojson

Both files come from https://github.com/nvkelso/natural-earth-vector (folder geojson,
scale 10m). Only names that differ from those in GeoNames are kept.
"""

import json
import sys
from pathlib import Path
from typing import Any

import geonamescache

TARGET = Path(__file__).parents[1] / "src" / "picstead" / "data" / "names_de.json"


def features(path: str) -> list[dict[str, Any]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [feature["properties"] for feature in data["features"]]


def main(places: str, countries: str) -> None:
    known = geonamescache.GeonamesCache(min_city_population=500).get_cities()
    cities = {}
    for place in features(places):
        number, name = str(int(place["GEONAMESID"] or 0)), place["NAME_DE"]
        # Some names carry an explanation such as "Name (Region)".
        if name and "(" not in name and number in known and known[number]["name"] != name:
            cities[number] = name
    names: dict[str, str] = {}
    # Small territories share the code of their country. The larger population wins.
    for country in sorted(features(countries), key=lambda country: country["POP_EST"] or 0):
        names[country["ISO_A2_EH"]] = country["NAME_DE"]
    names.pop("-99", None)
    names |= {"CN": "China", "CY": "Zypern"}  # The source has the official names.
    content = {"cities": dict(sorted(cities.items())), "countries": dict(sorted(names.items()))}
    TARGET.write_text(
        json.dumps(content, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
