"""Prove that rebuilding from the same snapshot changes nothing.

Runs the pipeline twice in replay mode on one snapshot and compares, after
each run: row counts, key uniqueness, a SHA-256 of the full sorted content of
every analytical table, and the headline aggregates. The run-log and the
quarantine run_id legitimately differ between runs and are not compared.
Run:  python scripts/verify_idempotency.py [snapshot_id]     (default: latest)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_pipeline  # noqa: E402
from src import config  # noqa: E402
from src.extract.snapshot import Snapshot  # noqa: E402
from src.load.warehouse import fingerprint  # noqa: E402


def state() -> dict:
    con = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
    try:
        keys_unique = con.execute("""SELECT count(*) = count(DISTINCT (city_key, date_key))
                                     FROM fact_solar_day""").fetchone()[0]
        agg = con.execute("""SELECT count(*), round(sum(est_output_kwh), 6), round(avg(est_output_kwh), 9),
                                    min(date_key), max(date_key), count(DISTINCT city_key)
                             FROM fact_solar_day""").fetchone()
    finally:
        con.close()
    return {"tables": fingerprint(config.WAREHOUSE_PATH), "fact_keys_unique": bool(keys_unique),
            "aggregates": {"rows": agg[0], "sum_output_kwh": agg[1], "mean_output_kwh": agg[2],
                           "first_date_key": agg[3], "last_date_key": agg[4], "cities": agg[5]}}


def main() -> int:
    snap_id = sys.argv[1] if len(sys.argv) > 1 else Snapshot.latest_complete().snapshot_id
    runs = []
    for i in (1, 2):
        code = run_pipeline.main(["--replay", snap_id])
        if code != 0:
            print(f"replay {i} failed; see logs/pipeline.log")
            return 1
        runs.append(state())
    identical = runs[0] == runs[1]
    result = {"snapshot_id": snap_id, "identical": identical, "run_1": runs[0], "run_2": runs[1]}
    out = config.RESULTS_DIR / "idempotency.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nsnapshot {snap_id}: two replays {'IDENTICAL' if identical else 'DIFFERENT'}")
    for table, fp in runs[0]["tables"].items():
        same = fp == runs[1]["tables"][table]
        print(f"  {table:<18} {fp['rows']:>7} rows  sha256 {fp['sha256'][:16]}  {'same' if same else 'CHANGED'}")
    print(f"  fact keys unique: {runs[0]['fact_keys_unique']}  aggregates equal: "
          f"{runs[0]['aggregates'] == runs[1]['aggregates']}")
    print(f"evidence written to {out}")
    return 0 if identical else 1


if __name__ == "__main__":
    sys.exit(main())
