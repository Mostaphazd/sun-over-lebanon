"""Whole pipeline on synthetic responses: idempotency, immutability, safe failure."""
import json

import duckdb
import pytest
import requests

import run_pipeline
from src import config
from src.extract.snapshot import Snapshot
from src.load.warehouse import fingerprint
from src.pipeline import build_dim_date
from tests.fakes import fake_get_factory


@pytest.fixture
def built(sandbox, monkeypatch):
    monkeypatch.setattr(requests.Session, "get", fake_get_factory(fail_once=True))
    assert run_pipeline.main([]) == 0
    return sandbox


def test_replay_twice_gives_identical_tables(built):
    first = fingerprint(config.WAREHOUSE_PATH)
    assert run_pipeline.main(["--replay", "latest"]) == 0
    second = fingerprint(config.WAREHOUSE_PATH)
    assert first == second                                   # same rows AND same content
    days = len(build_dim_date())                             # follows the configured interval
    assert first["fact_solar_day"]["rows"] == 20 * days
    runs = config.RUN_LOG_PATH.read_text().strip().splitlines()
    assert len(runs) == 3 and all(",success," in r for r in runs[1:])


def test_raw_snapshot_is_never_modified(built):
    snap = Snapshot.latest_complete()
    assert snap.verify_hashes() == []
    raw = next((snap.folder / "openmeteo").glob("city_*.json"))
    raw.write_bytes(raw.read_bytes() + b" ")                 # tamper with the raw layer
    assert run_pipeline.main(["--replay", "latest"]) == 1    # the build refuses to run


def test_failed_run_keeps_the_previous_warehouse(built, monkeypatch):
    before = fingerprint(config.WAREHOUSE_PATH)
    # Shorten the date dimension by one day: weather rows for 2026-11-30 now have
    # no date to point to, so the load fails inside the new file and is never published.
    monkeypatch.setattr(config, "END_DATE", "2026-11-29")
    assert run_pipeline.main(["--replay", "latest"]) == 1
    assert fingerprint(config.WAREHOUSE_PATH) == before
    last = config.RUN_LOG_PATH.read_text().strip().splitlines()[-1]
    assert ",failed," in last and "foreign key" in last.lower()   # caught by the DB constraint or the check


def test_demand_is_not_stored_in_the_warehouse(built):
    con = duckdb.connect(str(config.WAREHOUSE_PATH), read_only=True)
    cols = [c[0] for c in con.execute("DESCRIBE fact_solar_day").fetchall()]
    kinds = dict(con.execute("SELECT name, kind FROM model_assumptions").fetchall())
    con.close()
    assert not any(word in c for c in cols for word in ("demand", "shortfall", "deficit", "surplus"))
    assert kinds["default_demand"] == "scenario default (not data)"
    findings = json.loads((config.RESULTS_DIR / "findings.json").read_text())
    assert len(findings["scenarios"]) == 3
