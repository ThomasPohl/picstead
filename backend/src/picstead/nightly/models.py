"""Models that are not part of Picstead. A command loads them once, the run only reads them."""

import hashlib
import shutil
import urllib.request
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from zipfile import BadZipFile, ZipFile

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
    # Path inside of the archive, if the address is one
    member: str = ""


def download(library_dir: Path, models: Iterable[Model], get: Get | None = None) -> int:
    """Fetch models that are missing. Returns the number of new files."""
    folder = library_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    missing: defaultdict[str, list[Model]] = defaultdict(list)
    for model in models:
        target = folder / model.name
        if not target.is_file() or fingerprint(target) != model.sha256:
            missing[model.address].append(model)
    loaded = folder / "download.new"
    for address, wanted in missing.items():
        try:
            with loaded.open("wb") as file:
                for part in (get or _get)(address):
                    file.write(part)
            for model in wanted:
                _take(loaded, model, folder / model.name)
        finally:
            loaded.unlink(missing_ok=True)
    return sum(map(len, missing.values()))


def _take(loaded: Path, model: Model, target: Path) -> None:
    draft = target.with_name(f"{model.name}.new")
    try:
        if model.member:
            with (
                ZipFile(loaded) as archive,
                archive.open(model.member) as source,
                draft.open("wb") as file,
            ):
                shutil.copyfileobj(source, file, _PART)
        else:
            shutil.copyfile(loaded, draft)
        if fingerprint(draft) != model.sha256:
            raise ModelError(f"{model.name} is not the expected file")
        draft.replace(target)
    except (BadZipFile, KeyError) as error:
        raise ModelError(f"{model.name} is not in the expected archive") from error
    finally:
        draft.unlink(missing_ok=True)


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
