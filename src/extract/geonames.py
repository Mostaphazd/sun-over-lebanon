"""Extraction for source 2 (file): the GeoNames dump for Lebanon.

The zip is saved byte for byte in the snapshot. It is only opened to check
that it is a valid archive containing LB.txt and to count its records.
"""
from __future__ import annotations

import io
import logging
import zipfile

from src import config
from src.extract.http import ExtractionError, get_with_retry
from src.extract.snapshot import Snapshot, sha256_bytes, utc_now

log = logging.getLogger(__name__)
SOURCE = "geonames"


def count_records(data: bytes) -> int:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if "LB.txt" not in archive.namelist():
            raise ExtractionError(f"LB.zip has no LB.txt (contains {archive.namelist()})")
        with archive.open("LB.txt") as handle:
            return sum(1 for line in handle if line.strip())


def extract(snapshot: Snapshot, session) -> dict:
    """Download LB.zip into the snapshot unless it is already there (resume)."""
    done = snapshot.accepted_files(SOURCE)
    if done:
        log.info("GeoNames already in snapshot %s, not downloaded again", snapshot.snapshot_id)
        return done[0]
    retrieved_at = utc_now()
    response, attempts = get_with_retry(session, config.GEONAMES_URL)
    data = response.content
    path = snapshot.write_raw("geonames/LB.zip", data)     # raw bytes, untouched
    try:
        records = count_records(data)
    except (zipfile.BadZipFile, ExtractionError) as exc:
        snapshot.add_file({"source": SOURCE, "status": "invalid", "error": str(exc),
                           "url": config.GEONAMES_URL, "raw_path": path.relative_to(snapshot.folder).as_posix()})
        raise ExtractionError(f"GeoNames download is not a valid LB.zip: {exc}") from exc
    entry = {
        "source": SOURCE,
        "status": "ok",
        "url": config.GEONAMES_URL,
        "params": None,
        "retrieved_at_utc": retrieved_at,
        "http_status": response.status_code,
        "attempts": attempts,
        "raw_path": path.relative_to(snapshot.folder).as_posix(),
        "bytes": len(data),
        "sha256": sha256_bytes(data),
        "record_count": records,
        "last_modified_header": response.headers.get("Last-Modified"),
    }
    snapshot.add_file(entry)
    log.info("GeoNames: %d records, %d bytes, sha256 %s", records, len(data), entry["sha256"][:12])
    return entry
