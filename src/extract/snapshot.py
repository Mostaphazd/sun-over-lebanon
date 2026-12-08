"""Immutable raw snapshots.

Every extraction writes into a new folder data/raw/<snapshot_id>/. Raw files
are written once with mode "xb" (fail if the file exists), so nothing in a
snapshot is ever overwritten. manifest.json describes every file: source, URL,
request parameters, time, path, size, SHA-256 and record count. A snapshot
can be used by the pipeline only when its manifest says "complete".
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from src import config

MANIFEST = "manifest.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_snapshot_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Snapshot:
    def __init__(self, folder: Path, manifest: dict):
        self.folder = folder
        self.manifest = manifest

    # ------------------------------------------------------------ create / open
    @classmethod
    def create(cls, raw_dir: Path | None = None) -> "Snapshot":
        raw_dir = raw_dir or config.RAW_DIR
        snapshot_id = new_snapshot_id()
        folder = raw_dir / snapshot_id
        folder.mkdir(parents=True, exist_ok=False)
        manifest = {
            "snapshot_id": snapshot_id,
            "created_at_utc": utc_now(),
            "status": "incomplete",
            "user_agent": config.USER_AGENT,
            "interval": {"start_date": config.START_DATE, "end_date": config.END_DATE,
                         "timezone": config.TIMEZONE},
            "daily_variables": list(config.DAILY_VARIABLES),
            "selected_geonameids": [],
            "files": [],
            "errors": [],
        }
        snap = cls(folder, manifest)
        snap.save()
        return snap

    @classmethod
    def open(cls, snapshot_id: str, raw_dir: Path | None = None) -> "Snapshot":
        folder = (raw_dir or config.RAW_DIR) / snapshot_id
        path = folder / MANIFEST
        if not path.exists():
            raise FileNotFoundError(f"No manifest in {folder}")
        return cls(folder, json.loads(path.read_text(encoding="utf-8")))

    @classmethod
    def latest_complete(cls, raw_dir: Path | None = None) -> "Snapshot":
        raw_dir = raw_dir or config.RAW_DIR
        for folder in sorted(raw_dir.glob("*T*Z"), reverse=True):
            path = folder / MANIFEST
            if path.exists() and json.loads(path.read_text(encoding="utf-8"))["status"] == "complete":
                return cls.open(folder.name, raw_dir)
        raise FileNotFoundError(f"No complete snapshot in {raw_dir}. Run an extraction first.")

    # ------------------------------------------------------------ properties
    @property
    def snapshot_id(self) -> str:
        return self.manifest["snapshot_id"]

    @property
    def is_complete(self) -> bool:
        return self.manifest["status"] == "complete"

    # ------------------------------------------------------------ writing
    def save(self) -> None:
        """Rewrite the manifest (metadata only; raw files are never rewritten)."""
        tmp = self.folder / (MANIFEST + ".tmp")
        tmp.write_text(json.dumps(self.manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.folder / MANIFEST)

    def write_raw(self, relative: str, data: bytes) -> Path:
        """Write raw bytes once. If the name is taken (a retried request), add a suffix."""
        target = self.folder / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        stem, suffix, n = target.stem, target.suffix, 1
        while target.exists():
            n += 1
            target = target.with_name(f"{stem}__try{n}{suffix}")
        with open(target, "xb") as handle:      # "x": never overwrite
            handle.write(data)
        return target

    def add_file(self, entry: dict) -> None:
        self.manifest["files"].append(entry)
        self.save()

    def accepted_files(self, source: str) -> list[dict]:
        return [f for f in self.manifest["files"] if f["source"] == source and f["status"] == "ok"]

    def path_of(self, entry: dict) -> Path:
        return self.folder / entry["raw_path"]

    def verify_hashes(self) -> list[str]:
        """Return problems if any accepted raw file changed since extraction."""
        problems = []
        for entry in self.manifest["files"]:
            if entry["status"] != "ok":
                continue
            path = self.path_of(entry)
            if not path.exists():
                problems.append(f"missing raw file {entry['raw_path']}")
            elif sha256_bytes(path.read_bytes()) != entry["sha256"]:
                problems.append(f"SHA-256 mismatch for {entry['raw_path']}")
        return problems
