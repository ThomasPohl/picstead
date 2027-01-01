"""Runs the image libraries in a separate process.

A broken or malicious image can crash or hang a decoder. Here it only takes down
the worker, which is then replaced, and the run continues with the next image.
"""

import logging
import multiprocessing
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol, Self, cast

from picstead.nightly.analyzer import Facts, analyze
from picstead.nightly.details import Entry, details
from picstead.nightly.handover import read_bundle

log = logging.getLogger(__name__)

_START_SECONDS = 60
_TASKS: dict[str, Callable[[Path], Any]] = {
    "analyze": analyze,
    "details": details,
    "bundle": read_bundle,
}


class Channel(Protocol):
    """One end of a pipe. Its class differs between Linux and Windows."""

    def send(self, obj: Any, /) -> None: ...
    def recv(self) -> Any: ...
    def poll(self, timeout: float, /) -> bool: ...
    def close(self) -> None: ...


def _serve(connection: Channel) -> None:
    connection.send(None)
    while True:
        try:
            task, path = connection.recv()
        except (EOFError, KeyboardInterrupt):
            return
        try:
            answer = _TASKS[task](path)
        except Exception as error:
            # Only bundles get here. The name is enough, as with a crash.
            answer = type(error).__name__
        connection.send(answer)


class ImageWorker:
    def __init__(self, timeout: float) -> None:
        self._timeout = timeout
        self._process: multiprocessing.process.BaseProcess | None = None
        self._connection: Channel | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._stop()

    def analyze(self, path: Path) -> Facts:
        answer = self._ask("analyze", path)
        return Facts(error=answer) if isinstance(answer, str) else answer

    def details(self, path: Path) -> list[Entry]:
        """All metadata of an image, or nothing if it is too broken to read"""
        answer = self._ask("details", path)
        return [] if isinstance(answer, str) else answer

    def bundle(self, path: Path) -> Facts | None:
        """What a helper found out, or nothing if it is not usable"""
        answer = self._ask("bundle", path)
        if isinstance(answer, str):
            log.warning("Result %s of the helper is not usable: %s", path.stem[:12], answer)
            return None
        return cast("Facts | None", answer)

    def _ask(self, task: str, path: Path) -> Any:
        """The answer, or the name of a problem"""
        connection = self._connection or self._start()
        try:
            connection.send((task, path))
            if connection.poll(self._timeout):
                return connection.recv()
            reason = "Timeout"
        except (EOFError, OSError):
            reason = "DecoderCrash"
        self._stop()
        return reason

    def _start(self) -> Channel:
        # "spawn" behaves the same on Linux and Windows.
        context = multiprocessing.get_context("spawn")
        connection, remote = context.Pipe()
        process = context.Process(target=_serve, args=(remote,), daemon=True)
        process.start()
        remote.close()
        self._process, self._connection = process, connection
        # Loading the libraries is slow on small devices and must not count as image time.
        try:
            ready = connection.poll(_START_SECONDS)
            if ready:
                connection.recv()
        except (EOFError, OSError):
            ready = False
        if not ready:
            self._stop()
            raise RuntimeError("The image worker does not start")
        return connection

    def _stop(self) -> None:
        if self._connection is not None:
            self._connection.close()
        if self._process is not None:
            self._process.kill()
            self._process.join()
            self._process.close()
        self._process = self._connection = None
