"""Accounts and sign-ins, stored in the database of the service."""

import hashlib
import hmac
import secrets
import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from picstead.config import normalize_user
from picstead.database import open_database, transaction

DATABASE = "service.db"
SESSION_DAYS = 90
MIN_PASSWORD = 10
MAX_PASSWORD = 200

# 32 MB and roughly OWASP strength. The lock limits how much memory sign-ins can use at once.
_COST = {"n": 2**15, "r": 8, "p": 3}
_scrypt_lock = threading.Lock()

MIGRATIONS = (
    """
    CREATE TABLE user (
        name TEXT PRIMARY KEY,
        password TEXT NOT NULL,
        created_at TEXT NOT NULL
    ) WITHOUT ROWID;

    CREATE TABLE session (
        id TEXT PRIMARY KEY,
        token_hash BLOB NOT NULL UNIQUE,
        user TEXT NOT NULL REFERENCES user (name) ON DELETE CASCADE,
        device TEXT NOT NULL,
        created_at TEXT NOT NULL,
        last_seen TEXT NOT NULL
    ) WITHOUT ROWID
    """,
    """
    -- Access for AI programs, see ai_access.py.
    CREATE TABLE access (
        id TEXT PRIMARY KEY,
        token_hash BLOB NOT NULL UNIQUE,
        user TEXT NOT NULL REFERENCES user (name) ON DELETE CASCADE,
        name TEXT NOT NULL,
        -- A JSON list of area ids
        areas TEXT NOT NULL,
        created_at TEXT NOT NULL,
        last_used TEXT
    ) WITHOUT ROWID;
    CREATE TABLE access_use (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        access TEXT NOT NULL REFERENCES access (id) ON DELETE CASCADE,
        used_at TEXT NOT NULL,
        tool TEXT NOT NULL,
        arguments TEXT NOT NULL,
        photos INTEGER NOT NULL
    );
    CREATE INDEX access_use_access ON access_use (access, number)
    """,
    """
    -- Who may manage accounts and areas in the app, see admin.py.
    ALTER TABLE user ADD COLUMN admin INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE admin_log (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        at TEXT NOT NULL,
        user TEXT NOT NULL,
        action TEXT NOT NULL,
        detail TEXT NOT NULL
    )
    """,
    """
    -- Whether this account sees meter readings at all
    ALTER TABLE user ADD COLUMN meters INTEGER NOT NULL DEFAULT 1
    """,
    """
    -- Whether this account may put photos into the trash and empty it
    ALTER TABLE user ADD COLUMN deletes INTEGER NOT NULL DEFAULT 1
    """,
    """
    -- Whether this account may change anything about photos. Otherwise, it can only view them.
    ALTER TABLE user ADD COLUMN edits INTEGER NOT NULL DEFAULT 1
    """,
    """
    -- Devices that get notifications, see notifications.py. Signing out ends them.
    CREATE TABLE push_device (
        id TEXT PRIMARY KEY,
        session TEXT NOT NULL UNIQUE REFERENCES session (id) ON DELETE CASCADE,
        address TEXT NOT NULL,
        p256dh TEXT NOT NULL,
        auth TEXT NOT NULL,
        -- A JSON list
        kinds TEXT NOT NULL,
        language TEXT NOT NULL
    ) WITHOUT ROWID;
    -- What each device heard last, so that nobody is told the same again
    CREATE TABLE push_sent (
        device TEXT NOT NULL REFERENCES push_device (id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        what TEXT NOT NULL,
        PRIMARY KEY (device, kind)
    ) WITHOUT ROWID;
    -- Only one, which browsers know this installation by
    CREATE TABLE push_key (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        private TEXT NOT NULL
    )
    """,
    """
    -- Links to albums for people without an account, see sharing.py.
    CREATE TABLE share (
        id TEXT PRIMARY KEY,
        -- Readable, so that the app can show the link again
        token TEXT NOT NULL UNIQUE,
        user TEXT NOT NULL REFERENCES user (name) ON DELETE CASCADE,
        album TEXT NOT NULL,
        created_at TEXT NOT NULL,
        until TEXT NOT NULL,
        -- NULL if everybody with the link may enter
        password TEXT,
        -- Whether guests also see date and description
        details INTEGER NOT NULL,
        secret TEXT NOT NULL
    ) WITHOUT ROWID
    """,
)


class AccountError(Exception):
    """The account change is not possible."""


@dataclass(frozen=True)
class Session:
    id: str
    user: str
    admin: bool = False
    meters: bool = True
    edits: bool = True
    # Never without `edits`
    deletes: bool = True


def open_accounts(folder: Path) -> sqlite3.Connection:
    return open_database(folder / DATABASE, MIGRATIONS)


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _scrypt_lock:
        return hashlib.scrypt(
            password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32
        )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = _scrypt(password, salt, **_COST)
    return f"scrypt${_COST['n']}${_COST['r']}${_COST['p']}${salt.hex()}${key.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, key = stored.split("$")
    actual = _scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, bytes.fromhex(key))


