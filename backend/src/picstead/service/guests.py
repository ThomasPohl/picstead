"""Shows shared albums to people without an account, as `picstead share`.

This is the only part of Picstead that may be reachable from the internet. It runs on its own,
knows no accounts and reads nothing but the folder that sharing.py fills. Everything is below
/s/, so a proxy can let exactly this through.
"""

import hmac
import json
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Request
from fastapi import Path as InPath
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from picstead.config import Sharing
from picstead.service.accounts import MAX_PASSWORD, verify_password
from picstead.service.sharing import key_of
from picstead.service.throttle import Throttle

PAGE = "share.html"
_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "Cross-Origin-Resource-Policy": "same-origin",
    # The address is the key to the album.
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
}
_TOKEN = re.compile(r"[A-Za-z0-9_-]{32}")

Token = Annotated[str, InPath(max_length=64)]


class Password(BaseModel):
    password: str = Field(max_length=MAX_PASSWORD)


def _pass_for(share: dict[str, Any]) -> str:
    """Whoever knows the password gets this for the addresses of the photos."""
    return hmac.new(share["secret"].encode(), b"open", "sha256").hexdigest()


def create_guest_app(settings: Sharing, web_dir: Path | None) -> FastAPI:
    app = FastAPI(title="Picstead for guests", openapi_url=None, redirect_slashes=False)
    throttle = Throttle()
    folder = settings.folder

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.update(_HEADERS)
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    def load(token: str) -> tuple[str, dict[str, Any]]:
        """Unknown, withdrawn and expired look the same."""
        if _TOKEN.fullmatch(token):
            key = key_of(token)
            try:
                share = json.loads((folder / f"{key}.json").read_bytes())
            except FileNotFoundError:
                share = None
            if share and share["until"] > datetime.now(UTC).isoformat(timespec="seconds"):
                return key, share
        raise HTTPException(404, "Unknown link")

    def opened(token: str, key: str) -> tuple[str, dict[str, Any]]:
        name, share = load(token)
        if share["password"] and not hmac.compare_digest(key.encode(), _pass_for(share).encode()):
            raise HTTPException(401, "Password needed")
        return name, share

    @app.get("/s/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if web_dir is not None:
        app.mount("/s/assets", StaticFiles(directory=web_dir / "share" / "assets"))

        @app.get("/s/{token}")
        def page(token: Token) -> FileResponse:
            # The same for each link. The page itself finds out whether it exists.
            return FileResponse(web_dir / "share" / PAGE, headers={"Cache-Control": "no-cache"})

    @app.get("/s/{token}/album")
    def album(token: Token, key: str = "") -> dict[str, Any]:
        _, share = opened(token, key)
        return {name: share[name] for name in ("name", "until", "photos")}

    @app.post("/s/{token}/open")
    def open_with_password(token: Token, body: Password) -> Response:
        name, share = load(token)
        if not share["password"]:
            return JSONResponse({"key": ""})
        if wait := throttle.seconds_left(name):
            raise HTTPException(429, "Too many attempts", {"Retry-After": str(wait)})
        if not verify_password(body.password, share["password"]):
            throttle.failed(name)
            raise HTTPException(401, "Wrong password")
        throttle.succeeded(name)
        return JSONResponse({"key": _pass_for(share)})

    @app.get("/s/{token}/{photo}.jpg")
    def image(
        token: Token,
        photo: Annotated[str, InPath(pattern=r"^[0-9a-f]{32}(-small)?$")],
        key: str = "",
    ) -> FileResponse:
        name, _ = opened(token, key)
        file = folder / f"{name}-{photo}.jpg"
        if not file.is_file():
            raise HTTPException(404, "Unknown photo")
        # Not for long, because a link can be withdrawn.
        headers = {"Cache-Control": "private, max-age=3600"}
        return FileResponse(file, media_type="image/jpeg", headers=headers)

    return app
