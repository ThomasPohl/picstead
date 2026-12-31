"""The web service. It never writes to the originals or to the library."""

import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from picstead.config import Config, normalize_user
from picstead.library import open_snapshot
from picstead.service import accounts
from picstead.service.accounts import Session
from picstead.service.throttle import Throttle

COOKIE = "picstead_session"
# Other websites cannot send this header without permission, which we never give.
GUARD_HEADER = "X-Picstead"

_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
        "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class Credentials(BaseModel):
    name: str = Field(max_length=100)
    password: str = Field(max_length=accounts.MAX_PASSWORD)


def create_app(config: Config) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        accounts.open_accounts(config.service_dir).close()  # upgrade the schema once
        yield

    app = FastAPI(title="Picstead", lifespan=lifespan, openapi_url=None)
    throttle = Throttle()

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response: Response
        if request.method not in ("GET", "HEAD") and GUARD_HEADER not in request.headers:
            response = JSONResponse({"detail": "Missing header"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers.update(_SECURITY_HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def database() -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            config.service_dir / accounts.DATABASE,
            timeout=10,
            isolation_level=None,
            check_same_thread=False,  # FastAPI may finish a request in another thread
        )
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    Database = Annotated[sqlite3.Connection, Depends(database)]

    def session(request: Request, connection: Database) -> Session:
        token = request.cookies.get(COOKIE)
        found = accounts.find_session(connection, token) if token else None
        if found is None:
            raise HTTPException(401, "Not signed in")
        return found

    SignedIn = Annotated[Session, Depends(session)]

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
        response = Response(status_code=204)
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

    @app.get("/api/overview")
    def overview(current: SignedIn) -> dict[str, Any]:
        """What the signed-in user may see: areas, photos per year, age of the index."""
        areas: list[dict[str, Any]] = [
            {"id": area.id, "name": area.name, "years": []}
            for area in config.areas_for(current.user)
        ]
        with open_snapshot(config.library_dir) as snapshot:
            if snapshot is None:
                return {"user": current.user, "areas": areas, "run": None}
            for area in areas:
                area["years"] = [
                    dict(row)
                    for row in snapshot.execute(
                        """SELECT substr(taken_at, 1, 4) AS year,
                            sum(media = 'image') AS images,
                            sum(media = 'video') AS videos
                        FROM photo JOIN file USING (area, path)
                        WHERE area = ? AND missing_since IS NULL
                        GROUP BY year ORDER BY year DESC""",
                        (area["id"],),
                    )
                ]
            run = snapshot.execute(
                "SELECT finished_at, state FROM run ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return {"user": current.user, "areas": areas, "run": dict(run)}

    if config.web_dir is not None:
        app.mount("/", StaticFiles(directory=config.web_dir, html=True))
    return app
