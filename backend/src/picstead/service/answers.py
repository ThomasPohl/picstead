"""Keeps answers that take long to find until something changes.

With 50,000 photos some queries look through nearly all of them. On a small computer that
takes seconds, although most answers stay the same until the next night.
"""

import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import Any, TypeVar, cast

T = TypeVar("T")

# Enough for the pages of a family. Lists of photos for a whole year are not kept here.
_MOST = 64


class Answers:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._known: OrderedDict[tuple[object, ...], tuple[str, Any]] = OrderedDict()

    def get(self, key: tuple[object, ...], state: str, find: Callable[[], T]) -> T:
        """What `find` returns, or what it returned before in the same state.

        The key has to contain everything that the answer depends on besides the state, above
        all the areas of the account. Nobody may change an answer.
        """
        with self._lock:
            known = self._known.get(key)
            if known and known[0] == state:
                self._known.move_to_end(key)
                return cast("T", known[1])
        # Two requests at once may both look. That is better than waiting for each other.
        answer = find()
        with self._lock:
            self._known[key] = (state, answer)
            self._known.move_to_end(key)
            while len(self._known) > _MOST:
                self._known.popitem(last=False)
        return answer
