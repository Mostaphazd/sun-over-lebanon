"""The run-log table: one row per pipeline run, appended to data/ops/run_log.csv.

It lives outside the warehouse on purpose: the warehouse is rebuilt from
scratch on every run, while the run history must survive every rebuild.
"""
from __future__ import annotations

import csv

from src import config

FIELDS = ["run_id", "mode", "snapshot_id", "started_at_utc", "ended_at_utc", "duration_s",
          "status", "weather_rows_extracted", "fact_rows_loaded", "rows_quarantined",
          "warnings", "error"]


def append_run(row: dict, path=None) -> None:
    path = path or config.RUN_LOG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        if new_file:
            writer.writeheader()
        writer.writerow({k: row.get(k, "") for k in FIELDS})
