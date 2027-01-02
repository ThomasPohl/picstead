"""The web service. It never writes to the originals or to the library."""

import csv
import io
import sqlite3
import threading
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from contextlib import asynccontextmanager, closing, contextmanager
from dataclasses import replace
from datetime import date
from functools import partial
from pathlib import Path as FilePath
from typing import Annotated, Any, Literal, Self, TypeVar, cast

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from picstead import metadata, run_status, towns
from picstead.areas import AreaStore
from picstead.config import Config, Notifications, normalize_user
from picstead.library import open_snapshot
from picstead.previews import PreviewStore
from picstead.service import (
    accounts,
    admin,
    ai_access,
    albums,
    answers,
    area_changes,
    captions,
    changes,
    date_rules,
    duplicates,
    face_examples,
    highlights,
    import_requests,
    locations,
    mcp,
    mcp_tools,
    memories,
    meters,
    nearby,
    notifications,
    originals,
    people,
    photographers,
    raw,
    review,
    search,
    sharing,
    sort_requests,
    sorting,
    stacks,
    tags,
    taken,
    timeline,
    trash_requests,
    trips,
    yearbook,
)
from picstead.service.accounts import Session
from picstead.service.admin import clean_name
from picstead.service.backup import BackupWatch
from picstead.service.entries import EntriesExport
from picstead.service.log_copy import LogCopy
from picstead.service.meter_export import MeterExport
from picstead.service.throttle import Throttle

COOKIE = "picstead_session"
# Other websites cannot send this header without permission, which we never give.
GUARD_HEADER = "X-Picstead"

# For addresses whose content never changes. The cookie differs per account, so a shared
# browser never mixes up the caches.
FOREVER = {"Cache-Control": "private, max-age=31536000, immutable", "Vary": "Cookie"}

# In one request that changes many photos
MAX_PHOTOS = 500

# What accounts that only view photos may still change. All other routes are closed, new ones too.
_OWN = {"/api/session", "/api/password", "/api/account", "/api/access", "/api/highlights/hidden"}
_OWN_BELOW = ("/api/notifications", "/api/devices/", "/api/access/", "/api/admin/")

_NUMBER = r"-?\d{1,3}(\.\d{1,6})?"
_BOX = rf"^{_NUMBER}(,{_NUMBER}){{3}}$"

_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
        "media-src 'self'; connect-src 'self'; manifest-src 'self'; "
        "base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


T = TypeVar("T")


class NewShare(BaseModel):
    """A link to an album for guests"""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    album: str = Field(max_length=64)
    days: int = Field(ge=1, le=366)
    password: str | None = Field(
        None, min_length=sharing.MIN_PASSWORD, max_length=accounts.MAX_PASSWORD
    )
    details: bool = False


class Credentials(BaseModel):
    name: str = Field(max_length=100)
    password: str = Field(max_length=accounts.MAX_PASSWORD)


class NewPassword(BaseModel):
    current: str = Field(max_length=accounts.MAX_PASSWORD)
    new: str = Field(max_length=accounts.MAX_PASSWORD)


class Change(BaseModel):
    # Chosen by the app, so that it can safely send a change again after a lost answer.
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photo: str = Field(max_length=64)
    field: changes.Field
    value: int
    # The person knows that no other copy remains visible.
    last_copy: bool = False


class Changes(BaseModel):
    """The same change for many photos."""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photos: list[Annotated[str, Field(max_length=64)]] = Field(min_length=1, max_length=MAX_PHOTOS)
    field: changes.Field
    value: int


