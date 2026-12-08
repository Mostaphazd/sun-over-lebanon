"""Run one full extraction into a new (or resumed) immutable snapshot."""
from __future__ import annotations

import logging

from src.extract import geonames, openmeteo
from src.extract.http import ExtractionError, make_session
from src.extract.snapshot import Snapshot, utc_now
from src.transform import geonames as stg_geonames
from src.transform.select_cities import select_cities

log = logging.getLogger(__name__)


def run_extraction(resume_id: str | None = None) -> Snapshot:
    session = make_session()
    snap = Snapshot.open(resume_id) if resume_id else Snapshot.create()
    if snap.is_complete:
        log.info("snapshot %s is already complete", snap.snapshot_id)
        return snap
    log.info("extracting into snapshot %s", snap.snapshot_id)

    # 1. GeoNames first: the weather requests depend on the selected cities.
    geo_entry = geonames.extract(snap, session)
    staged, _ = stg_geonames.stage(stg_geonames.read_raw(snap.path_of(geo_entry)))
    selected, _ = select_cities(staged)
    ids = [int(x) for x in selected["geonameid"]]
    if snap.manifest["selected_geonameids"] and snap.manifest["selected_geonameids"] != ids:
        raise ExtractionError("resumed snapshot selected different cities; start a new snapshot")
    snap.manifest["selected_geonameids"] = ids
    snap.save()
    log.info("selected cities: %s", ", ".join(selected["asciiname"]))

    # 2. Open-Meteo: one request per selected city.
    openmeteo.extract(snap, session, selected)

    snap.manifest["status"] = "complete"
    snap.manifest["completed_at_utc"] = utc_now()
    snap.save()
    log.info("snapshot %s complete: %d raw files", snap.snapshot_id,
             len([f for f in snap.manifest["files"] if f["status"] == "ok"]))
    return snap
