"""Connects AI programs that only start local programs, such as Claude Desktop, to Picstead.

It passes each message on to the service and needs nothing but Python 3.9 or newer. The
environment variables PICSTEAD_MCP (address) and PICSTEAD_TOKEN come from the page "Account".
"""

import base64
import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

META = "io.modelcontextprotocol/protocolVersion"
writing = Lock()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """The token must only reach the configured address."""

    def redirect_request(self, *_):
        return None


def header(value):
    """Names with other characters than plain ASCII are sent in base64."""
    if value.isascii() and value.isprintable() and value == value.strip():
        return value
    return f"=?base64?{base64.b64encode(value.encode()).decode()}?="


def ask(opener, address, token, message):
    """The answer of the service, or None if there is none"""
    params = message.get("params")
    params = params if isinstance(params, dict) else {}
    meta = params.get("_meta")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Mcp-Method": header(str(message.get("method", ""))),
    }
    if isinstance(meta, dict) and META in meta:
        headers["MCP-Protocol-Version"] = header(str(meta[META]))
    if isinstance(params.get("name"), str):
        headers["Mcp-Name"] = header(params["name"])
    request = urllib.request.Request(address, json.dumps(message).encode(), headers)
    try:
        with opener.open(request, timeout=60) as response:
            content = response.read()
    except urllib.error.HTTPError as error:
        content = error.read()
        try:
            if "jsonrpc" in json.loads(content):
                return json.loads(content)
        except (ValueError, TypeError):
            pass
        return problem(message, f"Picstead answered with status {error.code}")
    except OSError as error:
        return problem(message, f"Picstead cannot be reached: {error}")
    return json.loads(content) if content else None


def problem(message, text):
    print(text, file=sys.stderr)
    if "id" not in message:
        return None
    return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32000, "message": text}}


def main():
    address, token = os.environ.get("PICSTEAD_MCP"), os.environ.get("PICSTEAD_TOKEN")
    if not address or not token:
        sys.exit("Set PICSTEAD_MCP and PICSTEAD_TOKEN")
    opener = urllib.request.build_opener(NoRedirect)
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")

    def handle(line):
        try:
            message = json.loads(line)
            answer = ask(opener, address, token, message) if isinstance(message, dict) else None
        except ValueError:
            return
        if answer is not None:
            with writing:
                print(json.dumps(answer, ensure_ascii=False), flush=True)

    with ThreadPoolExecutor(4) as pool:
        for line in sys.stdin:
            if line.strip():
                pool.submit(handle, line)


if __name__ == "__main__":
    main()
