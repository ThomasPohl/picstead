"""Makes names comparable: the nightly run prepares them, the service searches them.

Prepared text starts every word with a space. Searching for " kol" therefore
finds "Köln" while it is still being typed, but not "Nikolaus".
"""

import re
import unicodedata
from collections.abc import Iterable
from pathlib import PurePosixPath

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})
_DATE_PREFIX = re.compile(r"\d{8}(?:_|$)")
_ONLY_DATE = re.compile(r"\d{4}(?:-\d\d)?")


def fold(text: str) -> str:
    """Lower case words without accents or punctuation, separated by single spaces."""
    text = unicodedata.normalize("NFKD", text.casefold())
    letters = (char for char in text if not unicodedata.combining(char))
    return " ".join("".join(char if char.isalnum() else " " for char in letters).split())


def spellings(names: Iterable[str]) -> list[str]:
    """All names in every spelling people type: "Köln" as "koln" and as "koeln"."""
    found: dict[str, None] = {}
    for name in names:
        composed = unicodedata.normalize("NFC", name.casefold())
        for spelling in (fold(composed), fold(composed.translate(_UMLAUTS))):
            if spelling:
                found[spelling] = None
    return list(found)


def search_text(names: Iterable[str]) -> str:
    return "".join(f" {spelling}" for spelling in spellings(names))


def folder_text(path: str) -> str:
    """Searchable folder names of a photo, without dates. They often name event and place."""
    folders = PurePosixPath(path).parts[:-1]
    return search_text(
        _DATE_PREFIX.sub("", folder, count=1)
        for folder in folders
        if not _ONLY_DATE.fullmatch(folder)
    )