class TagChange(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photos: list[Annotated[str, Field(max_length=64)]] = Field(min_length=1, max_length=MAX_PHOTOS)
    tag: str = Field(max_length=tags.MAX_LENGTH)
    present: bool

    @field_validator("tag")
    @classmethod
    def clean(cls, tag: str) -> str:
        if not (text := clean_name(tag)):
            raise ValueError("Empty")
        return text


FaceId = Annotated[str, Field(pattern=r"^[0-9A-Za-z-]{1,64}-\d{1,5}-\d{1,5}$")]
PersonName = Annotated[str, Field(max_length=people.MAX_LENGTH)]


def _full_name(name: str) -> str:
    if not (name := clean_name(name)):
        raise ValueError("Empty")
    return name


PhotographerName = Annotated[
    str, Field(max_length=photographers.MAX_LENGTH), AfterValidator(_full_name)
]


class PeopleChange(BaseModel):
    """Exactly one of: name faces, rename a person, take a person off photos, or undo."""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    faces: list[FaceId] = Field([], max_length=people.MAX_FACES)
    # All similar faces get the name too.
    whole: bool = False
    # None says that this is nobody to remember.
    name: PersonName | None = None
    # The current name of a person
    person: PersonName | None = None
    # These photos do not show the person.
    photos: list[Annotated[str, Field(max_length=64)]] = Field([], max_length=MAX_PHOTOS)
    undo: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")

    @field_validator("name", "person")
    @classmethod
    def clean(cls, name: str | None) -> str | None:
        if name is not None and not (name := clean_name(name)):
            raise ValueError("Empty")
        return name

    @model_validator(mode="after")
    def complete(self) -> Self:
        if sum((bool(self.faces), self.person is not None, self.undo is not None)) != 1:
            raise ValueError("Exactly one way is needed")
        if self.person is not None and bool(self.photos) == bool(self.name):
            raise ValueError("A person needs either a new name or photos")
        if self.photos and self.person is None:
            raise ValueError("Photos need a person")
        return self


class PhotographerChange(BaseModel):
    """Either a name for photos, or None to remove it, or the number of a change to undo"""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photos: list[Annotated[str, Field(max_length=64)]] = Field([], max_length=MAX_PHOTOS)
    name: PhotographerName | None = None
    undo: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def complete(self) -> Self:
        if bool(self.photos) == bool(self.undo) or (self.undo and self.name):
            raise ValueError("Exactly one way is needed")
        return self


class NewPlace(BaseModel):
    """A place that the list of towns does not know, next to a town or at a position"""

    name: str = Field(max_length=100)
    near: int | None = Field(None, ge=1, lt=1 << 40)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    # In meters. Photos taken around it then get this place as well.
    radius: int | None = Field(None, ge=100, le=20_000)

    @field_validator("name")
    @classmethod
    def clean(cls, name: str) -> str:
        if not (name := clean_name(name)):
            raise ValueError("A name is needed")
        return name

    @model_validator(mode="after")
    def complete(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("A position has two parts")
        if (self.near is None) == (self.latitude is None):
            raise ValueError("Exactly one way is needed")
        if self.radius and self.near:
            raise ValueError("The position of the town next to it is not exact enough")
        return self


class OwnPlaceChange(BaseModel):
    """Another name, radius and areas for an own place, or no name to remove it"""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    name: str | None = Field(None, max_length=100)
    radius: int | None = Field(None, ge=100, le=20_000)
    areas: list[Annotated[str, Field(max_length=50)]] = Field([], max_length=100)

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.name is not None:
            self.name = clean_name(self.name)
            if not self.name or not self.areas:
                raise ValueError("A name and an area are needed")
        return self


class PlaceChange(BaseModel):
    """A town or a new place for photos, None to remove it, or the number of a change to undo"""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photos: list[Annotated[str, Field(max_length=64)]] = Field([], max_length=MAX_PHOTOS)
    town: int | None = Field(None, ge=1, lt=1 << 62)
    new: NewPlace | None = None
    undo: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def complete(self) -> Self:
        if bool(self.photos) == bool(self.undo) or (self.undo and self.town):
            raise ValueError("Exactly one way is needed")
        if self.new and (self.undo or self.town):
            raise ValueError("Exactly one way is needed")
        return self


# Numbers of folders from the preview, see sorting.py
ReleasedFolder = Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]
ReleasedFolders = Annotated[list[ReleasedFolder], Query(max_length=1000)]


class SortRequest(BaseModel):
    """Confirms the preview for one area. `digest` shows which one the person has seen."""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    area: str = Field(max_length=50)
    # Another area for photos that belong there by now
    to: str | None = Field(None, max_length=50)
    years: bool = False
    release: list[ReleasedFolder] = Field([], max_length=1000)
    digest: str = Field(max_length=64)
    # Folders of the preview that nobody wants
    skip: list[Annotated[str, Field(max_length=1000)]] = Field([], max_length=10_000)


class SortUndo(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")


class DateRule(BaseModel):
    """In this area, one source of a date counts more than another one."""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    area: str = Field(max_length=50)
    prefer: date_rules.Source
    over: date_rules.Source
    active: bool

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.prefer == self.over:
            raise ValueError("Two different sources are needed")
        return self


class TrashRequest(BaseModel):
    """Confirms to delete what `digest` stands for. Nothing but a backup brings it back."""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    area: str = Field(max_length=50)
    digest: str = Field(max_length=64)


class ImportRequest(TrashRequest):
    """Confirms to copy what `digest` stands for from an export into its area."""

    export: str = Field(max_length=255)


class AreaChange(BaseModel):
    """Either another area for photos or the number of a change to undo"""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photos: list[Annotated[str, Field(max_length=64)]] = Field([], max_length=MAX_PHOTOS)
    area: str | None = Field(None, max_length=50)
    undo: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def complete(self) -> Self:
        if bool(self.photos) == bool(self.undo) or bool(self.area) == bool(self.undo):
            raise ValueError("Exactly one way is needed")
        return self


class NewAccess(BaseModel):
    """Access for an AI program"""

    name: Annotated[str, AfterValidator(clean_name), Field(min_length=1, max_length=100)]
    areas: list[Annotated[str, Field(max_length=50)]] = Field(min_length=1, max_length=100)


class CameraOwner(BaseModel):
    name: PhotographerName
    since: str | None = None
    until: str | None = None

    @model_validator(mode="after")
    def complete(self) -> Self:
        self.owner()
        return self

    def owner(self) -> photographers.Owner:
        return photographers.Owner(self.name, self.since, self.until)


class CameraChange(BaseModel):
    """Either all owners of a camera or the number of a change to undo"""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    camera: str | None = Field(None, max_length=300)
    owners: list[CameraOwner] = Field([], max_length=photographers.MAX_OWNERS)
    undo: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def complete(self) -> Self:
        if bool(self.camera) == bool(self.undo) or (self.undo and self.owners):
            raise ValueError("Exactly one way is needed")
        return self


class TripAnswer(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    # False takes it back.
    refused: bool


class ThemeChange(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    theme: str = Field(min_length=1, max_length=highlights.MAX_THEME)
    hidden: bool


class CaptionChange(BaseModel):
    """Either a caption for a photo, or None to remove it, or the number of a change to undo"""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photo: str | None = Field(None, max_length=64)
    text: str | None = Field(None, max_length=captions.MAX_LENGTH)
    undo: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")

    @field_validator("text")
    @classmethod
    def clean(cls, text: str | None) -> str | None:
        return captions.clean(text or "") or None

    @model_validator(mode="after")
    def complete(self) -> Self:
        if bool(self.photo) == bool(self.undo) or (self.undo and self.text):
            raise ValueError("Exactly one way is needed")
        return self


class PushDevice(BaseModel):
    """What a browser says about itself when somebody allows notifications"""

    address: str = Field(max_length=2000)
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)
    kinds: list[notifications.Kind] = Field(max_length=10)
    language: Literal["en", "de"] = "en"


class OwnAccount(BaseModel):
    """What everybody may change about the own account"""

    meters: bool


class MeterEntry(BaseModel):
    kind: meters.Kind
    value: str = Field(pattern=r"^\d{1,9}(\.\d{1,3})?$")
    register_: str | None = Field(None, alias="register", pattern=r"^[12]\.8\.[012]$")
    meter: str | None = Field(None, pattern=r"^[0-9A-Z]{1,20}$")

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.register_ and self.kind != "power":
            raise ValueError("Only electricity meters have several numbers")
        return self

    def entry(self) -> meters.Entry:
        whole, point, part = self.value.partition(".")
        value = f"{int(whole)}{point}{part}"
        return meters.Entry(self.kind, value, self.register_, self.meter)


class MeterChange(BaseModel):
    """Either what a photo shows, or that it shows no meter, or the number of a change to undo"""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photo: str | None = Field(None, max_length=64)
    entry: MeterEntry | None = None
    undo: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def complete(self) -> Self:
        if bool(self.photo) == bool(self.undo) or (self.undo and self.entry):
            raise ValueError("Exactly one way is needed")
        return self


class DateChange(BaseModel):
    """Exactly one of the five ways to change the date of photos."""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    photos: list[Annotated[str, Field(max_length=64)]] = Field([], max_length=MAX_PHOTOS)
    value: str | None = None
    source: Literal["exif", "video", "filename", "container", "export", "folder", "file"] | None = (
        None
    )
    # Later by this many minutes, or earlier if negative. 150 years are more than enough.
    shift: int | None = Field(None, ge=-80_000_000, le=80_000_000)
    # The file decides again.
    reset: Literal[True] | None = None
    # Number of an earlier change. It names the photos.
    undo: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")

    @field_validator("value")
    @classmethod
    def clean(cls, value: str | None) -> str | None:
        return value and taken.clean(value)

    @model_validator(mode="after")
    def complete(self) -> Self:
        ways = (self.value, self.source, self.shift, self.reset, self.undo)
        if sum(way is not None for way in ways) != 1:
            raise ValueError("Exactly one way is needed")
        if bool(self.photos) == bool(self.undo):
            raise ValueError("Photos do not fit to this change")
        return self


class AlbumChange(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    action: albums.Action
    name: str | None = Field(None, max_length=100)
    photos: list[Annotated[str, Field(max_length=64)]] = Field([], max_length=MAX_PHOTOS)

    @field_validator("name")
    @classmethod
    def clean(cls, name: str | None) -> str | None:
        return clean_name(name or "") or None

    @model_validator(mode="after")
    def complete(self) -> Self:
        if (self.action in ("create", "rename")) != (self.name is not None):
            raise ValueError("Only a new or renamed album needs a name")
        if (self.action in ("create", "add", "remove")) != bool(self.photos):
            raise ValueError("Photos do not fit to this action")
        return self


def _is_own(request: Request) -> bool:
    """Whether a request only changes something for the account itself, or has a right of its own"""
    path = request.url.path
    return path in _OWN or path.startswith(_OWN_BELOW)


def create_app(config: Config) -> FastAPI:
    backup = BackupWatch(config.backup) if config.backup else None
    log_copy = LogCopy(config.service_dir, config.log_copy_dir) if config.log_copy_dir else None

    area_store = AreaStore(config)
    entries = EntriesExport(config, area_store) if config.entries else None

    notifier = (
        notifications.Notifier(config, config.notifications, area_store, backup)
        if config.notifications
        else None
    )
    meter_export = MeterExport(config, config.mqtt) if config.mqtt else None
    sharer = sharing.Sharer(config, config.sharing, area_store) if config.sharing else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        accounts.open_accounts(config.service_dir).close()  # upgrade the schema once
        with closing(changes.open_changes(config.service_dir)) as log:
            # The app may be newer than the names, or the log was restored.
            face_examples.export(log, config.settings_dir)
        if log_copy:
            log_copy.start()
        if entries:
            entries.start()
        if backup:
            backup.start()
        if notifier:
            notifier.start()
        if sharer:
            sharer.start()
        if meter_export:
            meter_export.start()
        yield
        if meter_export:
            meter_export.stop()
        if sharer:
            sharer.stop()
        if notifier:
            notifier.stop()
        if backup:
            backup.stop()
        if entries:
            entries.stop()
        if log_copy:
            log_copy.stop()

    app = FastAPI(title="Picstead", lifespan=lifespan, openapi_url=None)
    throttle = Throttle()
    previews = PreviewStore(config.library_dir)
    reaching = threading.BoundedSemaphore(8)

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response: Response
        changes_something = request.method not in ("GET", "HEAD")
        # Programs at /mcp bring a token that browsers never send on their own.
        if changes_something and request.url.path != "/mcp" and GUARD_HEADER not in request.headers:
            response = JSONResponse({"detail": "Missing header"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers.update(_SECURITY_HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    def connect(name: str) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            config.service_dir / name,
            timeout=10,
            isolation_level=None,
            check_same_thread=False,  # FastAPI may finish a request in another thread
        )
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    def database() -> Iterator[sqlite3.Connection]:
        yield from connect(accounts.DATABASE)

    def change_log() -> Iterator[sqlite3.Connection]:
        yield from connect(changes.DATABASE)

    Database = Annotated[sqlite3.Connection, Depends(database)]

    def session(request: Request, connection: Database) -> Session:
        token = request.cookies.get(COOKIE)
        found = accounts.find_session(connection, token) if token else None
        if found is None:
            raise HTTPException(401, "Not signed in")
        if not found.edits and request.method not in ("GET", "HEAD") and not _is_own(request):
            raise HTTPException(403, "This account may only view photos")
        return found

    SignedIn = Annotated[Session, Depends(session)]

    app.include_router(admin.routes(config, area_store, throttle, session, database))

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/session", status_code=204)
    def sign_in(credentials: Credentials, request: Request, connection: Database) -> Response:
        name = normalize_user(credentials.name)
        if wait := throttle.seconds_left(name):
            raise HTTPException(429, "Too many attempts", {"Retry-After": str(wait)})
        device = request.headers.get("User-Agent", "")[:300]
        token = accounts.sign_in(connection, name, credentials.password, device)
        if token is None:
            throttle.failed(name)
            raise HTTPException(401, "Wrong name or password")
        throttle.succeeded(name)
        response = Response(status_code=204)
        response.set_cookie(
            COOKIE,
            token,
            max_age=accounts.SESSION_DAYS * 86400,
            secure=config.secure_cookies,
            httponly=True,
            samesite="strict",
        )
        return response

    @app.delete("/api/session", status_code=204)
    def sign_out(current: SignedIn, connection: Database) -> Response:
        accounts.end_session(connection, current.user, current.id)
        response = Response(status_code=204, headers={"Clear-Site-Data": '"cache"'})
        response.delete_cookie(
            COOKIE, secure=config.secure_cookies, httponly=True, samesite="strict"
        )
        return response

    @app.get("/api/devices")
    def devices(current: SignedIn, connection: Database) -> list[dict[str, Any]]:
        return [
            {**dict(row), "current": row["id"] == current.id}
            for row in accounts.list_sessions(connection, current.user)
        ]

    @app.delete("/api/devices/{device_id}", status_code=204)
    def revoke_device(device_id: str, current: SignedIn, connection: Database) -> None:
        if not accounts.end_session(connection, current.user, device_id):
            raise HTTPException(404, "Unknown device")

    @app.post("/api/password", status_code=204)
    def change_password(body: NewPassword, current: SignedIn, connection: Database) -> None:
        """Signs out all devices, this one too."""
        admin.confirm(connection, throttle, current.user, body.current)
        with admin.account_errors():
            accounts.set_password(connection, current.user, body.new)

    @app.put("/api/account", status_code=204)
    def change_account(body: OwnAccount, current: SignedIn, connection: Database) -> None:
        accounts.set_meters(connection, current.user, body.meters)

    def push_settings() -> Notifications:
        if config.notifications is None:
            raise HTTPException(404, "Notifications are switched off")
        return config.notifications

    PushSettings = Annotated[Notifications, Depends(push_settings)]

    @app.get("/api/notifications")
    def own_notifications(
        current: SignedIn, connection: Database, _: PushSettings
    ) -> dict[str, Any]:
        """For the device that asks"""
        return {
            "key": notifications.public_key(connection),
            "offered": notifications.kinds(current.admin),
            "kinds": notifications.subscribed(connection, current.id),
        }

    @app.put("/api/notifications", status_code=204)
    def switch_notifications_on(
        body: PushDevice, current: SignedIn, connection: Database, _: PushSettings
    ) -> None:
        try:
            notifications.subscribe(connection, current.id, **body.model_dump())
        except ValueError as error:
            raise HTTPException(422, "Nothing can be sent to this browser") from error

    @app.delete("/api/notifications", status_code=204)
    def switch_notifications_off(current: SignedIn, connection: Database, _: PushSettings) -> None:
        notifications.unsubscribe(connection, current.id)

    @app.post("/api/notifications/test", status_code=204)
    def test_notification(current: SignedIn, connection: Database, settings: PushSettings) -> None:
        if not notifications.test(connection, settings, current.id):
            raise HTTPException(404, "Not registered")

    def with_meters(current: SignedIn) -> Session:
        if not current.meters:
            raise HTTPException(404, "Meters are switched off for this account")
        return current

    WithMeters = Annotated[Session, Depends(with_meters)]

    def check_trashing(current: Session, field: changes.Field, value: int) -> None:
        """Everybody may restore photos, but not everybody may delete them."""
        if field == "trash" and value == 1 and not current.deletes:
            raise HTTPException(403, "This account may not delete photos")

    def library() -> Iterator[sqlite3.Connection | None]:
        with open_snapshot(config.library_dir) as snapshot:
            if snapshot is not None:
                changes.attach(snapshot, config.service_dir)
                nearby.update(snapshot, config.service_dir)
                date_rules.update(snapshot, config.service_dir)
            yield snapshot

    Library = Annotated[sqlite3.Connection | None, Depends(library)]

    def area_ids(current: Session) -> list[str]:
        """The only areas a request may touch. Every query on photos must use this."""
        return [area.id for area in area_store.for_user(current.user)]

    def importable(current: Session) -> list[str]:
        """Areas of this person that the configuration allows imports into"""
        allowed = config.imports.areas if config.imports else ()
        return [area for area in area_ids(current) if area in allowed]

    def current_state(snapshot: sqlite3.Connection) -> str:
        """Changes with everything that adds or hides photos. The app then loads them anew."""
        run = snapshot.execute("SELECT max(id) FROM run").fetchone()[0]
        areas = area_store.version
        return f"{run}-{changes.view_version(snapshot)}" + (f"-{areas}" if areas else "")

    def full_state(snapshot: sqlite3.Connection) -> str:
        """Changes with everything, for example also with a new favorite or name"""
        return f"{current_state(snapshot)}/{changes.entries(snapshot, 'log')}"

    known_answers = answers.Answers()
    faces = people.Cache()
    known_trips = trips.Cache()
    newest_stacks: tuple[str, stacks.Stacks] = ("", stacks.Stacks())

    def current_stacks(snapshot: sqlite3.Connection) -> stacks.Stacks:
        """Loading takes a moment, so they are kept until something changes."""
        nonlocal newest_stacks
        state = current_state(snapshot)
        known, found = newest_stacks
        if known != state:
            found = stacks.load(snapshot)
            newest_stacks = (state, found)
        return found

    def timeline_stacks(snapshot: sqlite3.Connection, current: Session) -> stacks.Stacks:
        """What lies hidden in the timeline of this account, maybe also photos of meters"""
        found = current_stacks(snapshot)
        if not meters.is_hidden(snapshot, current.user):
            return found
        return meters.without(found, meters.photos(snapshot))

    @app.get("/api/overview")
    def overview(current: SignedIn, snapshot: Library) -> dict[str, Any]:
        """Everything needed to lay out the timeline before any photo is known."""
        ids = area_ids(current)
        run: dict[str, Any] | None = None
        months: list[tuple[str, int]] = []
        counts: Counter[tuple[str, str]] = Counter()
        if snapshot is not None:
            run = dict(
                snapshot.execute(
                    "SELECT finished_at, state FROM run ORDER BY id DESC LIMIT 1"
                ).fetchone(),
                id=current_state(snapshot),
            )
            shown = timeline_stacks(snapshot, current)
            hides_meters = meters.is_hidden(snapshot, current.user)
            months, counts = known_answers.get(
                ("months", hides_meters, *ids),
                current_state(snapshot),
                partial(timeline.months, snapshot, shown, ids),
            )
        return {
            "user": current.user,
            "admin": current.admin,
            "areas": [
                {
                    "id": area.id,
                    "name": area.name,
                    "others": sorted(area.members - {current.user}),
                    "images": counts[area.id, "image"],
                    "videos": counts[area.id, "video"],
                }
                for area in area_store.for_user(current.user)
            ],
            "months": months,
            "run": run,
            "faces": config.faces is not None,
            "meters": config.meters is not None and current.meters,
            # Whether the account can switch them on and off
            "metersOffered": config.meters is not None,
            "edits": current.edits,
            "deletes": current.deletes,
            "imports": bool(importable(current)),
            "backup": backup and backup.state(),
            "runLate": run is not None and notifications.is_late(run["finished_at"], config),
            "notifications": config.notifications is not None,
            "sharing": sharer is not None and current.edits,
            "logCopy": log_copy and {"at": log_copy.finished_at, "failed": log_copy.failed},
        }

    @app.get("/api/years/{year}")
    def year(
        year: Annotated[str, Path(pattern=r"^\d{4}$")], current: SignedIn, snapshot: Library
    ) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        found = timeline.year(snapshot, timeline_stacks(snapshot, current), area_ids(current), year)
        return {"run": current_state(snapshot), **found}

    @app.get("/api/packs/{month}/{number}/{version}")
    def pack(
        month: Annotated[str, Path(pattern=r"^\d{4}-\d\d$")],
        number: Annotated[int, Path(ge=0)],
        version: Annotated[str, Path(max_length=64)],
        current: SignedIn,
        snapshot: Library,
    ) -> Response:
        content = snapshot and timeline.pack(
            snapshot,
            previews,
            timeline_stacks(snapshot, current),
            area_ids(current),
            month,
            number,
            version,
        )
        if content is None:
            raise HTTPException(409, "The index has changed")
        return Response(content, media_type="application/octet-stream", headers=FOREVER)

    @app.get("/api/memories")
    def earlier_years(today: date, current: SignedIn, snapshot: Library) -> dict[str, Any]:
        """The app sends the date, because its time zone counts."""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return {
            "run": current_state(snapshot),
            "years": known_answers.get(
                ("memories", today, *area_ids(current)),
                full_state(snapshot),
                lambda: memories.find(snapshot, area_ids(current), today),
            ),
        }

    def own_trips(current: Session, snapshot: sqlite3.Connection) -> list[trips.Trip]:
        return known_trips.get(snapshot, current_state(snapshot), area_ids(current))

    def own_trip(number: str, current: Session, snapshot: sqlite3.Connection | None) -> trips.Trip:
        found = own_trips(current, snapshot) if snapshot else []
        trip = next((trip for trip in found if trip.id == number), None)
        if trip is None:
            raise HTTPException(404, "Unknown trip")
        return trip

    @app.get("/api/trips")
    def suggested_trips(today: date, current: SignedIn, snapshot: Library) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return {
            "run": current_state(snapshot),
            "trips": trips.suggested(snapshot, own_trips(current, snapshot), today),
        }

    @app.get("/api/trips/{number}")
    def trip_photos(number: str, current: SignedIn, snapshot: Library) -> list[str]:
        return list(own_trip(number, current, snapshot).photos)

    @app.post("/api/trips/{number}", status_code=204)
    def answer_trip(
        number: str,
        body: TripAnswer,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        trip = own_trip(number, current, snapshot)
        trips.refuse(log, id=body.id, user=current.user, trip=trip, value=body.refused)

    def themes(current: Session, snapshot: sqlite3.Connection) -> highlights.Source:
        ids, known = area_ids(current), faces.get(snapshot)
        return highlights.Source(
            snapshot,
            ids,
            people.names(snapshot, known, ids),
            lambda name: people.photos_of(known, ids, name),
            # An outing is a day like others, and those have their own memories.
            [trip for trip in own_trips(current, snapshot) if trip.first != trip.last],
            highlights.hidden(snapshot, current.user),
        )

    @app.get("/api/highlights")
    def daily(today: date, current: SignedIn, snapshot: Library) -> dict[str, Any]:
        """What the first page shows besides the same day in earlier years"""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return {
            "run": current_state(snapshot),
            "cards": known_answers.get(
                ("highlights", current.user, today, *area_ids(current)),
                full_state(snapshot),
                lambda: highlights.of_day(themes(current, snapshot), today),
            ),
        }

    @app.get("/api/yearbook/{year}")
    def best_of_year(
        year: Annotated[str, Path(pattern=r"^[12]\d{3}$")],
        photos: Annotated[int, Query(ge=yearbook.FEWEST, le=yearbook.MOST)],
        current: SignedIn,
        snapshot: Library,
        area: Annotated[str, Query(max_length=64)] = "",
    ) -> dict[str, Any]:
        """Without an area, photos from all areas of this account"""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        source = themes(current, snapshot)
        if area:
            areas = [own for own in source.areas if own == area]
            own_ones = [trip for trip in source.trips if trip.area == area]
            source = replace(source, areas=areas, trips=own_ones)
        below = current_stacks(snapshot).hidden
        return {
            "run": current_state(snapshot),
            "chapters": yearbook.suggest(source, year, photos, below),
        }

    @app.get("/api/highlights/hidden")
    def hidden_themes(current: SignedIn, snapshot: Library) -> list[str]:
        found = highlights.hidden(snapshot, current.user) if snapshot else []
        return [theme for theme in found if theme != meters.HIDDEN]

    @app.post("/api/highlights/hidden", status_code=204)
    def hide_theme(
        body: ThemeChange,
        current: SignedIn,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        highlights.hide(log, id=body.id, user=current.user, theme=body.theme, value=body.hidden)

    @app.get("/api/collage")
    def collage(
        theme: Annotated[str, Query(max_length=highlights.MAX_THEME)],
        seed: Annotated[str, Query(max_length=40)],
        current: SignedIn,
        snapshot: Library,
    ) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        source = themes(current, snapshot)
        ids = highlights.collage(source, theme, seed)
        if not ids:
            raise HTTPException(404, "Not enough photos")
        rows = snapshot.execute(
            f"""SELECT visible.*, NULL AS place_name FROM visible
            WHERE id IN ({", ".join("?" * len(ids))}) ORDER BY taken_at, id""",  # noqa: S608
            ids,
        ).fetchall()
        return {
            "theme": theme,
            "photos": timeline.compact(rows),
            **highlights.describe(source, theme),
        }

    @app.post("/api/captions", status_code=204)
    def change_caption(
        body: CaptionChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        ids = area_ids(current)
        if body.undo:
            # A run may have removed some of them meanwhile.
            photos = changes.find_photos(snapshot, ids, captions.changed_by(log, body.undo))
            captions.undo(log, id=body.id, user=current.user, photos=photos, change=body.undo)
            return
        chosen = known_photos(snapshot, current, [body.photo or ""])
        photos = changes.find_photos(snapshot, ids, area_changes.with_copies(snapshot, chosen))
        captions.write(log, id=body.id, user=current.user, photos=photos, text=body.text)

    @app.get("/api/meters")
    def meter_readings(current: WithMeters, snapshot: Library) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return {
            "run": current_state(snapshot),
            "enabled": config.meters is not None,
            # Not in the timeline of this account
            "hidden": meters.is_hidden(snapshot, current.user),
            **meters.find(snapshot, area_ids(current)),
        }

    @app.post("/api/meters", status_code=204)
    def change_reading(
        body: MeterChange,
        current: WithMeters,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        ids = area_ids(current)
        if body.undo:
            # A run may have removed some of them meanwhile.
            photos = changes.find_photos(snapshot, ids, meters.changed_by(log, body.undo))
            meters.undo(log, id=body.id, user=current.user, photos=photos, change=body.undo)
            return
        chosen = known_photos(snapshot, current, [body.photo or ""])
        photos = changes.find_photos(snapshot, ids, area_changes.with_copies(snapshot, chosen))
        entry = body.entry.entry() if body.entry else None
        meters.enter(log, id=body.id, user=current.user, photos=photos, entry=entry)

    @app.get("/api/positions")
    def positions(current: SignedIn, snapshot: Library) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return {
            "run": current_state(snapshot),
            "positions": search.positions(snapshot, area_ids(current)),
        }

    @app.get("/api/access")
    def all_access(current: SignedIn, connection: Database) -> dict[str, Any]:
        return {
            "address": f"{config.mcp.address}/mcp" if config.mcp else None,
            "access": ai_access.of_user(connection, current.user),
            # Shared with others, so these are a reasonable choice. Private ones need a decision.
            "shared": [
                area.id for area in area_store.for_user(current.user) if len(area.members) > 1
            ],
        }

    @app.post("/api/access", status_code=201)
    def add_access(body: NewAccess, current: SignedIn, connection: Database) -> dict[str, str]:
        if config.mcp is None:
            raise HTTPException(404, "Access for programs is switched off")
        if not set(body.areas) <= set(area_ids(current)):
            raise HTTPException(404, "Unknown area")
        if len(ai_access.of_user(connection, current.user)) >= ai_access.MOST:
            raise HTTPException(409, "Too many")
        return {"token": ai_access.create(connection, current.user, body.name, body.areas)}

    @app.delete("/api/access/{access_id}", status_code=204)
    def end_access(access_id: str, current: SignedIn, connection: Database) -> None:
        if not ai_access.end(connection, current.user, access_id):
            raise HTTPException(404, "Unknown access")

    calls = mcp.Limit()

    async def message(request: Request) -> bytes:
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > mcp.MAX_BODY:
                raise HTTPException(413, "Too large")
        return body

    def program(request: Request, connection: Database) -> ai_access.Access:
        """Only from the home network, and only with a valid token"""
        if config.mcp is None:
            raise HTTPException(404, "Not found")
        # Behind the proxy on this device, this is the address that the proxy has seen.
        if request.client is None or not config.mcp.allows(request.client.host):
            raise HTTPException(403, "Only available in the home network")
        origin = request.headers.get("Origin")
        if origin is not None and origin.casefold() != config.mcp.address.casefold():
            raise HTTPException(403, "Unknown origin")
        kind, _, token = request.headers.get("Authorization", "").partition(" ")
        found = ai_access.find(connection, token.strip()) if kind.casefold() == "bearer" else None
        if found is None:
            raise HTTPException(401, "A valid token is needed", {"WWW-Authenticate": "Bearer"})
        return found

    @app.post("/mcp")
    def model_context_protocol(
        request: Request,
        access: Annotated[ai_access.Access, Depends(program)],
        body: Annotated[bytes, Depends(message)],
        connection: Database,
        snapshot: Library,
    ) -> Response:
        def call(tool: str, arguments: Any) -> dict[str, Any]:
            if not calls.allows(access.id):
                raise mcp_tools.ToolError("Too many requests. Wait a minute.")
            if snapshot is None or config.mcp is None:
                raise mcp_tools.ToolError("Nothing is indexed yet.")
            areas = [area for area in area_store.for_user(access.user) if area.id in access.areas]
            context = mcp_tools.Context(snapshot, areas, faces.get(snapshot), config.mcp.address)
            found = mcp_tools.TOOLS[tool].run(context, arguments)
            asked = arguments.model_dump(exclude_defaults=True)
            ai_access.log_use(connection, access, tool, asked, len(found.get("photos", ())))
            return found

        status, content = mcp.answer(body, request.headers, call)
        return Response(status_code=status) if content is None else JSONResponse(content, status)

    @app.api_route("/mcp", methods=["GET", "DELETE"])
    def no_stream() -> Response:
        """Older programs ask for a stream of events first and go on without it."""
        return Response(status_code=405, headers={"Allow": "POST"})

    @app.get("/api/suggestions")
    def suggestions(current: SignedIn, snapshot: Library) -> dict[str, list[str]]:
        kinds = ("places", "cameras", "tags", "contents", "people", "photographers")
        if snapshot is None:
            return {kind: [] for kind in kinds}
        ids = area_ids(current)

        def find() -> dict[str, list[str]]:
            return {
                "places": search.places(snapshot, ids),
                "cameras": search.cameras(snapshot, ids),
                "tags": tags.names(snapshot, ids),
                "contents": search.contents(snapshot, ids),
                "people": people.names(snapshot, faces.get(snapshot), ids),
                "photographers": photographers.names(snapshot, ids),
            }

        return known_answers.get(("suggestions", *ids), full_state(snapshot), find)

    @app.get("/api/search")
    def find(
        current: SignedIn,
        snapshot: Library,
        q: Annotated[str, Query(max_length=search.MAX_LENGTH)] = "",
        area: Annotated[str | None, Query(max_length=50)] = None,
        camera: Annotated[str | None, Query(max_length=300)] = None,
        media: Literal["image", "video"] | None = None,
        unknown: Literal["place", "guess", "date", "conflict"] | None = None,
        box: Annotated[str | None, Query(pattern=_BOX)] = None,
        first: date | None = None,
        last: date | None = None,
        album: Annotated[str | None, Query(max_length=50)] = None,
        tag: Annotated[str | None, Query(max_length=tags.MAX_LENGTH)] = None,
        person: Annotated[str | None, Query(max_length=people.MAX_LENGTH)] = None,
        by: Annotated[str | None, Query(max_length=300)] = None,
    ) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        corners = tuple(float(part) for part in box.split(",")) if box else None
        known, ids = faces.get(snapshot), area_ids(current)
        showing = people.photos_of(known, ids, person) if person else None
        filters = search.Filters(
            area=area,
            camera=camera,
            media=media,
            unknown=unknown,
            box=cast(search.Box | None, corners),
            first=first.isoformat() if first else None,
            last=last.isoformat() if last else None,
            album=album,
            tag=tag,
            photos=showing,
            by=photographers.spellings(snapshot, ids, by) if by else None,
        )
        total, photos = search.find(
            snapshot, ids, q, filters, lambda word: people.photos_like(known, ids, word)
        )
        return {
            "run": current_state(snapshot),
            "total": total,
            "photos": timeline.compact(photos),
            "album": next(iter(albums.find(snapshot, area_ids(current), album)), None)
            if album
            else None,
        }

    @app.get("/api/albums")
    def all_albums(current: SignedIn, snapshot: Library) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return {
            "run": current_state(snapshot),
            "albums": known_answers.get(
                ("albums", *area_ids(current)),
                full_state(snapshot),
                lambda: albums.find(snapshot, area_ids(current)),
            ),
        }

    @app.get("/api/tiles/{run}")
    def tiles(
        run: str,
        ids: Annotated[str, Query(max_length=40 * timeline.PACK_SIZE)],
        current: SignedIn,
        snapshot: Library,
    ) -> Response:
        if snapshot is None or current_state(snapshot) != run:
            raise HTTPException(409, "The index has changed")
        wanted = ids.split(",")[: timeline.PACK_SIZE]
        content = timeline.tiles(snapshot, previews, area_ids(current), wanted)
        return Response(content, media_type="application/octet-stream", headers=FOREVER)

    @app.get("/api/edits")
    def edits(current: SignedIn, snapshot: Library) -> dict[str, dict[str, int]]:
        return changes.edits(snapshot, area_ids(current)) if snapshot else {}

    @app.get("/api/cleanup")
    def cleanup(
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        ids = area_ids(current)

        def find() -> dict[str, Any]:
            return {
                "duplicates": duplicates.find(snapshot, ids),
                "versions": duplicates.versions(snapshot, ids),
                "trash": duplicates.trash(snapshot, ids),
                "review": review.counts(snapshot, ids),
                "dates": date_rules.count(snapshot, ids),
            }

        return {
            "run": current_state(snapshot),
            **known_answers.get(("cleanup", *ids), full_state(snapshot), find),
            "imports": import_requests.count(log, snapshot, importable(current)),
        }

    @app.get("/api/gaps")
    def gaps(current: SignedIn, snapshot: Library) -> list[dict[str, Any]]:
        if snapshot is None:
            return []
        ids = area_ids(current)
        return known_answers.get(
            ("gaps", *ids), full_state(snapshot), lambda: review.gaps(snapshot, ids)
        )

    @app.get("/api/sorting")
    def sorting_preview(
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
        years: bool = False,
        release: ReleasedFolders = [],  # noqa: B006
    ) -> dict[str, Any]:
        """Where photos would go. Nothing is moved."""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        ids = area_ids(current)
        released = frozenset(release)

        def find() -> dict[str, Any]:
            plan = sorting.plan(snapshot, ids, years=years, release=released)
            open_areas = {}
            for area in config.sorting.intersection(ids):
                moves = sort_requests.movable(plan.moves, area)
                open_areas[area] = {
                    "photos": len({move.photo for move in moves}),
                    "digest": sort_requests.digest(moves),
                }
            between = []
            for area, new_area in sorted({(move.area, move.new_area) for move in plan.moves}):
                if area != new_area and {area, new_area} <= config.sorting:
                    moves = sort_requests.movable(plan.moves, area, new_area)
                    between.append(
                        {
                            "area": area,
                            "to": new_area,
                            "photos": len({move.photo for move in moves}),
                            "digest": sort_requests.digest(moves),
                        }
                    )
            return {**sorting.summary(plan), "open": open_areas, "between": between}

        return {
            "run": current_state(snapshot),
            **known_answers.get(("sorting", years, released, *ids), full_state(snapshot), find),
            "requests": sort_requests.latest(log, snapshot, ids),
        }

    asking = threading.Lock()

    def request_folder() -> FilePath:
        """Where the run looks for what people confirmed"""
        if config.settings_dir is None:
            raise HTTPException(403, "The run may not change files")
        return config.settings_dir

    @contextmanager
    def request_errors() -> Iterator[None]:
        # One after the other, because the file for the run has all requests.
        with asking:
            try:
                yield
            except (
                sort_requests.RequestError,
                trash_requests.RequestError,
                import_requests.RequestError,
            ) as error:
                raise HTTPException(409, str(error)) from error

    def sort_areas(current: Session, log: sqlite3.Connection, request: str) -> set[str]:
        areas = sort_requests.areas_of(log, request)
        if areas is None or not {*areas} <= {*area_ids(current)}:
            raise HTTPException(404, "Unknown request")
        return {*areas}

    @app.post("/api/sorting", status_code=204)
    def sort(
        body: SortRequest,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        """Leaves a request for the run. Nothing moves before that."""
        areas = {body.area, body.to or body.area}
        if snapshot is None or not areas <= {*area_ids(current)}:
            raise HTTPException(404, "Unknown area")
        if not areas <= config.sorting:
            raise HTTPException(403, "Sorting is not allowed")
        plan = sorting.plan(
            snapshot, area_ids(current), years=body.years, release=set(body.release)
        )
        moves = sort_requests.movable(plan.moves, body.area, body.to)
        with request_errors():
            if sort_requests.digest(moves) != body.digest:
                raise sort_requests.RequestError("outdated")
            sort_requests.ask(
                log,
                snapshot,
                request_folder(),
                id=body.id,
                user=current.user,
                area=body.area,
                new_area=body.to,
                moves=moves,
                skip=set(body.skip),
            )

    @app.post("/api/sorting/{request}/undo", status_code=204)
    def undo_sorting(
        request: str,
        body: SortUndo,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        areas = sort_areas(current, log, request)
        if snapshot is None or not areas <= config.sorting:
            raise HTTPException(403, "Sorting is not allowed")
        with request_errors():
            sort_requests.undo(
                log,
                snapshot,
                request_folder(),
                id=body.id,
                user=current.user,
                request=request,
            )

    @app.delete("/api/sorting/{request}", status_code=204)
    def withdraw_sorting(
        request: str,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        """Takes back a request that still waits for the run."""
        sort_areas(current, log, request)
        if snapshot is not None:
            with request_errors():
                sort_requests.withdraw(log, snapshot, request_folder(), request)

    @app.get("/api/sorting/table")
    def sorting_table(
        current: SignedIn,
        snapshot: Library,
        years: bool = False,
        release: ReleasedFolders = [],  # noqa: B006
        language: Literal["en", "de"] = "en",
    ) -> Response:
        """The same with every file, for a spreadsheet in the language of the person"""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        names = {area.id: area.name for area in area_store.for_user(current.user)}
        lines = io.StringIO(newline="")
        # German spreadsheet programs expect semicolons.
        table = csv.writer(lines, delimiter=";" if language == "de" else ",")
        table.writerow(
            ("Bereich", "Datei", "Neuer Bereich", "Neuer Ort")
            if language == "de"
            else ("Area", "File", "New area", "New place")
        )
        for area, path, new_area, new_path in sorting.table(
            sorting.plan(snapshot, list(names), years=years, release=set(release))
        ):
            table.writerow((names[area], path, names[new_area], new_path))
        return Response(
            # With the mark, spreadsheet programs recognize the encoding.
            lines.getvalue().encode("utf-8-sig", "replace"),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="sorting.csv"'},
        )

    @app.get("/api/review/{kind}")
    def suggested(kind: review.Kind, current: SignedIn, snapshot: Library) -> dict[str, Any]:
        """Photos that somebody may want to sort out."""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return {"run": current_state(snapshot), **review.find(snapshot, area_ids(current), kind)}

    trashing = threading.Lock()

    @app.get("/api/trash")
    def trash(
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> dict[str, Any]:
        """What may be deleted for good, by area. Areas that the configuration locks are missing."""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        ids = area_ids(current)
        return {
            "days": run_status.TRASH_DAYS,
            "open": {
                area: trash_requests.summary(snapshot, area)
                for area in config.trash.intersection(ids)
            },
            "requests": trash_requests.latest(log, snapshot, ids),
        }

    @app.post("/api/trash", status_code=204)
    def empty_trash(
        body: TrashRequest,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        """Leaves a request for the run. Nothing is deleted before that."""
        if snapshot is None or body.area not in area_ids(current):
            raise HTTPException(404, "Unknown area")
        if body.area not in config.trash or not current.deletes:
            raise HTTPException(403, "Deleting is not allowed")
        with trashing, request_errors():
            trash_requests.ask(
                log,
                snapshot,
                request_folder(),
                id=body.id,
                user=current.user,
                area=body.area,
                seen=body.digest,
            )

    @app.delete("/api/trash/{request}", status_code=204)
    def keep_trash(
        request: str,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        """Takes back a request that still waits for the run."""
        if snapshot is None or trash_requests.area_of(log, request) not in area_ids(current):
            raise HTTPException(404, "Unknown request")
        with request_errors():
            trash_requests.withdraw(log, snapshot, request_folder(), request)

    @app.get("/api/imports")
    def imports(
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> dict[str, Any]:
        """Exports from a cloud. Only for areas where the configuration allows an import."""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        areas = importable(current)
        return {
            "areas": areas,
            "exports": import_requests.exports(snapshot, areas),
            "requests": import_requests.latest(log, snapshot, area_ids(current)),
        }

    @app.post("/api/imports", status_code=204)
    def start_import(
        body: ImportRequest,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        """Leaves a request for the run. Nothing is copied before that."""
        if snapshot is None or body.area not in area_ids(current):
            raise HTTPException(404, "Unknown area")
        if config.imports is None or body.area not in config.imports.areas:
            raise HTTPException(403, "Importing is not allowed")
        with request_errors():
            import_requests.ask(
                log,
                snapshot,
                request_folder(),
                id=body.id,
                user=current.user,
                area=body.area,
                export=body.export,
                seen=body.digest,
            )

    @app.delete("/api/imports/{request}", status_code=204)
    def stop_import(
        request: str,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        """Takes back a request. What the run has copied already stays."""
        if snapshot is None or import_requests.area_of(log, request) not in area_ids(current):
            raise HTTPException(404, "Unknown request")
        with request_errors():
            import_requests.withdraw(log, snapshot, request_folder(), request)

    @contextmanager
    def leaving_trash(
        body: Change | Changes,
        photos: Sequence[sqlite3.Row],
        snapshot: sqlite3.Connection,
        log: sqlite3.Connection,
    ) -> Iterator[None]:
        """A photo that somebody takes out must not be deleted by a request that still waits."""
        if body.field != "trash" or body.value == 1 or config.settings_dir is None:
            yield
            return
        with asking:
            ids = {photo["id"] for photo in photos}
            trash_requests.release(log, snapshot, config.settings_dir, ids)
            yield

    @app.post("/api/changes", status_code=204)
    def change(
        body: Change,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        if body.value not in changes.ALLOWED[body.field]:
            raise HTTPException(422, "Value not allowed")
        check_trashing(current, body.field, body.value)
        photo = snapshot and changes.find_photo(snapshot, area_ids(current), body.photo)
        if not snapshot or not photo:
            raise HTTPException(404, "Unknown photo")
        to_trash = body.field == "trash" and body.value == 1
        # Two people could each choose another copy at the same moment.
        with trashing, leaving_trash(body, [photo], snapshot, log):
            if to_trash and not body.last_copy and not duplicates.has_visible_copy(snapshot, photo):
                raise HTTPException(409, "This is the last copy")
            changes.add(
                log, id=body.id, user=current.user, photo=photo, field=body.field, value=body.value
            )

    @app.post("/api/changes/many", status_code=204)
    def change_many(
        body: Changes,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        """Somebody selected these photos, so even the last copy may go to the trash."""
        if body.value not in changes.ALLOWED[body.field]:
            raise HTTPException(422, "Value not allowed")
        check_trashing(current, body.field, body.value)
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        photos = known_photos(snapshot, current, body.photos)
        with trashing, leaving_trash(body, photos, snapshot, log):
            changes.add_all(
                log,
                id=body.id,
                user=current.user,
                photos=photos,
                field=body.field,
                value=body.value,
            )

    @app.get("/api/people")
    def all_people(current: SignedIn, snapshot: Library) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return {
            "enabled": config.faces is not None,
            **people.overview(snapshot, faces.get(snapshot), area_ids(current)),
        }

    @app.get("/api/people/faces")
    def faces_of_person(name: PersonName, current: SignedIn, snapshot: Library) -> list[str]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        return people.faces_of(snapshot, faces.get(snapshot), area_ids(current), name)

    @app.post("/api/people", status_code=204)
    def change_people(
        body: PeopleChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        ids = area_ids(current)
        if body.undo:
            people.undo(log, ids, id=body.id, user=current.user, change=body.undo)
            face_examples.export(log, config.settings_dir)
            return
        known = faces.get(snapshot)
        if body.person is None:
            wanted = [known.faces.get(face) for face in dict.fromkeys(body.faces)]
            chosen = [face for face in wanted if face and face.area in ids]
            if len(chosen) != len(wanted):
                raise HTTPException(404, "Unknown face")
            entries = people.name_faces(known, chosen, body.name, body.whole)
        elif body.name:
            entries = people.rename(known, ids, body.person, body.name)
        else:
            entries = people.not_this(known, ids, set(body.photos), body.person)
        people.save(log, snapshot, id=body.id, user=current.user, entries=entries)
        face_examples.export(log, config.settings_dir)

    @app.get("/api/faces/{face}")
    def face_tile(face: FaceId, current: SignedIn, snapshot: Library) -> Response:
        found = snapshot and faces.get(snapshot).faces.get(face)
        if not snapshot or not found or found.area not in area_ids(current):
            raise HTTPException(404, "Unknown face")
        sha256 = timeline.content_of(snapshot, [found.area], found.photo)
        content = sha256 and previews.preview(sha256)
        if not content:
            raise HTTPException(404, "No preview")
        # A face keeps its address only as long as it stays at the same place.
        headers = {"Cache-Control": "private, max-age=86400", "Vary": "Cookie"}
        return Response(people.tile(content, found), media_type="image/jpeg", headers=headers)

    @app.post("/api/tags")
    def change_tag(
        body: TagChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> dict[str, list[str]]:
        """Answers with the photos that did not have the tag before, or did have it."""
        photos = known_photos(snapshot, current, body.photos)
        changed = tags.change(
            log, id=body.id, user=current.user, photos=photos, tag=body.tag, present=body.present
        )
        return {"changed": changed}

    @app.post("/api/photographers", status_code=204)
    def change_photographer(
        body: PhotographerChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        if body.undo:
            # A run may have removed some of them meanwhile.
            photos = changes.find_photos(
                snapshot, area_ids(current), photographers.changed_by(log, body.undo)
            )
            photographers.undo_photos(
                log, id=body.id, user=current.user, photos=photos, change=body.undo
            )
            return
        photos = known_photos(snapshot, current, body.photos)
        photographers.set_photos(log, id=body.id, user=current.user, photos=photos, name=body.name)

    @app.get("/api/towns")
    def find_towns(
        current: SignedIn, snapshot: Library, q: Annotated[str, Query(max_length=100)] = ""
    ) -> list[dict[str, Any]]:
        made = locations.find_own(snapshot, area_ids(current), q) if snapshot else []
        return [*made, *towns.find(config.library_dir, q)]

    def new_place(log: sqlite3.Connection, new: NewPlace) -> int:
        if new.latitude is not None and new.longitude is not None:
            spot = new.latitude, new.longitude
            # Far out at sea there is no town, and no country either.
            town = towns.closest(config.library_dir, *spot)
        else:
            town = towns.get(config.library_dir, new.near or 0)
            if town is None:
                raise HTTPException(404, "Unknown town")
            spot = town["latitude"], town["longitude"]
        country = town["country"] if town else ""
        near = town["name"] if town else ""
        return locations.create(log, new.name, country, *spot, radius=new.radius, near=near)

    @app.get("/api/places/own")
    def own_places(current: SignedIn, snapshot: Library) -> list[dict[str, Any]]:
        return locations.overview(snapshot, area_ids(current)) if snapshot else []

    @app.post("/api/places/own/{town}", status_code=204)
    def change_own_place(
        town: int,
        body: OwnPlaceChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        ids = area_ids(current)
        found = locations.own(snapshot, ids) if snapshot else []
        place = next((row for row in found if row["id"] == town), None)
        if snapshot is None or place is None or not set(body.areas) <= set(ids):
            raise HTTPException(404, "Unknown place")
        if body.name is None:
            users = [
                row["photo"]
                for row in snapshot.execute(
                    "SELECT photo FROM log.photo_place WHERE town = ?", (town,)
                )
            ]
            photos = changes.find_photos(snapshot, ids, users)
            locations.remove_own(
                log, id=body.id, user=current.user, town=town, photos=photos, visible=ids
            )
            return
        locations.change_own(
            log,
            id=body.id,
            user=current.user,
            place=place,
            name=body.name,
            radius=body.radius,
            areas=body.areas,
            visible=ids,
        )

    @app.post("/api/places", status_code=204)
    def change_place(
        body: PlaceChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        if body.undo:
            # A run may have removed some of them meanwhile.
            photos = changes.find_photos(
                snapshot, area_ids(current), locations.changed_by(log, body.undo)
            )
            locations.undo(log, id=body.id, user=current.user, photos=photos, change=body.undo)
            return
        photos = known_photos(snapshot, current, body.photos)
        town: sqlite3.Row | int | None = None
        if body.new:
            town = new_place(log, body.new)
        elif body.town in {row["id"] for row in locations.own(snapshot, area_ids(current))}:
            town = body.town
        elif body.town:
            town = towns.get(config.library_dir, body.town)
            if town is None:
                raise HTTPException(404, "Unknown town")
        locations.set_all(log, id=body.id, user=current.user, photos=photos, town=town)

    @app.post("/api/areas")
    def change_area(
        body: AreaChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> dict[str, int]:
        """Answers with the number of photos that changed, copies included."""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        ids = area_ids(current)
        if body.undo:
            # A run may have removed some of them meanwhile.
            photos = changes.find_photos(
                snapshot, ids, area_changes.changed_by(log, body.undo, current.user)
            )
            changed = area_changes.undo(
                log, id=body.id, user=current.user, photos=photos, change=body.undo
            )
            face_examples.export(log, config.settings_dir)
            return {"changed": changed}
        if body.area is None or body.area not in ids:
            raise HTTPException(404, "Unknown area")
        chosen = known_photos(snapshot, current, body.photos)
        photos = changes.find_photos(snapshot, ids, area_changes.with_copies(snapshot, chosen))
        leaving = {photo["id"] for photo in photos if photo["shown_in"] != body.area}
        members = {area.id: area.members for area in area_store.for_user(current.user)}
        if not current.deletes and any(
            not members[photo["shown_in"]] <= members[body.area] for photo in photos
        ):
            # For the others, the photo would be as good as deleted.
            raise HTTPException(403, "This account may not hide photos from others")
        if leaving:
            # Before the move, so that nobody sees a face without its name in between.
            entries = people.before_move(faces.get(snapshot), leaving)
            people.save(log, snapshot, id=body.id, user=current.user, entries=entries)
        changed = area_changes.move(
            log, id=body.id, user=current.user, photos=photos, area=body.area
        )
        face_examples.export(log, config.settings_dir)
        return {"changed": changed}

    @app.get("/api/cameras")
    def cameras(current: SignedIn, snapshot: Library) -> list[dict[str, Any]]:
        return photographers.cameras(snapshot, area_ids(current)) if snapshot else []

    @app.post("/api/cameras", status_code=204)
    def change_camera(
        body: CameraChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        areas = area_ids(current)
        if body.undo:
            photographers.undo_owners(
                log, id=body.id, user=current.user, areas=areas, change=body.undo
            )
        elif body.camera:
            photographers.set_owners(
                log,
                snapshot,
                id=body.id,
                user=current.user,
                areas=areas,
                camera=body.camera,
                owners=[owner.owner() for owner in body.owners],
            )

    @app.post("/api/dates")
    def change_dates(
        body: DateChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> dict[str, int]:
        """Answers with the number of changed photos."""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        if body.undo:
            # A run may have removed some of them meanwhile.
            photos = changes.find_photos(
                snapshot, area_ids(current), taken.changed_by(log, body.undo)
            )
            changed = taken.undo(
                log, id=body.id, user=current.user, photos=photos, change=body.undo
            )
            return {"changed": changed}
        photos = known_photos(snapshot, current, body.photos)
        if body.source:
            changed = taken.use_source(
                log, snapshot, id=body.id, user=current.user, photos=photos, source=body.source
            )
        elif body.shift is not None:
            changed = taken.shift(
                log, snapshot, id=body.id, user=current.user, photos=photos, minutes=body.shift
            )
        else:
            changed = taken.set_all(
                log, id=body.id, user=current.user, photos=photos, value=body.value
            )
        return {"changed": changed}

    @app.get("/api/dates/conflicts")
    def date_conflicts(current: SignedIn, snapshot: Library) -> dict[str, Any]:
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        ids = area_ids(current)
        return {
            "run": current_state(snapshot),
            **known_answers.get(
                ("dates", *ids), full_state(snapshot), lambda: date_rules.find(snapshot, ids)
            ),
        }

    @app.post("/api/dates/rules", status_code=204)
    def change_date_rule(
        body: DateRule,
        current: SignedIn,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        if body.area not in area_ids(current):
            raise HTTPException(404, "Unknown area")
        date_rules.set_rule(log, user=current.user, **body.model_dump())

    @app.post("/api/albums/{album}", status_code=204)
    def change_album(
        album: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
        body: AlbumChange,
        current: SignedIn,
        snapshot: Library,
        log: Annotated[sqlite3.Connection, Depends(change_log)],
    ) -> None:
        photos = known_photos(snapshot, current, body.photos) if body.photos else []
        try:
            albums.change(
                log,
                area_ids(current),
                id=body.id,
                user=current.user,
                album=album,
                action=body.action,
                name=body.name,
                photos=photos,
            )
        except LookupError as error:
            raise HTTPException(404, "Unknown album") from error
        except albums.AlbumError as error:
            raise HTTPException(409, "Photos of another area") from error

    def known_photos(
        snapshot: sqlite3.Connection | None, current: Session, wanted: list[str]
    ) -> list[sqlite3.Row]:
        found = changes.find_photos(snapshot, area_ids(current), wanted) if snapshot else []
        if len(found) != len(set(wanted)):
            raise HTTPException(404, "Unknown photo")
        return found

    def links(
        connection: sqlite3.Connection, snapshot: sqlite3.Connection | None, current: Session
    ) -> list[dict[str, Any]]:
        if snapshot is None or not config.sharing or not current.edits:
            return []
        return sharing.find(connection, snapshot, area_ids(current), config.sharing)

    @app.get("/api/shares")
    def shares(current: SignedIn, snapshot: Library, connection: Database) -> list[dict[str, Any]]:
        """Everybody who may change the album also sees and ends its links."""
        return links(connection, snapshot, current)

    @app.post("/api/shares", status_code=204)
    def add_share(
        body: NewShare, current: SignedIn, snapshot: Library, connection: Database
    ) -> None:
        if sharer is None or snapshot is None:
            raise HTTPException(404, "Sharing is switched off")
        if not albums.find(snapshot, area_ids(current), body.album):
            raise HTTPException(404, "Unknown album")
        try:
            sharer.add(connection, user=current.user, **body.model_dump())
        except sharing.NothingToShare as error:
            raise HTTPException(409, "No photos in this album") from error
        except (sharing.NoSpace, OSError) as error:
            raise HTTPException(507, "Cannot copy the photos") from error

    @app.delete("/api/shares/{share}", status_code=204)
    def end_share(share: str, current: SignedIn, snapshot: Library, connection: Database) -> None:
        known = links(connection, snapshot, current)
        if sharer is None or not any(link["id"] == share for link in known):
            raise HTTPException(404, "Unknown link")
        sharer.end(connection, share)

    @app.get("/api/photos/{photo}/preview")
    def preview(
        photo: Annotated[str, Path(max_length=64)],
        request: Request,
        current: SignedIn,
        snapshot: Library,
    ) -> Response:
        sha256 = snapshot and timeline.content_of(snapshot, area_ids(current), photo)
        if not sha256:
            raise HTTPException(404, "Unknown photo")
        # A number keeps its address when the file is edited, so the browser has to ask again.
        etag = f'"{sha256[:32]}"'
        headers = {"Cache-Control": "private, no-cache", "ETag": etag, "Vary": "Cookie"}
        if request.headers.get("If-None-Match") == etag:
            return Response(status_code=304, headers=headers)
        content = previews.preview(sha256)
        if not content:
            raise HTTPException(404, "No preview")
        return Response(content, media_type="image/jpeg", headers=headers)

    @app.get("/api/photos/{photo}/original")
    def original(
        photo: Annotated[str, Path(max_length=64)], current: SignedIn, snapshot: Library
    ) -> FileResponse:
        """All pixels of a photo, or a video. Supports requests for parts of the file."""
        return original_file(photo, current, snapshot)

    @app.get("/api/photos/{photo}/live")
    def live_video(
        photo: Annotated[str, Path(max_length=64)], current: SignedIn, snapshot: Library
    ) -> FileResponse:
        """The video of a Live Photo."""
        return original_file(photo, current, snapshot, live=True)

    @app.get("/api/photos/{photo}/file")
    def untouched_file(
        photo: Annotated[str, Path(max_length=64)], current: SignedIn, snapshot: Library
    ) -> FileResponse:
        """The file itself with its name and everything it contains, to be saved elsewhere."""
        areas, homes = area_store.for_user(current.user), area_store.load().active
        path = reach(lambda: snapshot and originals.untouched(snapshot, areas, photo, homes))
        if not path:
            raise HTTPException(404, "Unknown photo")
        headers = {"Cache-Control": "private, no-store"}
        return FileResponse(
            path, media_type="application/octet-stream", filename=path.name, headers=headers
        )

    def reach(look: Callable[[], T]) -> T:
        try:
            # A storage that hangs must not occupy all threads, or the whole app would hang.
            if not reaching.acquire(blocking=False):
                raise originals.Unreachable
            try:
                return look()
            finally:
                reaching.release()
        except originals.Unreachable as error:
            raise HTTPException(503, "The original cannot be reached") from error

    def original_file(
        photo: str, current: Session, snapshot: sqlite3.Connection | None, live: bool = False
    ) -> FileResponse:
        areas, homes = area_store.for_user(current.user), area_store.load().active
        source = reach(
            lambda: snapshot and originals.find(snapshot, previews, areas, photo, homes, live=live)
        )
        if not source:
            raise HTTPException(404, "Nothing a browser could show")
        headers = {"Cache-Control": "private, max-age=3600", "Vary": "Cookie"}
        return FileResponse(source.path, media_type=source.type, headers=headers)

    @app.get("/api/photos/{photo}/stack")
    def stack(
        photo: Annotated[str, Path(max_length=64)], current: SignedIn, snapshot: Library
    ) -> dict[str, Any]:
        """All photos of the stack to which a photo belongs."""
        if snapshot is None:
            raise HTTPException(404, "Nothing indexed yet")
        all_stacks = current_stacks(snapshot)
        found = stacks.photos(snapshot, all_stacks, area_ids(current), photo)
        if not found:
            raise HTTPException(404, "Unknown photo")
        return {
            "run": current_state(snapshot),
            "cover": all_stacks.cover_of.get(photo),
            "photos": timeline.compact(found),
        }

    @app.get("/api/photos/{photo}/info")
    def info(
        photo: Annotated[str, Path(max_length=64)], current: SignedIn, snapshot: Library
    ) -> dict[str, Any]:
        found = snapshot and originals.describe(snapshot, area_store.for_user(current.user), photo)
        if not found or snapshot is None:
            raise HTTPException(404, "Unknown photo")
        sha256 = found.pop("sha256")
        return {
            **found,
            "faces": people.in_photo(faces.get(snapshot), photo),
            "reading": meters.of_photo(snapshot, photo) if current.meters else None,
            "meters": config.meters is not None and current.meters,
            "photographer": photographers.of_photo(snapshot, photo),
            "metadata": metadata.find(config.library_dir, sha256),
        }

    @app.get("/api/photos/{photo}/raw")
    def raw_data(
        photo: Annotated[str, Path(max_length=64)], current: SignedIn, snapshot: Library
    ) -> dict[str, Any]:
        """Only for the expert mode"""
        areas = area_store.for_user(current.user)
        if snapshot is None or originals.describe(snapshot, areas, photo) is None:
            raise HTTPException(404, "Unknown photo")
        found = faces.get(snapshot)
        return {"faces": raw.faces(snapshot, found, area_ids(current), photo)}

    if config.web_dir is not None:
        app.mount("/", StaticFiles(directory=config.web_dir, html=True))
    return app
