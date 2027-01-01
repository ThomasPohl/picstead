"""Access for AI programs: one token for each program, which its owner can take back.

The token only reads, and only in the areas that were chosen for it.
"""

import json
import secrets
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from picstead.database import transaction
from picstead.service.accounts import token_hash

MOST = 20  # for each person
_KEPT_USES = 500  # for each access
_SHOWN_USES = 50
_LONGEST = 500


@dataclass(frozen=True)
class Access:
    id: str
    user: str
    areas: frozenset[str]


def create(connection: sqlite3.Connection, user: str, name: str, areas: Sequence[str]) -> str:
    """Returns the token. Only its fingerprint is stored, so nobody can look it up later."""
    token = f"picstead_{secrets.token_urlsafe(32)}"
    connection.execute(
        """INSERT INTO access (id, token_hash, user, name, areas, created_at)
        VALUES (?, ?, ?, ?, ?, ?)""",
        (
            secrets.token_hex(8),
            token_hash(token),
            user,
            name,
            json.dumps(sorted(set(areas))),
            _now(),
        ),
    )
    return token


def find(connection: sqlite3.Connection, token: str) -> Access | None:
    row = connection.execute(
        "SELECT * FROM access WHERE token_hash = ?", (token_hash(token),)
    ).fetchone()
    return Access(row["id"], row["user"], frozenset(json.loads(row["areas"]))) if row else None


def of_user(connection: sqlite3.Connection, user: str) -> list[dict[str, Any]]:
    """With the latest uses of each"""
    found = []
    for row in connection.execute(
        "SELECT * FROM access WHERE user = ? ORDER BY created_at, id", (user,)
    ).fetchall():
        uses = connection.execute(
            """SELECT used_at AS at, tool, arguments, photos FROM access_use
            WHERE access = ? ORDER BY number DESC LIMIT ?""",
            (row["id"], _SHOWN_USES),
        )
        found.append(
            {
                "id": row["id"],
                "name": row["name"],
                "areas": json.loads(row["areas"]),
                "createdAt": row["created_at"],
                "lastUsed": row["last_used"],
                "uses": [dict(use) for use in uses],
            }
        )
    return found


def end(connection: sqlite3.Connection, user: str, id: str) -> bool:
    cursor = connection.execute("DELETE FROM access WHERE id = ? AND user = ?", (id, user))
    return cursor.rowcount > 0


def log_use(
    connection: sqlite3.Connection, access: Access, tool: str, arguments: object, photos: int
) -> None:
    """Who asked what, so that the owner can look it up"""
    text = json.dumps(arguments, ensure_ascii=False)[:_LONGEST]
    with transaction(connection):
        connection.execute("UPDATE access SET last_used = ? WHERE id = ?", (_now(), access.id))
        connection.execute(
            """INSERT INTO access_use (access, used_at, tool, arguments, photos)
            SELECT id, ?, ?, ?, ? FROM access WHERE id = ?""",
            (_now(), tool, text, photos, access.id),
        )
        connection.execute(
            """DELETE FROM access_use WHERE access = ? AND number <= (SELECT number
                FROM access_use WHERE access = ? ORDER BY number DESC LIMIT 1 OFFSET ?)""",
            (access.id, access.id, _KEPT_USES),
        )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
