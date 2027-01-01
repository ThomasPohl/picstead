"""Models that are not part of Picstead. A command loads them once, the run only reads them."""

import hashlib
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path

FOLDER = "models"
_PART = 1 << 20

Get = Callable[[str], Iterable[bytes]]


class ModelError(Exception):
    """A model is missing, damaged or cannot be used."""


@dataclass(frozen=True)
class Model:
    address: str
    sha256: str
    name: str


def download(library_dir: Path, models: Iterable[Model], get: Get | None = None) -> int:
    """Fetch models that are missing. Returns the number of new files."""
    folder = library_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    new = 0
    for model in models:
        target = folder / model.name
        if target.is_file() and fingerprint(target) == model.sha256:
            continue
        draft = target.with_name(f"{model.name}.new")
        content = hashlib.sha256()
        try:
            with draft.open("wb") as file:
                for part in (get or _get)(model.address):
                    content.update(part)
                    file.write(part)
            if content.hexdigest() != model.sha256:
                raise ModelError(f"{model.name} is not the expected file")
            draft.replace(target)
        finally:
            draft.unlink(missing_ok=True)
        new += 1
    return new


def find(library_dir: Path, model: Model) -> Path:
    path = library_dir / FOLDER / model.name
    if not path.is_file():
        raise ModelError("The model is missing. Load it with: picstead models")
    if fingerprint(path) != model.sha256:
        raise ModelError(f"{path.name} is damaged. Load it again with: picstead models")
    return path


def fingerprint(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def need_libraries() -> None:
    if not all(find_spec(name) for name in ("numpy", "onnxruntime")):
        raise ModelError("The libraries are missing. Install picstead[models]")


def _get(address: str) -> Iterator[bytes]:
    with urllib.request.urlopen(address, timeout=60) as answer:  # noqa: S310
        while part := answer.read(_PART):
            yield part
