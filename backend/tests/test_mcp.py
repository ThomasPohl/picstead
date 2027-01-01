import json
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from picstead.config import ConfigError, parse_config
from picstead.nightly.run import run
from picstead.service import mcp
from picstead.service.app import create_app

from .conftest import GUARD, Library, sign_in

HOME = "https://fotos.example.org"
VERSION = "io.modelcontextprotocol/protocolVersion"


def app(library: Library, device: str = "192.168.1.20", **settings: Any) -> TestClient:
    raw = {
        "storage": {"library": "library", "service": "service"},
        "areas": [{"id": "x", "name": "X", "path": "x", "members": []}],
        "mcp": {"enabled": True, "address": HOME, **settings},
    }
    wanted = parse_config(raw, library.folder).mcp
    return TestClient(create_app(replace(library.config, mcp=wanted)), client=(device, 5000))


def new_token(library: Library, user: str, areas: list[str]) -> str:
    browser = app(library)
    browser.headers.update(GUARD)
    sign_in(browser, user)
    answer = browser.post("/api/access", json={"name": "Claude", "areas": areas})
    assert answer.status_code == 201, answer.text
    return str(answer.json()["token"])


def ask(
    client: TestClient, token: str, method: str, params: dict[str, Any] | None = None, **more: str
) -> Any:
    """A request of the newer generation"""
    meta = {VERSION: mcp.MODERN, "io.modelcontextprotocol/clientCapabilities": {}}
    headers = {
        "Authorization": f"Bearer {token}",
        "MCP-Protocol-Version": mcp.MODERN,
        "Mcp-Method": method,
        **({"Mcp-Name": params["name"]} if params and "name" in params else {}),
        **{name.replace("_", "-"): value for name, value in more.items()},
    }
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": {**(params or {}), "_meta": meta},
    }
    return client.post("/mcp", json=body, headers=headers)


def use(client: TestClient, token: str, tool: str, **arguments: Any) -> Any:
    answer = ask(client, token, "tools/call", {"name": tool, "arguments": arguments})
    assert answer.status_code == 200, answer.text
    result = answer.json()["result"]
    if result.get("isError"):
        return result["content"][0]["text"]
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result["structuredContent"]


@pytest.fixture
def token(library: Library, client: TestClient) -> str:
    run(library.config)
    return new_token(library, "anna", ["gemeinsam"])


def test_switched_off_by_default(client: TestClient) -> None:
    assert client.post("/mcp", json={}).status_code == 404
    sign_in(client, "ben")
    assert client.get("/api/access").json()["address"] is None
    body = {"name": "Claude", "areas": ["gemeinsam"]}
    assert client.post("/api/access", json=body).status_code == 404


def test_only_from_the_home_network(library: Library, token: str) -> None:
    for address in ("127.0.0.1", "10.1.2.3", "192.168.1.20", "fd00::1", "::ffff:192.168.1.2"):
        assert ask(app(library, address), token, "tools/list").status_code == 200
    for address in ("203.0.113.7", "100.64.0.1", "2001:db8::1", "172.32.0.1", "unknown"):
        assert ask(app(library, address), token, "tools/list").status_code == 403
    narrow = app(library, networks=["192.168.2.0/24"])
    assert ask(narrow, token, "tools/list").status_code == 403


def test_needs_a_token(library: Library, token: str) -> None:
    client = app(library)
    assert ask(client, "wrong", "tools/list").status_code == 401
    assert client.post("/mcp", json={}).status_code == 401
    # Websites cannot use it, not even with a token.
    assert ask(client, token, "tools/list", Origin="https://evil.example").status_code == 403
    assert ask(client, token, "tools/list", Origin=HOME).status_code == 200
    # The sign-in of a browser does not count here.
    client.headers.update(GUARD)
    sign_in(client, "anna")
    assert client.post("/mcp", json={}).status_code == 401
    assert client.get("/mcp").status_code == 405


def test_tools(library: Library, token: str) -> None:
    client = app(library)
    overview = use(client, token, "overview")
    assert overview["areas"] == ["Gemeinsam"]
    assert sum(year["image"] for year in overview["years"].values())
    found = use(client, token, "search_photos", query="hallstatt", limit=2)
    assert found["total"] > 2 and len(found["photos"]) == 2
    photo = found["photos"][0]
    assert photo["link"] == f"{HOME}/#stapel?foto={photo['id']}"
    details = use(client, token, "get_photo", id=photo["id"])
    assert details["taken"] == photo["taken"]
    [album] = use(client, token, "list_albums", name="hallstatt")["albums"]
    inside = use(client, token, "search_photos", album=album["id"])
    assert inside["total"] == album["photos"]
    # Neither coordinates nor names of files leave the device.
    everything = json.dumps([overview, found, details, album])
    assert "IMG_" not in everything and "latitude" not in everything and "gps" not in everything

    year = photo["taken"][:4]
    by_date = use(client, token, "search_photos", first=year, last=year)
    assert all(other["taken"].startswith(year) for other in by_date["photos"])
    assert use(client, token, "search_photos", first="2099")["total"] == 0


