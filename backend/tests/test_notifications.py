import json
import random
import urllib.error
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from fastapi.testclient import TestClient

from picstead import outbox
from picstead.areas import AreaStore
from picstead.config import Backup, Config, ConfigError, Notifications, parse_config
from picstead.library import open_library, publish
from picstead.nightly.run import run
from picstead.service import accounts, web_push
from picstead.service.backup import BackupWatch
from picstead.service.notifications import Notifier

from .conftest import PASSWORD, Library, sign_in
from .test_people import open_app

ADDRESS = "https://fcm.googleapis.com/fcm/send/abc"
NOON = datetime(2027, 8, 14, 12)


def test_example_of_the_standard() -> None:
    """RFC 8291, appendix A"""
    body = web_push.encrypt(
        b"When I grow up, I want to be a watermelon",
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg",
        own=web_push.private_key("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"),
        salt=web_push.decode("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert web_push.encode(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWA"
        "mS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxs"
        "j_Qulcy4a-fN"
    )


def test_signature() -> None:
    key = web_push.private_key(web_push.new_key())
    header = web_push.sign(key, ADDRESS, "mailto:a@example.org", 60)
    token, _, public = header.removeprefix("vapid t=").partition(", k=")
    text, _, signature = token.rpartition(".")
    raw = web_push.decode(signature)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), web_push.decode(public)).verify(
        encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
        text.encode(),
        ec.ECDSA(hashes.SHA256()),
    )
    claims = json.loads(web_push.decode(text.split(".")[1]))
    assert (claims["aud"], claims["sub"]) == ("https://fcm.googleapis.com", "mailto:a@example.org")


@pytest.mark.parametrize(
    "address",
    [
        "http://fcm.googleapis.com/x",
        "https://fcm.googleapis.com.example.org/x",
        "https://user@fcm.googleapis.com/x",
        "https://fcm.googleapis.com:8443/x",
        "https://192.168.0.1/x",
        "https://fcm.googleapis.com/x\r\nHost: a",
        "https://[x/",
        "",
    ],
)
def test_only_known_services(address: str) -> None:
    assert not outbox.is_allowed(address)
    assert outbox.is_allowed("https://web.push.apple.com/QGx")


class Phones:
    def __init__(self, library: Library) -> None:
        self.settings = Notifications("mailto:a@example.org", library.folder / "outbox")
        self.stamp = library.folder / "backup-ok"
        self.stamp.touch()
        self.config: Config = replace(
            library.config, notifications=self.settings, backup=Backup(self.stamp)
        )
        self.backup = BackupWatch(Backup(self.stamp))
        self.backup.look()

    def body(self, address: str = ADDRESS, *kinds: str) -> dict[str, Any]:
        key = ec.generate_private_key(ec.SECP256R1())
        return {
            "address": address,
            "p256dh": web_push.encode(web_push.public_bytes(key)),
            "auth": web_push.encode(random.randbytes(16)),
            "kinds": kinds or ("run", "backup", "memories"),
            "language": "de",
        }

    def look(self, now: datetime = NOON) -> int:
        """Number of notifications that are new"""
        areas = AreaStore(self.config)
        Notifier(self.config, self.settings, areas, self.backup).update(now)
        return len(self.sent())

    def sent(self, status: int = 201) -> list[str]:
        found = []

        def post(address: str, headers: dict[str, str], body: bytes) -> int:
            found.append(address)
            return status

        outbox.send_all(self.settings.outbox, post)
        return found

    def finish_run(self, state: str) -> None:
        with closing(open_library(self.config.library_dir)) as connection:
            number = connection.execute(
                "INSERT INTO run (started_at, finished_at, state) VALUES (?, ?, ?)",
                (datetime.now().astimezone().isoformat(),) * 2 + (state,),
            ).lastrowid
            assert number
            publish(connection, self.config.library_dir, number)


@pytest.fixture
def phones(library: Library) -> Iterator[tuple[Phones, TestClient]]:
    found = Phones(library)
    run(found.config)
    with closing(accounts.open_accounts(found.config.service_dir)) as connection:
        accounts.add_user(connection, "anna", PASSWORD, admin=True)
        accounts.add_user(connection, "ben", PASSWORD)
        accounts.set_edits(connection, "ben", False)
    with open_app(found.config) as client:
        yield found, client


