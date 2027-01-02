import json
import socket
import struct
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead.config import ConfigError, Meters, Mqtt, parse_config
from picstead.publish import SENT, WAITING, publish_all
from picstead.service.meter_export import MeterExport

from .test_meters import Photos, reading, shown

__all__ = ["shown"]


class Broker:
    """Understands just enough to answer. Keeps what it is told to keep."""

    def __init__(self) -> None:
        self.kept: dict[str, str] = {}
        self.hello = b""
        self.answer = 0
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self) -> None:
        while True:
            try:
                connection, _ = self._server.accept()
            except OSError:
                return
            with connection, connection.makefile("rb") as stream:
                while start := stream.read(1):
                    length = shift = 0
                    while True:
                        [part] = stream.read(1)
                        length |= (part & 127) << shift
                        shift += 7
                        if not part & 128:
                            break
                    body = stream.read(length)
                    if start[0] == 0x10:
                        self.hello = body
                        connection.sendall(bytes([0x20, 2, 0, self.answer]))
                    elif start[0] == 0x33:
                        size = struct.unpack(">H", body[:2])[0]
                        topic, rest = body[2 : 2 + size].decode(), body[2 + size :]
                        self.kept[topic] = rest[2:].decode()
                        if not self.kept[topic]:
                            del self.kept[topic]
                        connection.sendall(b"\x40\x02" + rest[:2])

    def close(self) -> None:
        self._server.close()


@pytest.fixture
def broker() -> Iterator[Broker]:
    found = Broker()
    yield found
    found.close()


def settings(folder: Path, port: int, **how: Any) -> Mqtt:
    password = folder / "password"
    password.write_text("secret\n")
    values = {
        "host": "127.0.0.1",
        "port": port,
        "tls": False,
        "user": "picstead",
        "password_file": password,
        "topic": "home/meters",
        "areas": frozenset({"shared"}),
        "folder": folder / "readings",
    }
    return Mqtt(**{**values, **how})


def test_newest_readings_reach_the_broker(
    shown: Photos, client: TestClient, broker: Broker, tmp_path: Path
) -> None:
    one, two, three, *_ = shown.shared
    mqtt = settings(tmp_path, broker.port)
    export = MeterExport(replace(shown.config, mqtt=mqtt), mqtt)
    export.update()
    assert not mqtt.folder.exists()

    shown.show(
        {
            one: ("2027-01-01T10:00:00", reading("100")),
            two: ("2027-02-01T10:00:00", reading("150.5")),
            three: ("2027-03-01T10:00:00", replace(reading("170"), sure=False)),
        }
    )
    export.update()
    assert publish_all(mqtt)
    [value] = [topic for topic in broker.kept if topic.endswith("/value")]
    assert value.startswith("home/meters/power/")
    assert value.endswith("/1_8_0/value")
    assert broker.kept == {
        value: "150.5",
        value.replace("/value", "/date"): "2027-02-01T10:00:00",
    }
    assert b"picstead" in broker.hello
    assert broker.hello.endswith(b"secret")

    # Nothing new, so nothing to do
    export.update()
    assert not (mqtt.folder / WAITING).exists()
    assert (mqtt.folder / SENT).exists()


def test_what_is_gone_is_removed(broker: Broker, tmp_path: Path) -> None:
    mqtt = settings(tmp_path, broker.port, user="", password_file=None)
    mqtt.folder.mkdir()
    for readings in ({"a": "1", "b": "ü" * 300}, {"b": "2"}):
        (mqtt.folder / WAITING).write_text(json.dumps(readings))
        assert publish_all(mqtt)
        assert broker.kept == readings
    assert publish_all(mqtt)


def test_waits_for_the_broker(
    broker: Broker, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    mqtt = settings(tmp_path, broker.port)
    mqtt.folder.mkdir()
    waiting = mqtt.folder / WAITING
    waiting.write_text('{"a": "1"}')
    broker.answer = 4
    assert not publish_all(mqtt)
    assert "wrong user name or password" in caplog.text
    assert "secret" not in caplog.text
    broker.close()
    assert not publish_all(replace(mqtt, port=1))
    assert waiting.exists()


def test_settings(tmp_path: Path) -> None:
    raw: dict[str, Any] = {"storage": {"library": "a", "service": "b"}}
    raw["areas"] = [{"id": "a", "name": "A", "path": "c", "members": []}]
    raw |= {"contents": {"enabled": True}, "meters": {"enabled": True}}
    table = {"enabled": True, "host": "broker", "areas": ["a"], "folder": "d"}
    found = parse_config({**raw, "mqtt": table}, tmp_path)
    assert found.meters == Meters()
    assert found.mqtt
    assert (found.mqtt.port, found.mqtt.topic) == (1883, "picstead/meters")
    mistakes: list[dict[str, Any]] = [
        *({"host": ""}, {"areas": []}, {"areas": [1]}, {"topic": "a/#"}, {"folder": ""})
    ]
    for wrong in mistakes:
        with pytest.raises(ConfigError):
            parse_config({**raw, "mqtt": {**table, **wrong}}, tmp_path)
    with pytest.raises(ConfigError):
        parse_config({**raw, "mqtt": table, "meters": {"enabled": False}}, tmp_path)
