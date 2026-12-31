"""Runs the image libraries in a separate process.

A broken or malicious image can crash or hang a decoder. Here it only takes down
the worker, which is then replaced, and the run continues with the next image.
"""

import multiprocessing
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol, Self

from picstead.nightly.analyzer import Facts, analyze

_START_SECONDS = 60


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
            path = connection.recv()
        except (EOFError, KeyboardInterrupt):
            return
        connection.send(analyze(path))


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
        connection = self._connection or self._start()
        try:
            connection.send(path)
            if connection.poll(self._timeout):
                facts: Facts = connection.recv()
                return facts
            reason = "Timeout"
        except (EOFError, OSError):
            reason = "DecoderCrash"
        self._stop()
        return Facts(error=reason)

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
