"""Shared fixtures. Every test writes into pytest's temporary folder, never into data/."""
from __future__ import annotations

import pytest

from src import config


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Point every output folder of the pipeline at a temporary directory."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "data" / "raw")
    monkeypatch.setattr(config, "WAREHOUSE_PATH", tmp_path / "data" / "warehouse" / "solar.duckdb")
    monkeypatch.setattr(config, "RUN_LOG_PATH", tmp_path / "data" / "ops" / "run_log.csv")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(config, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(config, "REQUEST_PAUSE_SECONDS", 0)
    return tmp_path
