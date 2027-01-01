"""Areas that were set up in the web app.

The service writes them to a file that the nightly run reads. Neither side trusts it blindly:
a folder only counts if the configuration mentions it or the place it is in.
"""

import json
import logging
import re
import threading
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from picstead.config import AREA_ID, Area, Config, ConfigError, normalize_user

FILE = "areas.json"
log = logging.getLogger(__name__)


class AreaError(Exception):
    """The change is not possible. The text is a short code that the app translates."""


@dataclass(frozen=True)
class Areas:
    active: tuple[Area, ...]
    # Kept, so that a folder that comes back finds its photos, and its number is never used again.
    removed: tuple[Area, ...] = ()


class AreaStore:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._file = config.settings_dir / FILE if config.settings_dir else None
        self._known: tuple[tuple[int, int], Areas] | None = None
        self._lock = threading.Lock()

    def load(self) -> Areas:
        """The areas of the configuration count until somebody changes them in the app."""
        if self._file is None:
            return Areas(self._config.areas)
        try:
            status = self._file.stat()
            state = (status.st_mtime_ns, status.st_size)
            known = self._known
            if known is None or known[0] != state:
                known = (state, self._read(self._file))
                self._known = known
            return known[1]
        except FileNotFoundError:
            return Areas(self._config.areas)
        except (OSError, ValueError, KeyError, TypeError) as error:
            # Going back to the configuration could show photos to people who lost access.
            raise ConfigError(f"Cannot read {self._file}: {error}") from error

    def _read(self, file: Path) -> Areas:
        content = json.loads(file.read_text(encoding="utf-8"))
        active: list[Area] = []
        for area in map(_parse, content["areas"]):
            if problem := self._problem(area.path, active):
                log.error("Area %s is left out: %s", area.id, problem)
            else:
                active.append(area)
        return Areas(tuple(active), tuple(map(_parse, content["removed"])))

    def for_user(self, user: str) -> tuple[Area, ...]:
        name = normalize_user(user)
        return tuple(area for area in self.load().active if name in area.members)

    @property
    def version(self) -> int:
        """Changes with the areas. 0 until somebody changes them in the app."""
        self.load()
        return self._known[0][0] // 1_000_000 if self._known else 0

    @property
    def editable(self) -> bool:
        return self._file is not None

    def add(self, user: str, name: str, path: Path, members: Iterable[str]) -> Area:
        with self._lock:
            areas = self.load()
            self._check(user, path, areas, None)
            back = next((area for area in areas.removed if area.path == path), None)
            used = {area.id for area in (*areas.active, *areas.removed)}
            area = Area(back.id if back else _new_id(name, used), name, path, _names(members))
            self._write(
                Areas((*areas.active, area), tuple(old for old in areas.removed if old is not back))
            )
            return area

    def change(
        self, user: str, area_id: str, name: str, path: Path, members: Iterable[str]
    ) -> Area:
        with self._lock:
            areas = self.load()
            old = _own(user, areas, area_id)
            if path != old.path:
                self._check(user, path, areas, old)
            area = replace(old, name=name, path=path, members=_names(members))
            self._write(
                replace(areas, active=tuple(area if one is old else one for one in areas.active))
            )
            return area

    def remove(self, user: str, area_id: str) -> Area:
        """Hides the photos of an area. Nothing is deleted."""
        with self._lock:
            areas = self.load()
            old = _own(user, areas, area_id)
            rest = tuple(area for area in areas.active if area is not old)
            self._write(Areas(rest, (*areas.removed, old)))
            return old

    def forget_user(self, user: str) -> None:
        """Otherwise a new account with the same name would see the photos."""
        name = normalize_user(user)
        with self._lock:
            areas = self.load()
            if self._file is None or not any(
                name in area.members for area in (*areas.active, *areas.removed)
            ):
                return

            def without(found: tuple[Area, ...]) -> tuple[Area, ...]:
                return tuple(replace(area, members=area.members - {name}) for area in found)

            self._write(Areas(without(areas.active), without(areas.removed)))

    def allowed(self, path: Path) -> bool:
        """Whether the configuration permits a folder"""
        if any(path == area.path for area in self._config.areas):
            return True
        real = path.resolve()
        return any(
            path.is_relative_to(root) and real.is_relative_to(root.resolve())
            for root in self._config.photo_roots
        )

    def _problem(self, path: Path, others: Iterable[Area]) -> str | None:
        if not self.allowed(path):
            return "outside"
        if any(_overlap(path, area.path) for area in others):
            return "overlap"
        if any(_overlap(path, folder) for folder in self._config.own_folders()):
            return "own"
        return None

    def _check(self, user: str, path: Path, areas: Areas, old: Area | None) -> None:
        if not self.editable:
            raise AreaError("fixed")
        others = [area for area in areas.active if area is not old]
        if problem := self._problem(path, others):
            raise AreaError(problem)
        # Somebody else's photos must not come back under another name.
        if any(_overlap(path, area.path) and not may_change(user, area) for area in areas.removed):
            raise AreaError("overlap")
        if not path.is_dir():
            raise AreaError("missing")

    def _write(self, areas: Areas) -> None:
        if self._file is None:
            raise AreaError("fixed")
        text = json.dumps(
            {
                "areas": [_plain(area) for area in areas.active],
                "removed": [_plain(area) for area in areas.removed],
            },
            ensure_ascii=False,
            indent=1,
        )
        draft = self._file.with_suffix(".new")
        draft.write_text(text, encoding="utf-8")
        with suppress(OSError):
            draft.chmod(0o640)  # The nightly run belongs to the same group.
        draft.replace(self._file)
        self._known = None


def may_change(user: str, area: Area) -> bool:
    """Who manages Picstead does not get to see the private photos of others that way."""
    return not area.members or normalize_user(user) in area.members


def with_current_areas(config: Config) -> Config:
    return replace(config, areas=AreaStore(config).load().active)


def _own(user: str, areas: Areas, area_id: str) -> Area:
    area = next((area for area in areas.active if area.id == area_id), None)
    if area is None:
        raise AreaError("unknown")
    if not may_change(user, area):
        raise AreaError("foreign")
    return area


def _overlap(first: Path, second: Path) -> bool:
    first, second = first.resolve(), second.resolve()
    return first.is_relative_to(second) or second.is_relative_to(first)


def _names(members: Iterable[str]) -> frozenset[str]:
    return frozenset(normalize_user(name) for name in members)


_LETTERS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _new_id(name: str, used: set[str]) -> str:
    plain = re.sub(r"[^a-z0-9]+", "-", name.lower().translate(_LETTERS)).strip("-")[:30].strip("-")
    plain = plain or "bereich"
    number, found = 2, plain
    while found in used:
        found, number = f"{plain}-{number}", number + 1
    return found


def _plain(area: Area) -> dict[str, Any]:
    return {
        "id": area.id,
        "name": area.name,
        "path": str(area.path),
        "members": sorted(area.members),
    }


def _parse(raw: dict[str, Any]) -> Area:
    area = Area(str(raw["id"]), str(raw["name"]), Path(raw["path"]), _names(raw["members"]))
    if not AREA_ID.fullmatch(area.id) or not area.path.is_absolute():
        raise ValueError(f"Area {area.id!r} is not valid")
    return area
