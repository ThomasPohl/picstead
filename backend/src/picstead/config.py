"""Configuration, read from a TOML file that lives outside the repository."""

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from pathlib import Path
from typing import Any, TypeVar

ENV_VAR = "PICSTEAD_CONFIG"
T = TypeVar("T")
AREA_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")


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
class Contents:
    """Search for what photos show"""

    minutes: int = 60  # per run


@dataclass(frozen=True)
class Meters:
    """Reads meters in photos. Needs the search for contents, which finds them."""

    minutes: int = 30


@dataclass(frozen=True)
class Mqtt:
    """Passes meter readings on to home automation, see publish.py"""

    host: str
    port: int
    tls: bool
    user: str
    # The configuration itself can be read by everybody on the device.
    password_file: Path | None
    # All topics begin like this.
    topic: str
    # Meters in photos of these areas
    areas: frozenset[str]
    # The service leaves the readings here, and `picstead publish` may reach the broker.
    folder: Path


@dataclass(frozen=True)
class Faces:
    """Search for people. Without a recognizer of its own, the standard model is used."""

    minutes: int = 60  # per run
    recognizer: Path | None = None
    # Least similarity of two faces of the same person, 0 for the default
    same: float = 0.0
    # Pixels go into the own model as (value - mean) / scale.
    mean: float = 0.0
    scale: float = 1.0
    bgr: bool = False


@dataclass(frozen=True)
class Backup:
    """How to find out whether the backup of the photos works, see service/backup.py"""

    # Another program changes it after each successful backup.
    file: Path
    # The app warns if it is older.
    days: int = 8


@dataclass(frozen=True)
class Helper:
    """Another computer does a part of the work, see nightly/handover.py."""

    folder: Path
    # Searching for people and contents and converting videos is left to it alone.
    only: bool = False


@dataclass(frozen=True)
class Notifications:
    """Messages to phones, see service/notifications.py"""

    # Whom the makers of the browsers can ask if something is wrong
    contact: str
    # The service leaves them here, and `picstead send` has access to the internet.
    outbox: Path


@dataclass(frozen=True)
class Sharing:
    """Links to albums for people without an account, see service/sharing.py"""

    # Under which guests reach the program, for the links
    address: str
    # Copies of the shared previews, the only thing that the program for guests can read
    folder: Path
    port: int = 8421


# Home networks. Addresses from the internet are never in them.
_HOME = (
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "::1/128",
    "fc00::/7",
    "fe80::/10",
)
Network = IPv4Network | IPv6Network


@dataclass(frozen=True)
class Mcp:
    """Access for AI programs, see service/mcp.py"""

    # Where the web app is, for links to photos
    address: str
    networks: tuple[Network, ...]

    def allows(self, client: str) -> bool:
        """Whether a device is in one of the networks"""
        try:
            found = ip_address(client)
        except ValueError:
            return False
        if isinstance(found, IPv6Address) and found.ipv4_mapped:
            found = found.ipv4_mapped
        return any(found in network for network in self.networks)


