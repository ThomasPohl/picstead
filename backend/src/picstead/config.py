"""Configuration, read from a TOML file that lives outside the repository."""

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

ENV_VAR = "PICSTEAD_CONFIG"
T = TypeVar("T")
_AREA_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")


class ConfigError(Exception):
    """The configuration is missing or invalid."""


def normalize_user(name: str) -> str:
    """User names are compared without regard to case or surrounding space."""
    return name.strip().casefold()


@dataclass(frozen=True)
class Area:
    """A separate photo folder that only its members may see."""

    id: str
    name: str
    path: Path
    members: frozenset[str]


@dataclass(frozen=True)
class Config:
    library_dir: Path
    service_dir: Path
    areas: tuple[Area, ...]
    host: str = "127.0.0.1"
    port: int = 8420
    secure_cookies: bool = True
    web_dir: Path | None = None
    log_copy_dir: Path | None = None
    settle_seconds: int = 120
    image_timeout_seconds: int = 60

    def areas_for(self, user: str) -> tuple[Area, ...]:
        return tuple(area for area in self.areas if normalize_user(user) in area.members)


def load_config(path: Path | None = None) -> Config:
    if path is None:
        value = os.environ.get(ENV_VAR)
        if not value:
            raise ConfigError(f"No configuration: use --config or set {ENV_VAR}")
        path = Path(value)
    try:
        with path.open("rb") as file:
            raw = tomllib.load(file)
    except OSError as error:
        raise ConfigError(f"Cannot read {path}: {error.strerror}") from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"Invalid TOML in {path}: {error}") from error
    return parse_config(raw, path.resolve().parent)


class _Table:
    """Typed access to one TOML table that also reports unknown keys."""

    def __init__(self, name: str, raw: object) -> None:
        if not isinstance(raw, Mapping):
            raise ConfigError(f"[{name}] must be a table")
        self.name = name
        self.rest: dict[str, Any] = dict(raw)

    def take(self, key: str, kind: type[T], default: T | None = None) -> T:
        value = self.rest.pop(key, default)
        if value is None:
            raise ConfigError(f"{self.name}.{key} is missing")
        # bool is a subclass of int, but `port = true` is still a mistake.
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            raise ConfigError(f"{self.name}.{key} must be of type {kind.__name__}")
        return value

    def done(self) -> None:
        if self.rest:
            raise ConfigError(f"Unknown setting in {self.name}: {', '.join(sorted(self.rest))}")


def parse_config(raw: Mapping[str, Any], base: Path) -> Config:
    root = _Table("config", raw)
    storage = _Table("storage", root.take("storage", dict))
    server = _Table("server", root.take("server", dict, {}))
    run = _Table("run", root.take("run", dict, {}))
    area_tables = root.take("areas", list)
    root.done()

    def path(value: str) -> Path:
        # Not resolve(): links in the configured path must stay visible to the user.
        return Path(os.path.abspath(base / Path(value).expanduser()))  # noqa: PTH100

    web = server.take("web", str, "")
    log_copy = storage.take("log_copy", str, "")
    config = Config(
        library_dir=path(storage.take("library", str)),
        service_dir=path(storage.take("service", str)),
        host=server.take("host", str, "127.0.0.1"),
        port=server.take("port", int, 8420),
        secure_cookies=server.take("secure_cookies", bool, True),
        web_dir=path(web) if web else None,
        log_copy_dir=path(log_copy) if log_copy else None,
        settle_seconds=run.take("settle_seconds", int, 120),
        image_timeout_seconds=run.take("image_timeout_seconds", int, 60),
        areas=tuple(_parse_area(_Table("areas", item), path) for item in area_tables),
    )
    for table in (storage, server, run):
        table.done()
    _check(config)
    return config


def _parse_area(table: _Table, path: Any) -> Area:
    members = table.take("members", list)
    if not all(isinstance(member, str) for member in members):
        raise ConfigError("areas.members must be a list of user names")
    area = Area(
        id=table.take("id", str),
        name=table.take("name", str),
        path=path(table.take("path", str)),
        members=frozenset(normalize_user(member) for member in members),
    )
    table.done()
    if not _AREA_ID.fullmatch(area.id):
        raise ConfigError(f"Area id {area.id!r} may only contain a-z, 0-9 and hyphens")
    return area


def _check(config: Config) -> None:
    if not config.areas:
        raise ConfigError("At least one [[areas]] entry is required")
    if len({area.id for area in config.areas}) != len(config.areas):
        raise ConfigError("Area ids must be unique")
    if config.settle_seconds < 0 or config.image_timeout_seconds < 1:
        raise ConfigError("Times in [run] must be positive")
    # Nested folders would show private photos in a shared area, or index our own files.
    folders = [(f"area {area.id}", area.path.resolve()) for area in config.areas]
    folders.append(("storage.library", config.library_dir.resolve()))
    folders.append(("storage.service", config.service_dir.resolve()))
    if config.log_copy_dir:
        folders.append(("storage.log_copy", config.log_copy_dir.resolve()))
    for index, (name, folder) in enumerate(folders):
        for other_name, other in folders[index + 1 :]:
            if folder.is_relative_to(other) or other.is_relative_to(folder):
                raise ConfigError(f"Folders of {name} and {other_name} must not overlap")