def test_wrong_questions_get_helpful_answers(library: Library, token: str) -> None:
    client = app(library)
    assert "query" in use(client, token, "search_photos")
    assert "2019-08" in use(client, token, "search_photos", first="August")
    assert "limit" in use(client, token, "search_photos", query="a", limit=1000)
    assert "extra" in use(client, token, "get_photo", id="x", extra=1)
    assert "no photo" in use(client, token, "get_photo", id="x")


def test_private_areas_need_a_choice(library: Library, token: str) -> None:
    client = app(library)
    both = new_token(library, "anna", ["gemeinsam", "privat-anna"])
    total = {
        name: use(client, name, "search_photos", media="image")["total"] for name in (token, both)
    }
    assert total[token] < total[both]
    browser = app(library)
    browser.headers.update(GUARD)
    sign_in(browser, "anna")
    private = browser.get("/api/search?area=privat-anna&media=image").json()["photos"][0][0]
    assert "no photo" in use(client, token, "get_photo", id=private)
    assert use(client, both, "get_photo", id=private)["area"] == "Privat Anna"
    sign_in(browser, "ben")
    body = {"name": "Claude", "areas": ["privat-anna"]}
    assert browser.post("/api/access", json=body).status_code == 404


def test_owners_see_and_end_access(library: Library, token: str) -> None:
    client = app(library)
    use(client, token, "search_photos", query="hallstatt", limit=1)
    browser = app(library)
    browser.headers.update(GUARD)
    sign_in(browser, "ben")
    assert browser.get("/api/access").json()["access"] == []
    sign_in(browser, "anna")
    answer = browser.get("/api/access")
    [access] = answer.json()["access"]
    assert token not in answer.text
    [entry] = access["uses"]
    assert (entry["tool"], entry["photos"]) == ("search_photos", 1)
    assert json.loads(entry["arguments"]) == {"query": "hallstatt", "limit": 1}
    sign_in(browser, "ben")
    assert browser.delete(f"/api/access/{access['id']}").status_code == 404
    sign_in(browser, "anna")
    assert browser.delete(f"/api/access/{access['id']}").status_code == 204
    assert ask(client, token, "tools/list").status_code == 401


def test_both_generations_of_the_protocol(library: Library, token: str) -> None:
    client = app(library)
    found = ask(client, token, "server/discover").json()["result"]
    assert found["supportedVersions"][0] == mcp.MODERN
    assert found["resultType"] == "complete"
    unknown = ask(client, token, "resources/list")
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (404, -32601)
    wrong = ask(client, token, "tools/list", Mcp_Method="tools/call")
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (400, -32020)

    headers = {"Authorization": f"Bearer {token}"}

    def old(method: str, id: int | None = 1, **params: Any) -> Any:
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        return client.post("/mcp", json=body | ({"id": id} if id else {}), headers=headers)

    started = old("initialize", protocolVersion="2025-06-18", capabilities={}).json()["result"]
    assert started["protocolVersion"] == "2025-06-18"
    assert old("notifications/initialized", id=None).status_code == 202
    assert len(old("tools/list").json()["result"]["tools"]) == 4
    assert old("ping").json()["result"] == {}


def test_nonsense_never_breaks_it() -> None:
    def call(name: str, arguments: Any) -> dict[str, Any]:
        raise AssertionError

    for body in (b"", b"{", b"[]", b"1", b"\xff", b'{"method": 1}', b"[" * 5000):
        status, content = mcp.answer(body, {}, call)
        assert status == 400 and content and "error" in content
    ids: list[Any] = [None, True, [], {}]
    for id in ids:
        status, _ = mcp.answer(json.dumps({"method": "ping", "id": id}).encode(), {}, call)
        assert status == 400
    calls: list[Any] = [[], {"name": []}, {"name": "x"}, {"name": "get_photo", "arguments": [1]}]
    for params in calls:
        text = json.dumps({"method": "tools/call", "id": 1, "params": params})
        status, content = mcp.answer(text.encode(), {}, call)
        assert content and ("error" in content or content["result"]["isError"])


def test_programs_cannot_ask_without_end() -> None:
    limit = mcp.Limit(calls=2)
    assert [limit.allows("a") for _ in range(3)] == [True, True, False]
    assert limit.allows("b")


@pytest.mark.parametrize("settings", [{"address": ""}, {"networks": ["home"]}])
def test_configuration(library: Library, settings: dict[str, Any]) -> None:
    with pytest.raises(ConfigError, match="mcp"):
        app(library, **settings)
