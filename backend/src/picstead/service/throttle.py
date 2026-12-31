"""Slows down password guessing."""

import threading
import time


class Throttle:
    """After a few failures, a name has to wait before the next attempt."""

    def __init__(self, free: int = 5, wait: float = 30, names: int = 1000) -> None:
        self._free, self._wait, self._names = free, wait, names
        self._failures: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    def seconds_left(self, name: str) -> int:
        with self._lock:
            count, last = self._failures.get(name, (0, 0.0))
        left = last + self._wait - time.monotonic()
        return max(1, round(left)) if count >= self._free and left > 0 else 0

    def failed(self, name: str) -> None:
        with self._lock:
            count, _ = self._failures.pop(name, (0, 0.0))
            self._failures[name] = (count + 1, time.monotonic())
            if len(self._failures) > self._names:
                del self._failures[next(iter(self._failures))]

    def succeeded(self, name: str) -> None:
        with self._lock:
            self._failures.pop(name, None)
