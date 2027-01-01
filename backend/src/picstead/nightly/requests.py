"""Requests that the service leaves for the run, one file for each kind."""

import json
from collections.abc import Mapping
from typing import Any

from picstead.config import Config


class Requests:
    """What the service asks for at this moment. People may change their mind during a run."""

    def __init__(self, config: Config, name: str) -> None:
        self._file = config.settings_dir and config.settings_dir / name
        self._state: tuple[int, int] | None = None
        self._found: dict[str, dict[str, Any]] = {}

    def get(self) -> Mapping[str, dict[str, Any]]:
        """By number. Raises OSError or ValueError if they cannot be read."""
        if self._file is None:
            return {}
        try:
            info = self._file.stat()
            if self._state != (state := (info.st_mtime_ns, info.st_ino)):
                text = self._file.read_text(encoding="utf-8")
                try:
                    self._found = {str(item["id"]): item for item in json.loads(text)["requests"]}
                except (KeyError, TypeError) as error:
                    raise ValueError("Not a list of requests") from error
                self._state = state
        except FileNotFoundError:
            return {}
        return self._found