def _check_password(password: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AccountError(
            f"The password must have between {MIN_PASSWORD} and {MAX_PASSWORD} characters"
        )


def add_user(
    connection: sqlite3.Connection, name: str, password: str, *, admin: bool = False
) -> None:
    name = normalize_user(name)
    if not name or not name.isprintable() or len(name) > 50:
        raise AccountError("The user name must have between 1 and 50 visible characters")
    _check_password(password)
    try:
        connection.execute(
            "INSERT INTO user (name, password, created_at, admin) VALUES (?, ?, ?, ?)",
            (name, hash_password(password), _now().isoformat(), admin),
        )
    except sqlite3.IntegrityError as error:
        raise AccountError(f"User {name} already exists") from error


def set_password(connection: sqlite3.Connection, name: str, password: str) -> None:
    """Change the password, sign out all devices of the user and end access for programs."""
    name = normalize_user(name)
    _check_password(password)
    hashed = hash_password(password)
    with transaction(connection):
        changed = connection.execute(
            "UPDATE user SET password = ? WHERE name = ?", (hashed, name)
        ).rowcount
        if not changed:
            raise AccountError(f"User {name} does not exist")
        connection.execute("DELETE FROM session WHERE user = ?", (name,))
        connection.execute("DELETE FROM access WHERE user = ?", (name,))


def set_admin(connection: sqlite3.Connection, name: str, admin: bool) -> None:
    name = normalize_user(name)
    if not connection.execute("UPDATE user SET admin = ? WHERE name = ?", (admin, name)).rowcount:
        raise AccountError(f"User {name} does not exist")


def set_meters(connection: sqlite3.Connection, name: str, shown: bool) -> None:
    name = normalize_user(name)
    if not connection.execute("UPDATE user SET meters = ? WHERE name = ?", (shown, name)).rowcount:
        raise AccountError(f"User {name} does not exist")


def set_deletes(connection: sqlite3.Connection, name: str, allowed: bool) -> None:
    name = normalize_user(name)
    changed = connection.execute("UPDATE user SET deletes = ? WHERE name = ?", (allowed, name))
    if not changed.rowcount:
        raise AccountError(f"User {name} does not exist")


def set_edits(connection: sqlite3.Connection, name: str, allowed: bool) -> None:
    name = normalize_user(name)
    changed = connection.execute("UPDATE user SET edits = ? WHERE name = ?", (allowed, name))
    if not changed.rowcount:
        raise AccountError(f"User {name} does not exist")


def check_password(connection: sqlite3.Connection, name: str, password: str) -> bool:
    row = connection.execute(
        "SELECT password FROM user WHERE name = ?", (normalize_user(name),)
    ).fetchone()
    return row is not None and verify_password(password, row["password"])


def all_accounts(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return connection.execute(
        """SELECT name, admin, meters, edits, deletes, max(last_seen) AS last_seen
        FROM user LEFT JOIN session ON user = name GROUP BY name ORDER BY name"""
    ).fetchall()


def remove_user(connection: sqlite3.Connection, name: str) -> None:
    name = normalize_user(name)
    if not connection.execute("DELETE FROM user WHERE name = ?", (name,)).rowcount:
        raise AccountError(f"User {name} does not exist")


def list_users(connection: sqlite3.Connection) -> list[str]:
    return [row["name"] for row in connection.execute("SELECT name FROM user ORDER BY name")]


_DUMMY = hash_password(secrets.token_hex(16))


def sign_in(connection: sqlite3.Connection, name: str, password: str, device: str) -> str | None:
    """Check the password and return a new session token, or None."""
    name = normalize_user(name)
    row = connection.execute("SELECT password FROM user WHERE name = ?", (name,)).fetchone()
    # Always compute a hash, so the response time does not reveal which names exist.
    valid = verify_password(password, row["password"] if row else _DUMMY)
    if row is None or not valid:
        return None
    token = secrets.token_urlsafe(32)
    now = _now().isoformat()
    with transaction(connection):
        connection.execute("DELETE FROM session WHERE last_seen < ?", (_oldest(),))
        connection.execute(
            """INSERT INTO session (id, token_hash, user, device, created_at, last_seen)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (secrets.token_hex(8), token_hash(token), name, device, now, now),
        )
    return token


def find_session(connection: sqlite3.Connection, token: str) -> Session | None:
    row = connection.execute(
        """SELECT id, user, last_seen, admin, meters, edits, deletes
        FROM session JOIN user ON user.name = session.user
        WHERE token_hash = ? AND last_seen >= ?""",
        (token_hash(token), _oldest()),
    ).fetchone()
    if row is None:
        return None
    # Writing once per hour is precise enough and spares the disk.
    if datetime.fromisoformat(row["last_seen"]) < _now() - timedelta(hours=1):
        connection.execute(
            "UPDATE session SET last_seen = ? WHERE id = ?", (_now().isoformat(), row["id"])
        )
    return Session(
        row["id"],
        row["user"],
        admin=bool(row["admin"]),
        meters=bool(row["meters"]),
        edits=bool(row["edits"]),
        deletes=bool(row["edits"] and row["deletes"]),
    )


def list_sessions(connection: sqlite3.Connection, user: str) -> list[sqlite3.Row]:
    return connection.execute(
        """SELECT id, device, created_at, last_seen FROM session
        WHERE user = ? AND last_seen >= ? ORDER BY last_seen DESC""",
        (user, _oldest()),
    ).fetchall()


def end_session(connection: sqlite3.Connection, user: str, session_id: str) -> bool:
    cursor = connection.execute("DELETE FROM session WHERE id = ? AND user = ?", (session_id, user))
    return cursor.rowcount > 0


def token_hash(token: str) -> bytes:
    # The token is random, so a fast hash is enough to keep stolen databases useless.
    return hashlib.sha256(token.encode()).digest()


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _oldest() -> str:
    return (_now() - timedelta(days=SESSION_DAYS)).isoformat()
