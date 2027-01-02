"""Passes meter readings on to home automation through MQTT, as `picstead publish`.

The service cannot reach other devices. It leaves the newest readings in a folder, see
service/meter_export.py, and this small program hands them to the broker. It speaks the few
parts of MQTT 3.1.1 that this needs, so no library is necessary.
"""

import json
import logging
import socket
import ssl
import struct
from collections.abc import Mapping
from contextlib import closing, suppress

from picstead.config import Mqtt

log = logging.getLogger(__name__)

# The service changes this file, and systemd starts us then. See deploy/picstead-publish.path.
WAITING = "waiting.json"
# What the broker knows
SENT = "sent.json"
_TIMEOUT = 20  # seconds
_CONNECT, _CONNACK, _PUBLISH, _PUBACK, _DISCONNECT = 0x10, 0x20, 0x30, 0x40, 0xE0
_REFUSED = {4: "wrong user name or password", 5: "not authorized"}


class MqttError(Exception):
    """The broker has refused something, or answered nonsense."""


def publish_all(settings: Mqtt) -> bool:
    """Returns whether the broker knows everything."""
    waiting = settings.folder / WAITING
    try:
        content = waiting.read_bytes()
    except FileNotFoundError:
        return True
    readings: dict[str, str] = json.loads(content)
    sent = settings.folder / SENT
    known: dict[str, str] = json.loads(sent.read_bytes()) if sent.is_file() else {}
    # An empty message removes what the broker has kept, for example for a wrong meter number.
    messages = {**dict.fromkeys(known, ""), **readings}
    try:
        _send(settings, messages)
    except (OSError, MqttError) as error:
        log.warning("Cannot pass on the meter readings now: %s", error)
        return False
    draft = sent.with_suffix(".new")
    draft.write_bytes(content)
    draft.replace(sent)
    # If the service has just written something else, it notices and writes it again.
    if waiting.read_bytes() == content:
        waiting.unlink()
    log.info("Passed on %d values", len(readings))
    return True


def _send(settings: Mqtt, messages: Mapping[str, str]) -> None:
    password = None
    if settings.password_file:
        password = settings.password_file.read_text(encoding="utf-8").strip()
    with closing(_open(settings)) as connection:
        connection.sendall(_hello(settings.user, password))
        answer = _receive(connection, _CONNACK)
        if answer[1]:
            raise MqttError(f"The broker refuses: {_REFUSED.get(answer[1], answer[1])}")
        for number, (topic, value) in enumerate(messages.items(), 1):
            # Kept by the broker (1), and confirmed by it (2)
            body = _text(topic) + struct.pack(">H", number) + value.encode()
            connection.sendall(_packet(_PUBLISH | 1 | 2, body))
            if _receive(connection, _PUBACK) != struct.pack(">H", number):
                raise MqttError("The broker has confirmed something else")
        with suppress(OSError):
            connection.sendall(_packet(_DISCONNECT, b""))


def _open(settings: Mqtt) -> socket.socket:
    plain = socket.create_connection((settings.host, settings.port), timeout=_TIMEOUT)
    if not settings.tls:
        return plain
    try:
        context = ssl.create_default_context()
        return context.wrap_socket(plain, server_hostname=settings.host)
    except BaseException:
        plain.close()
        raise


def _hello(user: str, password: str | None) -> bytes:
    # A new session (2), with name (128) and password (64) if there are any
    flags = 2 | (128 if user else 0) | (64 if user and password is not None else 0)
    body = _text("MQTT") + bytes([4, flags]) + struct.pack(">H", 60) + _text("picstead")
    if user:
        body += _text(user)
        if password is not None:
            body += _text(password)
    return _packet(_CONNECT, body)


def _text(text: str) -> bytes:
    data = text.encode()
    return struct.pack(">H", len(data)) + data


def _packet(kind: int, body: bytes) -> bytes:
    # The length in steps of seven bits. The eighth says that more follow.
    length, rest = bytearray(), len(body)
    while True:
        rest, part = divmod(rest, 128)
        length.append(part | (128 if rest else 0))
        if not rest:
            return bytes([kind]) + bytes(length) + body


def _receive(connection: socket.socket, kind: int) -> bytes:
    """All answers that we expect have two bytes."""
    data = b""
    while len(data) < 4:
        part = connection.recv(4 - len(data))
        if not part:
            raise MqttError("The broker has closed the connection")
        data += part
    if data[0] != kind or data[1] != 2:
        raise MqttError("The broker has sent an unexpected answer")
    return data[2:]