@dataclass(frozen=True)
class Imports:
    """Exports from a cloud that may be copied into areas, see nightly/importing.py"""

    # One folder for each area, named like its id, and one for each export in it
    folder: Path
    areas: frozenset[str]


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
    faces: Faces | None = None
    contents: Contents | None = None
    meters: Meters | None = None
    mcp: Mcp | None = None
    helper: Helper | None = None
    backup: Backup | None = None
    # Where the service keeps the areas that were set up in the web app, see areas.py
    settings_dir: Path | None = None
    # The app may only choose folders in these.
    photo_roots: tuple[Path, ...] = ()
    # The run starts when the service asks for it, see deploy/picstead-run.path.
    run_on_request: bool = False
    # Areas whose files may be moved into other folders, see nightly/moving.py
    sorting: frozenset[str] = frozenset()
    # Areas whose trash may be emptied for good, see nightly/emptying.py
    trash: frozenset[str] = frozenset()
    imports: Imports | None = None
    # Areas where entries by hand are also written next to the photos, see nightly/entries.py
    entries: frozenset[str] = frozenset()
    notifications: Notifications | None = None
    sharing: Sharing | None = None
    mqtt: Mqtt | None = None

    def own_folders(self) -> list[Path]:
        folders = [self.library_dir, self.service_dir, self.log_copy_dir, self.settings_dir]
        if self.helper:
            folders.append(self.helper.folder)
        if self.imports:
            folders.append(self.imports.folder)
        if self.sharing:
            folders.append(self.sharing.folder)
        if self.notifications:
            folders.append(self.notifications.outbox)
        if self.mqtt:
            folders.append(self.mqtt.folder)
        return [folder for folder in folders if folder]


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
    faces = _Table("faces", root.take("faces", dict, {}))
    contents = _Table("contents", root.take("contents", dict, {}))
    meters = _Table("meters", root.take("meters", dict, {}))
    mcp = _Table("mcp", root.take("mcp", dict, {}))
    helper = _Table("helper", root.take("helper", dict, {}))
    backup = _Table("backup", root.take("backup", dict, {}))
    sorting = _Table("sorting", root.take("sorting", dict, {}))
    trash = _Table("trash", root.take("trash", dict, {}))
    imports = _Table("import", root.take("import", dict, {}))
    entries = _Table("entries", root.take("entries", dict, {}))
    notifications = _Table("notifications", root.take("notifications", dict, {}))
    sharing = _Table("sharing", root.take("sharing", dict, {}))
    mqtt = _Table("mqtt", root.take("mqtt", dict, {}))
    area_tables = root.take("areas", list, [])
    root.done()

    def path(value: str) -> Path:
        # Not resolve(): links in the configured path must stay visible to the user.
        return Path(os.path.abspath(base / Path(value).expanduser()))  # noqa: PTH100

    web = server.take("web", str, "")
    log_copy = storage.take("log_copy", str, "")
    settings = storage.take("settings", str, "")
    roots = storage.take("photo_roots", list, [])
    if not all(isinstance(folder, str) and folder for folder in roots):
        raise ConfigError("storage.photo_roots must be a list of folders")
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
        faces=_parse_faces(faces, path),
        contents=_parse_contents(contents),
        meters=_parse_meters(meters),
        mcp=_parse_mcp(mcp),
        helper=_parse_helper(helper, path),
        backup=_parse_backup(backup, path),
        settings_dir=path(settings) if settings else None,
        photo_roots=tuple(path(folder) for folder in roots),
        run_on_request=run.take("on_request", bool, False),
        sorting=_parse_open(sorting),
        trash=_parse_open(trash),
        imports=_parse_imports(imports, path),
        entries=_parse_open(entries),
        notifications=_parse_notifications(notifications, path),
        sharing=_parse_sharing(sharing, path),
        mqtt=_parse_mqtt(mqtt, path),
        areas=tuple(_parse_area(_Table("areas", item), path) for item in area_tables),
    )
    own = (storage, server, run, faces, contents, meters, mcp, helper, backup)
    for table in (*own, sorting, trash, imports, entries, notifications, sharing, mqtt):
        table.done()
    _check(config)
    return config


def _parse_faces(table: _Table, path: Any) -> Faces | None:
    enabled = table.take("enabled", bool, False)
    recognizer = table.take("recognizer", str, "")
    faces = Faces(
        minutes=table.take("minutes", int, 60),
        recognizer=path(recognizer) if recognizer else None,
        same=table.take("same", float, 0.0),
        mean=table.take("mean", float, 0.0),
        scale=table.take("scale", float, 1.0),
        bgr=table.take("bgr", bool, False),
    )
    if faces.minutes < 1 or not 0 <= faces.same < 1 or faces.scale <= 0:
        raise ConfigError("Numbers in [faces] are out of range")
    return faces if enabled else None


def _parse_contents(table: _Table) -> Contents | None:
    enabled = table.take("enabled", bool, False)
    contents = Contents(minutes=table.take("minutes", int, 60))
    if contents.minutes < 1:
        raise ConfigError("contents.minutes must be positive")
    return contents if enabled else None


def _parse_meters(table: _Table) -> Meters | None:
    enabled = table.take("enabled", bool, False)
    meters = Meters(minutes=table.take("minutes", int, 30))
    if meters.minutes < 1:
        raise ConfigError("meters.minutes must be positive")
    return meters if enabled else None


def _parse_mcp(table: _Table) -> Mcp | None:
    enabled = table.take("enabled", bool, False)
    address = table.take("address", str, "").rstrip("/")
    networks = table.take("networks", list, list(_HOME))
    if not enabled:
        return None
    if not re.fullmatch(r"https?://[^/?#\s]+", address):
        raise ConfigError('mcp.address must be the address of the app, like "https://example.org"')
    try:
        return Mcp(address, tuple(ip_network(network) for network in networks))
    except ValueError as error:
        raise ConfigError(f"mcp.networks: {error}") from error


def _parse_helper(table: _Table, path: Any) -> Helper | None:
    folder = table.take("folder", str, "")
    only = table.take("only", bool, False)
    if only and not folder:
        raise ConfigError("helper.only needs helper.folder")
    return Helper(path(folder), only) if folder else None


def _parse_backup(table: _Table, path: Any) -> Backup | None:
    file = table.take("file", str, "")
    days = table.take("days", int, 8)
    if days < 1:
        raise ConfigError("backup.days must be positive")
    return Backup(path(file), days) if file else None


