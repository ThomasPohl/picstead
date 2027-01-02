"""Sends notifications to the phones, as `picstead send`.

The service has no access to the internet, so that nothing can get out if somebody breaks in.
It encrypts each notification and leaves it in a folder. This small program carries it to the
service of the maker of the browser. It sees neither photos nor accounts, only an address and
an encrypted text.
"""

import base64
import json
import logging
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import suppress
from http.client import HTTPException
from pathlib import Path
from typing import IO, Any
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

WAITING = "waiting"
# Devices that do not want to hear from us any more
GONE = "gone"
# The service changes this file, and systemd starts us then. See deploy/picstead-send.path.
READY = "ready"
# After this time, nobody needs to know any more.
SECONDS = 12 * 3600
# The services of Google, Mozilla, Apple and Microsoft. Otherwise, a user could make this
# program call any address, also in the home network.
_HOSTS = re.compile(
    r"fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|([a-z0-9-]+\.)*push\.apple\.com"
    r"|([a-z0-9-]+\.)+notify\.windows\.com"
)
_ID = re.compile(r"[0-9a-f]{32}")
_HEADERS = {"Authorization", "Content-Encoding", "TTL", "Urgency"}
_MOST_BYTES = 10_000


def is_allowed(address: str) -> bool:
    try:
        parts = urlsplit(address)
        return bool(
            parts.scheme == "https"
            and parts.port in (None, 443)
            and not parts.username
            and _HOSTS.fullmatch(parts.hostname or "")
            and re.fullmatch(r"[\x21-\x7e]{1,2000}", address)
        )
    except ValueError:
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """An answer must not lead to an address that nobody checked."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


def _post(address: str, headers: dict[str, str], body: bytes) -> int:
    request = urllib.request.Request(address, body, headers, method="POST")  # noqa: S310
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=20) as answer:
            return int(answer.status)
    except urllib.error.HTTPError as error:
        error.close()
        return error.code


def send_all(folder: Path, post: Callable[[str, dict[str, str], bytes], int] = _post) -> bool:
    """Returns whether nothing is left that another attempt could send."""
    done = True
    for file in sorted((folder / WAITING).glob("*.json")):
        try:
            if time.time() - file.stat().st_mtime > SECONDS or file.stat().st_size > _MOST_BYTES:
                file.unlink()
                continue
            message = json.loads(file.read_text(encoding="utf-8"))
            device, address = str(message["device"]), str(message["address"])
            headers = {name: str(message["headers"][name]) for name in _HEADERS}
            body = base64.b64decode(message["body"], validate=True)
            if not is_allowed(address) or not _ID.fullmatch(device):
                raise ValueError("Address not allowed")
        except FileNotFoundError:
            continue
        except (ValueError, KeyError, TypeError) as error:
            log.error("A damaged notification was left out: %s", error)
            file.unlink(missing_ok=True)
            continue
        try:
            status = post(address, headers, body)
        except (OSError, HTTPException) as error:
            log.warning("Cannot send a notification now: %s", error)
            done = False
            continue
        if status in (404, 410):
            (folder / GONE / device).touch()
        elif status == 429 or status >= 500:
            log.warning("A notification has to wait, the answer was %s", status)
            done = False
            continue
        elif status >= 300:
            log.error("A notification was refused with %s", status)
        with suppress(FileNotFoundError):
            file.unlink()
    return done