def test_problems_are_told_once(phones: tuple[Phones, TestClient]) -> None:
    found, client = phones
    sign_in(client, "anna")
    state = client.get("/api/notifications").json()
    assert (state["offered"], state["kinds"]) == (["run", "backup", "memories"], None)
    assert client.post("/api/notifications/test").status_code == 404
    body = found.body(ADDRESS, "run", "backup")
    assert client.put("/api/notifications", json=body).status_code == 204
    assert client.get("/api/notifications").json()["kinds"] == ["backup", "run"]
    assert client.get("/api/notifications").json()["key"] == state["key"]
    assert found.look() == 0

    found.finish_run("failed")
    assert found.look() == 1
    found.finish_run("failed")
    assert found.look() == 0
    found.finish_run("ok")
    assert found.look() == 0
    found.finish_run("failed")
    assert found.look() == 1

    found.stamp.unlink()
    found.backup.look()
    assert (found.look(), found.look()) == (1, 0)

    assert client.post("/api/notifications/test").status_code == 204
    assert found.sent() == [ADDRESS]
    assert client.delete("/api/notifications").status_code == 204
    assert client.get("/api/notifications").json()["kinds"] is None


def test_others_only_hear_of_memories(phones: tuple[Phones, TestClient]) -> None:
    """Also those who may only view photos"""
    found, client = phones
    sign_in(client, "ben")
    assert client.get("/api/notifications").json()["offered"] == ["memories"]
    assert client.put("/api/notifications", json=found.body()).status_code == 204
    found.finish_run("failed")
    day = client.get("/api/search?media=image").json()["photos"][0][1]
    later = datetime.fromisoformat(day[:10]).replace(hour=12) + timedelta(days=366)
    while later.strftime("%m-%d") != day[5:10]:
        later += timedelta(days=1 if later.strftime("%m-%d") < day[5:10] else -1)
    assert found.look(later.replace(hour=3)) == 0
    assert found.look(later) == 1
    assert found.look(later.replace(hour=20)) == 0


def test_a_device_that_is_gone(phones: tuple[Phones, TestClient]) -> None:
    found, client = phones
    sign_in(client, "anna")
    client.put("/api/notifications", json=found.body())
    client.post("/api/notifications/test")
    # Busy at first, then the browser has withdrawn it.
    assert found.sent(503) == [ADDRESS]
    assert found.sent(410) == [ADDRESS]
    assert found.sent() == []
    found.look()
    assert client.get("/api/notifications").json()["kinds"] is None

    client.put("/api/notifications", json=found.body())
    found.finish_run("failed")
    assert client.delete("/api/session").status_code == 204
    assert found.look() == 0


def test_wrong_devices_are_refused(phones: tuple[Phones, TestClient]) -> None:
    found, client = phones
    assert client.get("/api/notifications").status_code == 401
    sign_in(client, "anna")
    for change in ({"address": "https://nas.example.org/"}, {"p256dh": "AAAA"}, {"auth": "!"}):
        body = {**found.body(), **change}
        assert client.put("/api/notifications", json=body).status_code == 422, change


def test_the_outbox_is_not_trusted(tmp_path: Path) -> None:
    (tmp_path / outbox.WAITING).mkdir()
    (tmp_path / outbox.GONE).mkdir()
    good = {
        "device": "a" * 32,
        "address": ADDRESS,
        "headers": {"Authorization": "", "Content-Encoding": "", "TTL": "", "Urgency": ""},
        "body": "",
    }
    bad = [{}, {**good, "device": "../x"}, {**good, "address": "https://nas.example.org"}]
    for number, message in enumerate([*bad, good]):
        file = tmp_path / outbox.WAITING / f"{number}.json"
        file.write_text(json.dumps(message))

    def fail(*_: object) -> int:
        raise urllib.error.URLError("offline")

    assert not outbox.send_all(tmp_path, fail)
    [left] = (tmp_path / outbox.WAITING).iterdir()
    assert left.name == "3.json"
    assert outbox.send_all(tmp_path, lambda *_: 410)
    assert [file.name for file in (tmp_path / outbox.GONE).iterdir()] == ["a" * 32]


def test_settings(library: Library) -> None:
    raw: dict[str, Any] = {"storage": {"library": "a", "service": "b"}, "areas": []}
    raw["areas"] = [{"id": "a", "name": "A", "path": "c", "members": []}]
    table = {"enabled": True, "contact": "mailto:a@example.org", "outbox": "d"}
    found = parse_config({**raw, "notifications": table}, library.folder)
    assert found.notifications and found.notifications.outbox == library.folder / "d"
    assert parse_config({**raw, "notifications": {"enabled": False}}, library.folder)
    for wrong in ({"contact": "a@example.org"}, {"outbox": ""}, {"contact": ""}):
        with pytest.raises(ConfigError):
            parse_config({**raw, "notifications": {**table, **wrong}}, library.folder)
    with open_app(library.config) as client:
        sign_in(client, "ben")
        assert client.get("/api/notifications").status_code == 404