def _parse_open(table: _Table) -> frozenset[str]:
    """Areas in which the run may change files"""
    areas = table.take("areas", list, [])
    if not all(isinstance(area, str) and AREA_ID.fullmatch(area) for area in areas):
        raise ConfigError(f"{table.name}.areas must be a list of area ids")
    return frozenset(areas)


def _parse_imports(table: _Table, path: Any) -> Imports | None:
    folder = table.take("folder", str, "")
    areas = _parse_open(table)
    if areas and not folder:
        raise ConfigError("import.areas needs import.folder")
    return Imports(path(folder), areas) if areas else None


def _parse_notifications(table: _Table, path: Any) -> Notifications | None:
    enabled = table.take("enabled", bool, False)
    contact = table.take("contact", str, "")
    outbox = table.take("outbox", str, "")
    if not enabled:
        return None
    if not re.fullmatch(r"mailto:[^@\s]+@[^@\s]+\.[^@\s]+|https://[^/\s]+\S*", contact):
        raise ConfigError('notifications.contact must be like "mailto:you@example.org"')
    if not outbox:
        raise ConfigError("notifications.outbox is missing")
    return Notifications(contact, path(outbox))


def _parse_sharing(table: _Table, path: Any) -> Sharing | None:
    enabled = table.take("enabled", bool, False)
    address = table.take("address", str, "").rstrip("/")
    folder = table.take("folder", str, "")
    port = table.take("port", int, 8421)
    if not enabled:
        return None
    if not re.fullmatch(r"https?://[^/?#\s]+", address):
        raise ConfigError(
            'sharing.address must be the address for guests, like "https://example.org"'
        )
    if not folder:
        raise ConfigError("sharing.folder is missing")
    return Sharing(address, path(folder), port)


def _parse_mqtt(table: _Table, path: Any) -> Mqtt | None:
    enabled = table.take("enabled", bool, False)
    password_file = table.take("password_file", str, "")
    folder = table.take("folder", str, "")
    areas = table.take("areas", list, [])
    settings = Mqtt(
        host=table.take("host", str, ""),
        port=table.take("port", int, 1883),
        tls=table.take("tls", bool, False),
        user=table.take("user", str, ""),
        password_file=path(password_file) if password_file else None,
        topic=table.take("topic", str, "picstead/meters").strip("/"),
        areas=frozenset(areas),
        folder=path(folder),
    )
    if not enabled:
        return None
    if not settings.host or not folder:
        raise ConfigError("mqtt needs host and folder")
    if not areas or not all(isinstance(area, str) for area in areas):
        raise ConfigError("mqtt.areas must be a list of area ids")
    if not re.fullmatch(r"[^#+\s/]+(/[^#+\s/]+)*", settings.topic):
        raise ConfigError('mqtt.topic must be like "picstead/meters"')
    return settings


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
    if not AREA_ID.fullmatch(area.id):
        raise ConfigError(f"Area id {area.id!r} may only contain a-z, 0-9 and hyphens")
    return area


def _check(config: Config) -> None:
    if not config.areas and not config.settings_dir:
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
    if config.settings_dir:
        folders.append(("storage.settings", config.settings_dir.resolve()))
    if config.helper:
        folders.append(("helper.folder", config.helper.folder.resolve()))
    if config.imports:
        folders.append(("import.folder", config.imports.folder.resolve()))
    if config.sharing:
        folders.append(("sharing.folder", config.sharing.folder.resolve()))
    if config.notifications:
        folders.append(("notifications.outbox", config.notifications.outbox.resolve()))
    if config.mqtt:
        folders.append(("mqtt.folder", config.mqtt.folder.resolve()))
    if config.mqtt and not config.meters:
        raise ConfigError("mqtt.enabled needs meters.enabled")
    if config.meters and not config.contents:
        raise ConfigError("meters.enabled needs contents.enabled")
    if config.sorting and not config.settings_dir:
        raise ConfigError("sorting.areas needs storage.settings")
    if config.trash and not config.settings_dir:
        raise ConfigError("trash.areas needs storage.settings")
    if config.imports and not config.settings_dir:
        raise ConfigError("import.areas needs storage.settings")
    if config.entries and not config.settings_dir:
        raise ConfigError("entries.areas needs storage.settings")
    if config.run_on_request and not config.settings_dir:
        raise ConfigError("run.on_request needs storage.settings")
    for index, (name, folder) in enumerate(folders):
        for other_name, other in folders[index + 1 :]:
            if folder.is_relative_to(other) or other.is_relative_to(folder):
                raise ConfigError(f"Folders of {name} and {other_name} must not overlap")
