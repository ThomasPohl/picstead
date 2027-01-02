"""Builds web/src/data/english.json, the English names of contents, towns and countries.

    uv run python tools/build_english_names.py

Databases and the service use the German names of words.json, names_de.json and map.json. The
app replaces them while it speaks English. Names that are missing here are the same in both.
"""

import json
from pathlib import Path
from typing import Any

import geonamescache

DATA = Path(__file__).parents[1] / "src" / "picstead" / "data"
TARGET = Path(__file__).parents[2] / "web" / "src" / "data" / "english.json"
# Names that the source has only in the language of the country, and official ones
TOWNS = {
    "Köln": "Cologne",
    "Nürnberg": "Nuremberg",
    "Braunschweig": "Brunswick",
}
COUNTRIES = {"Tschechien": "Czechia", "Türkei": "Turkey"}


def load(name: str) -> Any:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def main() -> None:
    cache = geonamescache.GeonamesCache(min_city_population=500)
    cities, countries = cache.get_cities(), cache.get_countries()
    german = load("names_de.json")
    towns: dict[str, str] = {}
    # If several towns have the same German name, the largest one wins.
    for number, name in sorted(
        german["cities"].items(), key=lambda entry: int(cities[entry[0]]["population"])
    ):
        towns[name] = cities[number]["name"]
    lands = {
        name: countries[code]["name"]
        for code, name in german["countries"].items()
        if code in countries and countries[code]["name"] != name
    }
    content = {
        "contents": {word["name"]: word["english"][0] for word in load("words.json")},
        "towns": dict(sorted((towns | TOWNS).items())),
        "countries": dict(sorted((lands | COUNTRIES).items())),
    }
    TARGET.write_text(
        json.dumps(content, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
