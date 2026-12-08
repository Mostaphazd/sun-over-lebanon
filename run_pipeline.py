"""One command for the whole pipeline: extract -> stage -> test -> load -> export.

  python run_pipeline.py                  new extraction, then build the warehouse
  python run_pipeline.py --replay latest  rebuild from the newest saved snapshot (no network)
  python run_pipeline.py --replay 20261208T160000Z   rebuild from one named snapshot
  python run_pipeline.py --extract-only   only pull the sources into a new snapshot
  python run_pipeline.py --resume <id>    finish an interrupted extraction, then build

Every run, successful or not, adds one row to data/ops/run_log.csv.
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
import uuid
from datetime import datetime, timezone

from src.extract.snapshot import Snapshot, utc_now
from src.logging_setup import setup_logging
from src.runlog import append_run

log = logging.getLogger("run_pipeline")


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sun over Lebanon data pipeline")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--replay", metavar="SNAPSHOT", help="'latest' or a snapshot id")
    group.add_argument("--extract-only", action="store_true")
    group.add_argument("--resume", metavar="SNAPSHOT", help="continue an incomplete snapshot")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    setup_logging(run_id)
    mode = ("replay" if args.replay else "extract-only" if args.extract_only
            else "resume" if args.resume else "extract+build")
    row = {"run_id": run_id, "mode": mode, "started_at_utc": utc_now(), "status": "failed"}
    t0 = time.perf_counter()
    log.info("run started, mode=%s", mode)
    try:
        if args.replay:
            snap = (Snapshot.latest_complete() if args.replay == "latest"
                    else Snapshot.open(args.replay))
            if not snap.is_complete:
                raise RuntimeError(f"snapshot {snap.snapshot_id} is not complete")
        else:
            from src.extract.run import run_extraction
            snap = run_extraction(resume_id=args.resume)
        row["snapshot_id"] = snap.snapshot_id
        if not args.extract_only:
            from src.pipeline import build
            row.update(build(snap, run_id))
        row["status"] = "success"
    except Exception as exc:  # the run log must record every failure
        row["error"] = f"{type(exc).__name__}: {exc}"
        log.exception("run failed")
    finally:
        row["ended_at_utc"] = utc_now()
        row["duration_s"] = round(time.perf_counter() - t0, 1)
        append_run(row)
        log.info("run %s finished: %s in %.1f s", run_id, row["status"], row["duration_s"])
    return 0 if row["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
