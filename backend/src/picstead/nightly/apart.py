"""Runs the steps that need a model in a process of their own.

The libraries for models are large and not made for every processor. If one of them crashes
or takes too much memory, the run goes on and still publishes all new photos.
"""

import logging
import multiprocessing
from collections.abc import Callable
from contextlib import closing

from picstead.config import Config
from picstead.library import open_library
from picstead.nightly.progress import progress
from picstead.previews import PreviewStore
from picstead.run_status import RunLog

log = logging.getLogger(__name__)

# A function of a module, because the other process has to find it by its name.
Step = Callable[..., None]
# Every step watches the time itself. This is only for one that hangs.
_SPARE_SECONDS = 30 * 60


def call(step: Step, config: Config, minutes: int, deadline: float | None) -> None:
    context = multiprocessing.get_context("spawn")
    process = context.Process(target=work, args=(step, config, deadline, True), daemon=True)
    process.start()
    process.join(minutes * 60 + _SPARE_SECONDS)
    if process.is_alive():
        process.kill()
        process.join()
    if process.exitcode:
        log.error("%s ended with code %s", step.__module__, process.exitcode)
    process.close()


def work(step: Step, config: Config, deadline: float | None, apart: bool = False) -> None:
    if apart:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        logging.getLogger("picstead").addHandler(RunLog(config.library_dir, config.areas))
        progress.open(config.library_dir)
    with closing(open_library(config.library_dir)) as connection:
        step(connection, config, PreviewStore(config.library_dir), deadline)
