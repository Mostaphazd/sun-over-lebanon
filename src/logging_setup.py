"""Log to the console and to logs/pipeline.log, with the run id on every line."""
from __future__ import annotations

import logging
import sys

from src import config


class RunIdFilter(logging.Filter):
    def __init__(self, run_id: str):
        super().__init__()
        self.run_id = run_id

    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = self.run_id
        return True


def setup_logging(run_id: str) -> None:
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s run=%(run_id)s %(name)s: %(message)s",
                            "%Y-%m-%d %H:%M:%S")
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(logging.INFO)
    for handler in (logging.StreamHandler(sys.stdout),
                    logging.FileHandler(config.LOG_DIR / "pipeline.log", encoding="utf-8")):
        handler.setFormatter(fmt)
        handler.addFilter(RunIdFilter(run_id))
        root.addHandler(handler)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
