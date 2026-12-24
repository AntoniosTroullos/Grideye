"""Store ENTSO-E outages and summarise what is unavailable now and what is coming (``outages-v1``).

See ``METHOD`` for the definitions shown with the figures.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from functools import partial

from sqlalchemy import delete, desc, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import GridOutage, MarketIngestRun
from ..core.settings import get_settings
from . import entsoe

VERSION = "outages-v1"
DUE_EVERY = timedelta(minutes=90)
RETRY_AFTER = timedelta(minutes=30)
#: The wait after a run that did not get to all zones in its time.
CONTINUE_AFTER = timedelta(minutes=15)
RETENTION = timedelta(days=35)
UPCOMING = timedelta(days=7)
METHOD = [
    "Out of service now: a unit's nominal power minus the capacity ENTSO-E reports as available at this moment, summed over active outages in the zone. Units without a nominal power are listed but not summed.",
    "Forced means ENTSO-E business type A54 (unplanned outage); planned means A53 (planned maintenance). Later revisions replace earlier ones; cancelled and withdrawn notices are hidden.",
    "Interconnector outages are listed with the capacity ENTSO-E reports as still available in the stated direction.",
]


def _last_run(db: Session) -> MarketIngestRun | None:
    return db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == entsoe.SOURCE).order_by(desc(MarketIngestRun.id)).limit(1)).first()


def ingest(db: Session, fetch=None) -> MarketIngestRun:
    previous = _last_run(db)
    fetch = fetch or partial(entsoe.fetch_all, previous=previous.detail if previous else None)
    run = MarketIngestRun(source=entsoe.SOURCE)
    db.add(run)
    db.flush()
    try:
        outages, log = fetch()
        rows = [{"key": o.key, "revision": o.revision, "kind": o.kind, "document_type": o.document_type, "status": o.status, "outage_type": o.outage_type,
                 "zone": o.zone, "zone_to": o.zone_to, "asset_name": o.asset_name[:200], "asset_eic": o.asset_eic, "psr_type": o.psr_type, "fuel": o.fuel,
                 "location": (o.location or "")[:200] or None, "nominal_mw": o.nominal_mw, "min_available_mw": o.min_available_mw, "start_at": o.start_at,
                 "end_at": o.end_at, "periods": o.periods, "reason_code": o.reason_code, "reason_text": o.reason_text, "source": entsoe.SOURCE, "data_origin": "live"}
                for o in outages]
        for i in range(0, len(rows), 500):
            stmt = insert(GridOutage).values(rows[i:i + 500])
            update = {c: stmt.excluded[c] for c in rows[0] if c != "key"}
            # Only a newer (or equal) revision replaces what is stored.
            db.execute(stmt.on_conflict_do_update(index_elements=["key"], set_=update, where=GridOutage.revision <= stmt.excluded.revision))
        db.execute(delete(GridOutage).where(GridOutage.end_at < utcnow() - RETENTION))
        errors = [e for e in log if e.get("error")]
        run.status = "partial" if errors and rows else "failed" if errors else "success"
        run.points, run.detail = len(rows), log
    except entsoe.NotConfigured as e:
        run.status, run.error, run.detail = "not_configured", str(e), []
    except Exception as e:
        run.status, run.error, run.detail = "failed", f"{type(e).__name__}: {e}"[:300], []
    run.finished_at = utcnow()
    db.commit()
    return run


def due(db: Session) -> bool:
    if not get_settings().entsoe_api_token:
        return False
    last = _last_run(db)
    if not last or not last.started_at:
        return True
    if last.status not in ("success", "partial"):
        wait = RETRY_AFTER  # while ENTSO-E is down, a try takes most of the refresh: leave room for the other sources
    elif any(e.get("not_started") for e in last.detail or []):
        wait = CONTINUE_AFTER
    else:
        wait = DUE_EVERY
    return utcnow() - last.started_at >= wait


def _row(o: GridOutage, at: datetime) -> dict:
    unavailable = entsoe.unavailable_at(o, at) if o.start_at <= at < o.end_at else None
    return {
        "key": o.key, "kind": o.kind, "type": o.outage_type, "zone": o.zone, "zone_to": o.zone_to, "asset": o.asset_name, "eic": o.asset_eic,
        "technology": entsoe.PSR.get(o.psr_type or "", (None, o.psr_type))[1], "fuel": o.fuel, "nominal_mw": o.nominal_mw,
        "min_available_mw": o.min_available_mw, "unavailable_now_mw": None if unavailable is None else round(unavailable),
        "start": o.start_at.isoformat(), "end": o.end_at.isoformat(), "ongoing": o.start_at <= at < o.end_at,
        "reason": o.reason_text or entsoe.REASONS.get(o.reason_code or ""), "data_origin": o.data_origin,
    }


def dedupe(rows: list) -> list:
    """One row per unit and period: the same outage can arrive in an A77 (production unit) and an A80 (generation unit)
    document; counting both would double the MW. Prefers A80, then the newest revision (validation-v1 counts these)."""
    best: dict = {}
    for o in rows:
        k = (o.kind, o.asset_eic or o.key, o.asset_name, o.start_at, o.end_at)
        cur = best.get(k)
        if cur is None or (o.document_type == "A80", o.revision) > (cur.document_type == "A80", cur.revision):
            best[k] = o
    return list(best.values())


def summary(db: Session, at: datetime | None = None, zone: str | None = None, limit: int = 60) -> dict:
    at = at or utcnow()
    configured = bool(get_settings().entsoe_api_token)
    last = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == entsoe.SOURCE).order_by(desc(MarketIngestRun.id)).limit(1)).first()
    base = {"version": VERSION, "configured": configured, "attribution": entsoe.ATTRIBUTION, "license_note": entsoe.LICENSE_NOTE,
            "method": METHOD,
            "last_run": {"status": last.status, "at": last.started_at.isoformat() if last.started_at else None, "outages": last.points, "error": last.error} if last else None}
    q = select(GridOutage).where(GridOutage.status == "active", GridOutage.end_at > at, GridOutage.start_at < at + UPCOMING)
    if zone:
        q = q.where((GridOutage.zone == zone) | (GridOutage.zone_to == zone))
    rows = dedupe(list(db.scalars(q)))
    if not rows:
        return base | {"available": False, "zones": {}, "ongoing": [], "upcoming": [], "interconnectors": []}
    zones: dict[str, dict] = defaultdict(lambda: {"unavailable_mw": 0.0, "forced_mw": 0.0, "planned_mw": 0.0, "units": 0, "units_without_nominal": 0, "by_fuel": defaultdict(float)})
    for o in rows:
        if o.kind != "generation" or not o.zone or not (o.start_at <= at < o.end_at):
            continue
        z = zones[o.zone]
        z["units"] += 1
        mw = entsoe.unavailable_at(o, at)
        if mw is None:
            z["units_without_nominal"] += 1
            continue
        z["unavailable_mw"] += mw
        z["forced_mw" if o.outage_type == "forced" else "planned_mw"] += mw
        z["by_fuel"][o.fuel or "other"] += mw
    zones_out = {k: {**{n: round(v) if isinstance(v, float) else v for n, v in z.items() if n != "by_fuel"},
                     "by_fuel": {f: round(v) for f, v in sorted(z["by_fuel"].items(), key=lambda kv: -kv[1])}} for k, z in sorted(zones.items())}
    gen = [_row(o, at) for o in rows if o.kind == "generation"]
    ongoing = sorted((r for r in gen if r["ongoing"]), key=lambda r: (r["type"] != "forced", -(r["unavailable_now_mw"] or 0)))
    upcoming = sorted((r for r in gen if not r["ongoing"]), key=lambda r: r["start"])
    links = sorted((_row(o, at) for o in rows if o.kind == "transmission"), key=lambda r: (not r["ongoing"], r["start"]))
    return base | {"available": True, "at": at.isoformat(), "zones": zones_out, "ongoing": ongoing[:limit], "upcoming": upcoming[:limit], "interconnectors": links[:limit],
                   "definitions": {"unavailable_mw": "Nominal power minus ENTSO-E's available capacity at this moment, summed over active outages (MW).",
                                   "forced_mw": "Part of the unavailable MW from unplanned outages (ENTSO-E business type A54).",
                                   "planned_mw": "Part of the unavailable MW from planned maintenance (business type A53)."}}
