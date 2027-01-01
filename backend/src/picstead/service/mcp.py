"""The Model Context Protocol, through which AI programs such as Claude use Picstead.

It is small enough to do without a library: every request is answered on its own, with a
single JSON document. Two generations of the protocol are in use. Newer programs state the
version with each request, older ones start with "initialize". See
https://modelcontextprotocol.io/specification/2026-07-28
"""

import base64
import binascii
import json
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from importlib.metadata import version
from typing import Any

from pydantic import ValidationError

from picstead.service.mcp_tools import INSTRUCTIONS, TOOLS, ToolError

MODERN = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26")
MAX_BODY = 64 * 1024

_META = "io.modelcontextprotocol/"
_SERVER = {"name": "picstead", "title": "Picstead", "version": version("picstead")}
_CAPABILITIES: dict[str, Any] = {"tools": {}}
_CACHED_MS = 3_600_000

_PARSE_ERROR = -32700
_INVALID_REQUEST = -32600
_UNKNOWN_METHOD = -32601
_INVALID_PARAMS = -32602
_HEADER_MISMATCH = -32020
_UNSUPPORTED_VERSION = -32022

# Gets the name of a tool and its checked arguments
Call = Callable[[str, Any], dict[str, Any]]


class Limit:
    """A program that runs in circles must not occupy the whole device."""

    def __init__(self, calls: int = 120, seconds: float = 60) -> None:
        self._calls, self._seconds = calls, seconds
        self._times: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allows(self, access: str) -> bool:
        now = time.monotonic()
        with self._lock:
            times = self._times.setdefault(access, deque())
            while times and times[0] < now - self._seconds:
                times.popleft()
            if len(times) >= self._calls:
                return False
            times.append(now)
            return True


class _Problem(Exception):
    def __init__(self, status: int, code: int, message: str, data: Any = None) -> None:
        super().__init__(message)
        self.status, self.code, self.data = status, code, data


def answer(
    body: bytes, headers: Mapping[str, str], call: Call
) -> tuple[int, dict[str, Any] | None]:
    """Status and content of the response to one message"""
    id = None
    try:
        try:
            message = json.loads(body)
        except (ValueError, RecursionError) as error:
            raise _Problem(400, _PARSE_ERROR, "Invalid JSON") from error
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            raise _Problem(400, _INVALID_REQUEST, "One JSON-RPC request is expected")
        if "id" not in message:
            return 202, None  # a notification, and none of them matters here
        id = message["id"]
        if not isinstance(id, str | int) or isinstance(id, bool):
            id = None
            raise _Problem(400, _INVALID_REQUEST, "The id must be a string or a number")
        params = message.get("params", {})
        if not isinstance(params, dict):
            raise _Problem(400, _INVALID_PARAMS, "The parameters must be an object")
        modern = _check_version(message["method"], params, headers)
        result = _result(message["method"], params, call, modern)
    except _Problem as problem:
        details: dict[str, Any] = {"code": problem.code, "message": str(problem)}
        if problem.data is not None:
            details["data"] = problem.data
        return problem.status, {"jsonrpc": "2.0", "id": id, "error": details}
    if modern:
        result = {"resultType": "complete", **result, "_meta": {f"{_META}serverInfo": _SERVER}}
    return 200, {"jsonrpc": "2.0", "id": id, "result": result}


def _check_version(method: str, params: dict[str, Any], headers: Mapping[str, str]) -> bool:
    """Whether this is a request of the newer generation"""
    meta = params.get("_meta")
    stated = meta.get(f"{_META}protocolVersion") if isinstance(meta, dict) else None
    header = headers.get("mcp-protocol-version")
    if stated is None and (method == "initialize" or header is None or header in LEGACY):
        return False
    if stated != header:
        raise _Problem(
            400, _HEADER_MISMATCH, "MCP-Protocol-Version and the version in _meta must be the same"
        )
    if stated != MODERN:
        supported = {"supported": [MODERN, *LEGACY], "requested": stated}
        raise _Problem(400, _UNSUPPORTED_VERSION, "Unsupported protocol version", supported)
    if headers.get("mcp-method") != method:
        raise _Problem(400, _HEADER_MISMATCH, "Mcp-Method does not match the method")
    if method == "tools/call" and _decoded(headers.get("mcp-name")) != params.get("name"):
        raise _Problem(400, _HEADER_MISMATCH, "Mcp-Name does not match the name of the tool")
    if not isinstance((meta or {}).get(f"{_META}clientCapabilities"), dict):
        raise _Problem(400, _INVALID_PARAMS, "The capabilities of the client are missing")
    return True


def _decoded(header: str | None) -> str | None:
    if header is None or not (header.startswith("=?base64?") and header.endswith("?=")):
        return header
    try:
        return base64.b64decode(header[9:-2], validate=True).decode()
    except (binascii.Error, UnicodeDecodeError):
        return None


def _result(method: str, params: dict[str, Any], call: Call, modern: bool) -> dict[str, Any]:
    cached = {"ttlMs": _CACHED_MS, "cacheScope": "private"} if modern else {}
    if method == "tools/list":
        return {"tools": [tool.describe() for tool in TOOLS.values()], **cached}
    if method == "tools/call":
        return _call_tool(params, call)
    if method == "server/discover" and modern:
        return {
            "supportedVersions": [MODERN, *LEGACY],
            "capabilities": _CAPABILITIES,
            "instructions": INSTRUCTIONS,
            **cached,
        }
    if method == "initialize" and not modern:
        wanted = params.get("protocolVersion")
        return {
            "protocolVersion": wanted if wanted in LEGACY else LEGACY[0],
            "capabilities": _CAPABILITIES,
            "serverInfo": _SERVER,
            "instructions": INSTRUCTIONS,
        }
    if method == "ping" and not modern:
        return {}
    raise _Problem(404 if modern else 200, _UNKNOWN_METHOD, "Method not found")


def _call_tool(params: dict[str, Any], call: Call) -> dict[str, Any]:
    name = params.get("name")
    tool = TOOLS.get(name) if isinstance(name, str) else None
    if tool is None:
        raise _Problem(200, _INVALID_PARAMS, "Unknown tool")
    try:
        arguments = tool.arguments.model_validate(params.get("arguments") or {})
        found = call(tool.name, arguments)
    except ValidationError as error:
        # The program can correct these itself.
        wrong = [
            f"{'.'.join(str(part) for part in item['loc']) or 'arguments'}: {item['msg']}"
            for item in error.errors()
        ]
        return _tool_error("; ".join(wrong))
    except ToolError as error:
        return _tool_error(str(error))
    text = json.dumps(found, ensure_ascii=False)
    return {"content": [{"type": "text", "text": text}], "structuredContent": found}


def _tool_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}
