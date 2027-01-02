"""Managing accounts, areas and runs in the web app.

Only for accounts with the right to do so. Every change also needs the password again, so that
an unlocked phone or a stolen session is not enough.
"""

import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AfterValidator, BaseModel, Field

from picstead import run_status
from picstead.areas import AreaError, AreaStore, may_change
from picstead.config import Config, normalize_user
from picstead.library import open_snapshot
from picstead.service import accounts
from picstead.service.accounts import Session
from picstead.service.throttle import Throttle

REQUEST = "run-request"
_UNLOCKED_SECONDS = 15 * 60
# Later, a requested run will probably not start anymore.
_START_SECONDS = 120
_MESSAGES = 200
_RUNS = 10
_CHANGES = 50
_MAX_FOLDERS = 1000


def clean_name(name: str) -> str:
    return " ".join("".join(char for char in name if char.isprintable()).split())


Password = Annotated[str, Field(max_length=accounts.MAX_PASSWORD)]
Name = Annotated[str, AfterValidator(clean_name), Field(min_length=1, max_length=50)]


class Unlock(BaseModel):
    password: Password


class NewUser(BaseModel):
    name: Name
    password: Password
    admin: bool = False
    edits: bool = True
    deletes: bool = True


class UserChange(BaseModel):
    password: Password | None = None
    admin: bool | None = None
    meters: bool | None = None
    edits: bool | None = None
    deletes: bool | None = None


class AreaChange(BaseModel):
    name: Name
    path: str = Field(min_length=1, max_length=1000)
    members: list[Name] = Field(max_length=100)


