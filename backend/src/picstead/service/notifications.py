"""Decides who hears what on their phone, and leaves it for `picstead send`, see outbox.py.

A notification only says what it is about. The app on the device has the words for it, and
nothing in it tells names, places or photos.
"""

import base64
import json
import logging
import secrets
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from typing import Any, Literal

from picstead import outbox, run_status
from picstead.areas import AreaStore
from picstead.config import Config, ConfigError, Notifications
from picstead.database import transaction
from picstead.library import open_snapshot
from picstead.service import accounts, changes, memories, web_push
from picstead.service.backup import BackupWatch

log = logging.getLogger(__name__)

Kind = Literal["run", "backup", "memories"]
# These are about the whole installation.
_FOR_ADMINS: tuple[Kind, ...] = ("run", "backup")
_INTERVAL = 60  # seconds
# Memories come in the morning, in the time zone of this computer.
_MORNING = 9
# Three missed nights, so that one without electricity is not a reason to worry
RUN_LATE = 2 * 86_400 + 43_200  # seconds


def kinds(admin: bool) -> list[Kind]:
    return [*(_FOR_ADMINS if admin else ()), "memories"]


def is_late(finished_at: str, config: Config) -> bool:
    age = time.time() - datetime.fromisoformat(finished_at).timestamp()
    return age > RUN_LATE and not run_status.is_running(config.library_dir)


def public_key(connection: sqlite3.Connection) -> str:
    return web_push.encode(web_push.public_bytes(_key(connection)))


def _key(connection: sqlite3.Connection) -> Any:
    """Made once. With another one, all devices would have to register again."""
    connection.execute(
        "INSERT OR IGNORE INTO push_key (id, private) VALUES (1, ?)", (web_push.new_key(),)
    )
    row = connection.execute("SELECT private FROM push_key").fetchone()
    return web_push.private_key(row["private"])


def subscribed(connection: sqlite3.Connection, session: str) -> list[Kind] | None:
    """What this device wants to hear. None if it is switched off."""
    row = connection.execute(
        "SELECT kinds FROM push_device WHERE session = ?", (session,)
    ).fetchone()
    return json.loads(row["kinds"]) if row else None


def subscribe(
    connection: sqlite3.Connection,
    session: str,
    *,
    address: str,
    p256dh: str,
    auth: str,
    kinds: list[Kind],
    language: str,
) -> None:
    """Raises ValueError if nothing can be sent there."""
    if not outbox.is_allowed(address):
        raise ValueError("Unknown service")
    web_push.check_device(p256dh, auth)
    values = (address, p256dh, auth, json.dumps(sorted(set(kinds))), language)
    with transaction(connection):
        # The browser may belong to another account by now.
        connection.execute(
            "DELETE FROM push_device WHERE address = ? AND session != ?", (address, session)
        )
        connection.execute(
            """INSERT INTO push_device (id, session, address, p256dh, auth, kinds, language)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (session) DO UPDATE SET address = excluded.address,
                p256dh = excluded.p256dh, auth = excluded.auth, kinds = excluded.kinds,
                language = excluded.language""",
            (secrets.token_hex(16), session, *values),
        )


def unsubscribe(connection: sqlite3.Connection, session: str) -> None:
    connection.execute("DELETE FROM push_device WHERE session = ?", (session,))


def test(connection: sqlite3.Connection, config: Notifications, session: str) -> bool:
    """Returns whether the device is registered."""
    row = connection.execute("SELECT * FROM push_device WHERE session = ?", (session,)).fetchone()
    if row:
        _leave(connection, config, row, "test")
    return row is not None


def _leave(
    connection: sqlite3.Connection, config: Notifications, device: sqlite3.Row, about: str
) -> None:
    text = json.dumps({"about": about, "language": device["language"]}).encode()
    signature = web_push.sign(
        _key(connection), device["address"], config.contact, outbox.SECONDS + 3600
    )
    message = {
        "device": device["id"],
        "address": device["address"],
        "headers": {
            "Authorization": signature,
            "Content-Encoding": "aes128gcm",
            "TTL": str(outbox.SECONDS),
            "Urgency": "normal",
        },
        "body": base64.b64encode(web_push.encrypt(text, device["p256dh"], device["auth"])).decode(),
    }
    folder = config.outbox / outbox.WAITING
    folder.mkdir(parents=True, exist_ok=True)
    (config.outbox / outbox.GONE).mkdir(exist_ok=True)
    draft = folder / f"{secrets.token_hex(16)}.new"
    draft.write_text(json.dumps(message), encoding="utf-8")
    draft.replace(draft.with_suffix(".json"))
    (config.outbox / outbox.READY).write_text(run_status.now(), encoding="utf-8")


