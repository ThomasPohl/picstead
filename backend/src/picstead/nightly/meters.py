"""Reads electricity and gas meters in photos, so that nobody has to copy the numbers.

Switched off by default, and it needs the search for contents, which finds the photos of
meters. Two small models read the text: one finds lines, one reads them. What they read is
only a suggestion. Everybody who sees a photo can correct it, see service/meters.py.
"""

import io
import logging
import sqlite3
import time
from typing import TYPE_CHECKING

from PIL import Image

from picstead.config import Config
from picstead.database import transaction
from picstead.nightly.models import Model, ModelError, find, need_libraries
from picstead.nightly.progress import progress
from picstead.previews import PreviewStore

if TYPE_CHECKING:
    from picstead.nightly.meterreading import Reader

log = logging.getLogger(__name__)

# PP-OCRv6 of PaddleOCR, as packed in RapidOCR. Licenses: docs/licenses.md
_PACKAGE = (
    "https://files.pythonhosted.org/packages/95/6b"
    "/9867b4316ef83931a631470c9a79145a4f1206866085363b012b7bf58c75"
    "/rapidocr-3.10.1-py3-none-any.whl"
)
FINDER = Model(
    _PACKAGE,
    "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
    "ppocr_v6_small_det.onnx",
    "rapidocr/models/PP-OCRv6_det_small.onnx",
)
READER = Model(
    _PACKAGE,
    "6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
    "ppocr_v6_small_rec.onnx",
    "rapidocr/models/PP-OCRv6_rec_small.onnx",
)
MODELS = (FINDER, READER)
# The word of tools/words.txt for these photos
WORD = "Zähler"
# Grows when the result for a photo may change, so that all are read again.
VERSION = 1


def update(
    connection: sqlite3.Connection,
    config: Config,
    previews: PreviewStore,
    deadline: float | None,
) -> None:
    if not config.meters:
        return
    try:
        need_libraries()
        finder, reader = (find(config.library_dir, model) for model in MODELS)
        end = time.monotonic() + config.meters.minutes * 60
        if deadline is not None:
            end = min(end, deadline)
        waiting = select(connection)
        if waiting:
            from picstead.nightly.textmodel import TextModel

            read_all(connection, previews, TextModel(finder, reader), waiting, end)
    except ModelError as error:
        log.error("No meter readings: %s", error)
    except Exception:
        # The other results of the run are still good.
        log.exception("Reading meters failed")


def forget(connection: sqlite3.Connection) -> None:
    connection.execute("DELETE FROM reading")


def select(connection: sqlite3.Connection) -> list[str]:
    """Forget photos that show no meter any more. Returns those to read, the newest first."""
    found = """SELECT file.sha256 FROM content JOIN photo ON photo.id = content.photo
        JOIN file USING (area, path) WHERE word = ? AND color IS NOT NULL"""
    connection.execute(f"DELETE FROM reading WHERE sha256 NOT IN ({found})", (WORD,))  # noqa: S608
    rows = connection.execute(
        f"""{found} AND file.sha256 NOT IN (SELECT sha256 FROM reading WHERE version = ?)
        GROUP BY file.sha256 ORDER BY max(taken_at) DESC, file.sha256""",  # noqa: S608
        (WORD, VERSION),
    )
    return [row["sha256"] for row in rows]


def read_all(
    connection: sqlite3.Connection,
    previews: PreviewStore,
    reader: "Reader",
    waiting: list[str],
    end: float,
) -> None:
    # Needs numpy, which is only there for the models.
    from picstead.nightly.meterreading import read_meter

    progress.step("meters", len(waiting))
    for number, sha256 in enumerate(waiting):
        progress.done(number)
        if time.monotonic() >= end:
            log.info("%s photos of meters are not read yet", len(waiting) - number)
            return
        content = previews.preview(sha256)
        if not content:
            continue
        with Image.open(io.BytesIO(content)) as image:
            found = read_meter(image.convert("RGB"), reader)
        with transaction(connection):
            connection.execute(
                """INSERT OR REPLACE INTO reading
                (sha256, version, kind, value, register, meter, sure)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    *(sha256, VERSION, found.kind, found.value),
                    *(found.register, found.meter, found.sure),
                ),
            )
    log.info("Read %s photos of meters", len(waiting))