class Unlocked:
    """Sessions that confirmed their password a short while ago. A restart locks all of them."""

    def __init__(self) -> None:
        self._until: dict[str, float] = {}
        self._lock = threading.Lock()

    def add(self, session: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._until = {key: until for key, until in self._until.items() if until > now}
            self._until[session] = now + _UNLOCKED_SECONDS

    def seconds(self, session: str) -> int:
        with self._lock:
            return max(0, round(self._until.get(session, 0) - time.monotonic()))


def log_change(connection: sqlite3.Connection, user: str, action: str, detail: str) -> None:
    connection.execute(
        "INSERT INTO admin_log (at, user, action, detail) VALUES (?, ?, ?, ?)",
        (run_status.now(), user, action, detail),
    )


def routes(
    config: Config,
    store: AreaStore,
    throttle: Throttle,
    session: Callable[..., Session],
    database: Callable[[], Iterator[sqlite3.Connection]],
) -> APIRouter:
    router = APIRouter(prefix="/api/admin")
    unlocked = Unlocked()
    Database = Annotated[sqlite3.Connection, Depends(database)]

    def admin(current: Annotated[Session, Depends(session)]) -> Session:
        if not current.admin:
            raise HTTPException(403, "admin")
        return current

    Admin = Annotated[Session, Depends(admin)]

    def confirmed(current: Admin) -> Session:
        if not unlocked.seconds(current.id):
            raise HTTPException(403, "locked")
        return current

    Confirmed = Annotated[Session, Depends(confirmed)]

    @router.get("")
    def state(current: Admin, connection: Database) -> dict[str, Any]:
        areas = store.load().active
        return {
            "users": [
                {
                    "name": row["name"],
                    "admin": bool(row["admin"]),
                    "meters": bool(row["meters"]),
                    "edits": bool(row["edits"]),
                    "deletes": bool(row["deletes"]),
                    "lastSeen": row["last_seen"],
                }
                for row in accounts.all_accounts(connection)
            ],
            "areas": [
                {
                    "id": area.id,
                    "name": area.name,
                    "path": str(area.path),
                    "members": sorted(area.members),
                    "mine": may_change(current.user, area),
                }
                for area in areas
            ],
            "editable": store.editable,
            "meters": config.meters is not None,
            "roots": [str(root) for root in config.photo_roots],
            "canStart": config.run_on_request,
            "unlocked": unlocked.seconds(current.id),
            "restoreTest": restore_test(),
        }

    def restore_test() -> dict[str, Any] | None:
        found = run_status.restore_test(config.library_dir)
        if found:
            names = {area.id: area.name for area in store.load().active}
            found["areas"] = [names[area] for area in found["areas"] if area in names]
        return found

    @router.post("/unlock", status_code=204)
    def unlock(body: Unlock, current: Admin, connection: Database) -> None:
        confirm(connection, throttle, current.user, body.password)
        unlocked.add(current.id)

    @router.post("/users", status_code=204)
    def add_user(body: NewUser, current: Confirmed, connection: Database) -> None:
        name = normalize_user(body.name)
        if name in accounts.list_users(connection):
            raise HTTPException(409, "exists")
        with account_errors():
            accounts.add_user(connection, name, body.password, admin=body.admin)
        log_change(connection, current.user, "user-add", name)
        if not body.edits:
            accounts.set_edits(connection, name, allowed=False)
            log_change(connection, current.user, "edits-off", name)
        if not body.deletes:
            accounts.set_deletes(connection, name, allowed=False)
            log_change(connection, current.user, "deletes-off", name)

    @router.put("/users/{name:path}", status_code=204)
    def change_user(name: str, body: UserChange, current: Confirmed, connection: Database) -> None:
        name = known_user(connection, name)
        if body.admin is not None:
            if name == current.user:
                raise HTTPException(409, "self")  # so at least one always remains
            accounts.set_admin(connection, name, body.admin)
            log_change(connection, current.user, "admin-on" if body.admin else "admin-off", name)
        if body.meters is not None:
            accounts.set_meters(connection, name, body.meters)
            action = "meters-on" if body.meters else "meters-off"
            log_change(connection, current.user, action, name)
        if body.edits is not None:
            accounts.set_edits(connection, name, body.edits)
            action = "edits-on" if body.edits else "edits-off"
            log_change(connection, current.user, action, name)
        if body.deletes is not None:
            accounts.set_deletes(connection, name, body.deletes)
            action = "deletes-on" if body.deletes else "deletes-off"
            log_change(connection, current.user, action, name)
        if body.password is not None:
            with account_errors():
                accounts.set_password(connection, name, body.password)
            log_change(connection, current.user, "password", name)

    @router.delete("/users/{name:path}", status_code=204)
    def remove_user(name: str, current: Confirmed, connection: Database) -> None:
        name = known_user(connection, name)
        if name == current.user:
            raise HTTPException(409, "self")
        store.forget_user(name)
        accounts.remove_user(connection, name)
        log_change(connection, current.user, "user-remove", name)

    def known_user(connection: sqlite3.Connection, name: str) -> str:
        name = normalize_user(name)
        if name not in accounts.list_users(connection):
            raise HTTPException(404, "unknown")
        return name

    @router.get("/folders")
    def folders(
        current: Admin, path: Annotated[str, Query(max_length=1000)] = ""
    ) -> dict[str, Any]:
        """Folders to choose from. Those of areas without the person stay closed."""
        if not path:
            return {"path": "", "folders": [_folder(root, True) for root in config.photo_roots]}
        folder = Path(path)
        areas = store.load()
        foreign = [
            area.path
            for area in (*areas.active, *areas.removed)
            if not may_change(current.user, area)
        ]
        real = folder.resolve()
        if (
            ".." in folder.parts
            or not any(folder.is_relative_to(root) for root in config.photo_roots)
            or not store.allowed(folder)
            or any(real.is_relative_to(other.resolve()) for other in foreign)
        ):
            raise HTTPException(403, "outside")
        try:
            found = sorted(
                (
                    one
                    for one in folder.iterdir()
                    if not one.name.startswith((".", "@", "#")) and one.is_dir()
                ),
                key=lambda one: one.name.casefold(),
            )
        except OSError as error:
            raise HTTPException(503, "missing") from error
        return {
            "path": str(folder),
            "folders": [_folder(one, one not in foreign) for one in found[:_MAX_FOLDERS]],
        }

    def _folder(folder: Path, can_open: bool) -> dict[str, Any]:
        return {"path": str(folder), "name": folder.name or str(folder), "open": can_open}

    @router.post("/areas", status_code=204)
    def add_area(body: AreaChange, current: Confirmed, connection: Database) -> None:
        check_members(connection, body.members, [])
        with _area_errors():
            area = store.add(current.user, body.name, _path(body.path), body.members)
        log_change(connection, current.user, "area-add", area.name)

    @router.put("/areas/{area_id}", status_code=204)
    def change_area(
        area_id: str, body: AreaChange, current: Confirmed, connection: Database
    ) -> None:
        old = next((area for area in store.load().active if area.id == area_id), None)
        check_members(connection, body.members, old.members if old else [])
        with _area_errors():
            area = store.change(current.user, area_id, body.name, _path(body.path), body.members)
        log_change(connection, current.user, "area-change", area.name)

    @router.delete("/areas/{area_id}", status_code=204)
    def remove_area(area_id: str, current: Confirmed, connection: Database) -> None:
        with _area_errors():
            area = store.remove(current.user, area_id)
        log_change(connection, current.user, "area-remove", area.name)

    def check_members(connection: sqlite3.Connection, members: list[str], old: Any) -> None:
        # Names without an account may come from the configuration.
        known = {*accounts.list_users(connection), *old}
        if not {normalize_user(name) for name in members} <= known:
            raise HTTPException(409, "member")

    @router.get("/run")
    def run(current: Admin, connection: Database) -> dict[str, Any]:
        names = {area.id: area.name for area in store.load().active}
        mine = {area.id for area in store.for_user(current.user)}
        running = run_status.current(config.library_dir)
        if running and running.get("area"):
            running["area"] = names.get(running["area"])
        runs: list[dict[str, Any]] = []
        with open_snapshot(config.library_dir) as snapshot:
            if snapshot is not None:
                runs = [
                    dict(row)
                    for row in snapshot.execute(
                        """SELECT started_at, finished_at, state FROM run
                        WHERE state != 'running' ORDER BY id DESC LIMIT ?""",
                        (_RUNS,),
                    )
                ]
        messages = []
        for message in run_status.messages(config.library_dir, _MESSAGES):
            about = set(message["areas"])
            messages.append(
                {
                    "at": message["at"],
                    "level": message["level"],
                    # File names in an area are only for its members.
                    "text": message["text"] if about <= mine else None,
                }
            )
        return {
            "running": running,
            "request": request_state(running is not None),
            "runs": runs,
            "messages": messages,
            "changes": [
                dict(row)
                for row in connection.execute(
                    "SELECT at, user, action, detail FROM admin_log ORDER BY number DESC LIMIT ?",
                    (_CHANGES,),
                )
            ],
        }

    def request_state(running: bool) -> str | None:
        """Whether a requested run is about to start, or did not start for some reason"""
        if running or not config.settings_dir:
            return None
        asked = _changed(config.settings_dir / REQUEST)
        # The run writes its progress first of all.
        if asked <= _changed(config.library_dir / run_status.FILE):
            return None
        return "waiting" if time.time() - asked < _START_SECONDS else "stuck"

    @router.post("/run", status_code=204)
    def start_run(current: Confirmed, connection: Database) -> None:
        """Only leaves a note. The system starts the run, see deploy/picstead-run.path."""
        if not config.run_on_request or not config.settings_dir:
            raise HTTPException(409, "fixed")
        if run_status.is_running(config.library_dir):
            raise HTTPException(409, "running")
        note = config.settings_dir / REQUEST
        note.write_text(run_status.now(), encoding="utf-8")
        log_change(connection, current.user, "run", "")

    return router


def confirm(connection: sqlite3.Connection, throttle: Throttle, user: str, password: str) -> None:
    """Checks the password again. Wrong ones count like those of a sign-in."""
    if wait := throttle.seconds_left(user):
        raise HTTPException(429, "Too many attempts", {"Retry-After": str(wait)})
    if not accounts.check_password(connection, user, password):
        throttle.failed(user)
        raise HTTPException(403, "password")
    throttle.succeeded(user)


def _changed(file: Path) -> float:
    try:
        return file.stat().st_mtime
    except OSError:
        return 0.0


def _path(text: str) -> Path:
    path = Path(text)
    if not path.is_absolute() or ".." in path.parts or "\0" in text:
        raise AreaError("outside")
    return path


@contextmanager
def _area_errors() -> Iterator[None]:
    try:
        yield
    except AreaError as error:
        raise HTTPException(409, str(error)) from error


@contextmanager
def account_errors() -> Iterator[None]:
    try:
        yield
    except accounts.AccountError as error:
        raise HTTPException(409, "account") from error