class Notifier:
    """Looks regularly whether there is something that somebody wants to hear."""

    def __init__(
        self, config: Config, settings: Notifications, areas: AreaStore, backup: BackupWatch | None
    ) -> None:
        self._config = config
        self._settings = settings
        self._areas = areas
        self._backup = backup
        self._failed = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._work, name="notifications", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _work(self) -> None:
        while not self._stop.wait(_INTERVAL):
            self.update(datetime.now())

    def update(self, now: datetime) -> None:
        try:
            with closing(accounts.open_accounts(self._config.service_dir)) as connection:
                self._forget(connection)
                self._look(connection, now)
            self._failed = False
        except (OSError, ValueError, sqlite3.Error, ConfigError) as error:
            if not self._failed:
                log.warning("Cannot prepare notifications: %s", error)
            self._failed = True

    def _forget(self, connection: sqlite3.Connection) -> None:
        folder = self._settings.outbox / outbox.GONE
        for file in folder.iterdir() if folder.is_dir() else ():
            connection.execute("DELETE FROM push_device WHERE id = ?", (file.name,))
            file.unlink()
        # Signed out, or switched off
        connection.execute("DELETE FROM push_device WHERE session NOT IN (SELECT id FROM session)")
        connection.execute("DELETE FROM push_sent WHERE device NOT IN (SELECT id FROM push_device)")

    def _look(self, connection: sqlite3.Connection, now: datetime) -> None:
        devices = connection.execute(
            """SELECT push_device.*, user.name AS user, admin FROM push_device
            JOIN session ON session.id = session JOIN user ON user.name = session.user"""
        ).fetchall()
        if not devices:
            return
        with open_snapshot(self._config.library_dir) as snapshot:
            if snapshot is not None:
                changes.attach(snapshot, self._config.service_dir)
            general = dict(self._general(snapshot))
            for device in devices:
                wanted = set(json.loads(device["kinds"])) & set(kinds(bool(device["admin"])))
                for kind in sorted(wanted):
                    found = general.get(kind)
                    if kind == "memories":
                        found = self._memories(connection, snapshot, device, now)
                    if found:
                        self._tell(connection, device, kind, *found)
                    elif kind in _FOR_ADMINS:
                        # All is well again, so the next problem is a new one.
                        connection.execute(
                            "DELETE FROM push_sent WHERE device = ? AND kind = ?",
                            (device["id"], kind),
                        )

    def _general(
        self, snapshot: sqlite3.Connection | None
    ) -> Iterator[tuple[Kind, tuple[str, str]]]:
        """What is wrong, each with what it is about and a text that is new for each problem"""
        run = (
            snapshot
            and snapshot.execute(
                "SELECT id, finished_at, state FROM run ORDER BY id DESC LIMIT 1"
            ).fetchone()
        )
        if run and is_late(run["finished_at"], self._config):
            yield "run", ("run-late", "late")
        elif run and run["state"] == "failed":
            yield "run", ("run-failed", "failed")
        backup = self._backup and self._backup.state()
        if backup and backup["late"]:
            yield "backup", ("backup-late", "late")

    def _memories(
        self,
        connection: sqlite3.Connection,
        snapshot: sqlite3.Connection | None,
        device: sqlite3.Row,
        now: datetime,
    ) -> tuple[str, str] | None:
        today = now.date()
        if (
            snapshot is None
            or now.hour < _MORNING
            or _last(connection, device["id"], "memories") == str(today)
        ):
            return None
        areas = [area.id for area in self._areas.for_user(device["user"])]
        return ("memories", str(today)) if memories.find(snapshot, areas, today) else None

    def _tell(
        self, connection: sqlite3.Connection, device: sqlite3.Row, kind: str, about: str, what: str
    ) -> None:
        """Everything only once"""
        if _last(connection, device["id"], kind) == what:
            return
        _leave(connection, self._settings, device, about)
        connection.execute(
            "INSERT OR REPLACE INTO push_sent (device, kind, what) VALUES (?, ?, ?)",
            (device["id"], kind, what),
        )


def _last(connection: sqlite3.Connection, device: str, kind: str) -> str | None:
    row = connection.execute(
        "SELECT what FROM push_sent WHERE device = ? AND kind = ?", (device, kind)
    ).fetchone()
    return row["what"] if row else None
