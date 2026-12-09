"""Public market series (Energy-Charts) and the power-plant reference layer."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import audit, get_principal
from ..core.db import get_db
from ..core.models import Company, MarketIngestRun
from ..market import energy_charts, grid, outages, service
from ..reference import grid_projects
from ..reference import plants as plant_ref
from .common import iso

router = APIRouter(tags=["market"])


@router.get("/market/overview")
def market_overview(country: str = "BE", days: int = 7, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    if country.upper() not in energy_charts.MARKETS:
        raise HTTPException(400, f"Supported markets: {', '.join(energy_charts.MARKETS)}")
    return service.overview(db, country, max(1, min(days, 31)))


@router.get("/grid/live")
def grid_live(hours: int = 48, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Observed hourly mix, carbon intensity, prices and physical flows for BE, NL, DE, FR and GB."""
    p.require("events:read")
    return grid.live(db, hours)


@router.get("/grid/context")
def grid_context(zone: str = "BE", p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Weather forecast for the zone, Core flow-based congestion and Belgian gas flows from the extra public feeds."""
    p.require("events:read")
    return grid.context(db, zone)


@router.get("/market/validation")
def data_validation(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Latest data validation (validation-v1): cross-source agreement, freshness, ranges, duplicates."""
    from ..market import validation

    p.require("events:read")
    v = validation.latest(db)
    if v is None:
        validation.run(db)
        v = validation.latest(db)
    return (v or {}) | {"definition": validation.DEFINITION}


@router.get("/grid/projects")
def tracked_grid_projects(days: int = 90, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Planned Belgian grid projects (public reference) with the market events that mention them."""
    p.require("events:read")
    return grid_projects.tracked(db, p.org_id, max(7, min(days, 365)))


@router.get("/grid/outages")
def grid_outages(zone: str | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Planned and forced generation and interconnector outages (ENTSO-E), ongoing and in the next 7 days."""
    p.require("events:read")
    return outages.summary(db, zone=zone.upper() if zone else None)


def _run_dict(r: MarketIngestRun) -> dict:
    return {"id": r.id, "source": r.source, "started_at": iso(r.started_at), "finished_at": iso(r.finished_at), "status": r.status, "points": r.points,
            "detail": r.detail if r.source != "elia-catalog" else [{"id": d.get("id"), "title": d.get("title"), "license": d.get("license")} for d in r.detail or []], "error": r.error}


@router.get("/market/feeds")
def market_feeds(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Each extra public feed (weather, congestion, gas): whether it is configured, its interval and last run."""
    p.require("events:read")
    from ..market import feeds

    return feeds.status(db)


@router.get("/market/runs")
def market_runs(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return [_run_dict(r) for r in db.scalars(select(MarketIngestRun).order_by(MarketIngestRun.id.desc()).limit(20))]


@router.post("/market/ingest")
def market_ingest(days: int | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("ingestion:run")
    run = service.ingest(db, days=None if days is None else max(1, min(days, 31)))
    audit(db, p, "market.ingest", "market_ingest_run", run.id, status=run.status, points=run.points)
    db.commit()
    return _run_dict(run)


@router.get("/reference/power-plants")
def power_plants(country: str | None = None, fuel: str | None = None, min_mw: float = 0, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("map:read")
    companies = list(db.scalars(select(Company).where(Company.org_id == p.org_id)))
    countries = {c.strip().upper() for c in country.split(",")} if country else None
    fuels = {f.strip().lower() for f in fuel.split(",")} if fuel else None
    return plant_ref.plants(companies, countries, fuels, min_mw)


@router.get("/reference/data-centres")
def data_centres(country: str | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Data centres mapped in OpenStreetMap (ODbL), latest weekly snapshot. Refreshed by /internal/refresh."""
    from ..reference import data_centres as dc

    p.require("map:read")
    return dc.layer(db, {c.strip().upper() for c in country.split(",")} if country else None)


@router.get("/reference/large-consumers")
def large_consumers(p: Principal = Depends(get_principal)):
    """Publicly known large energy-intensive sites in Belgium (curated, large-sites-v1). Demand is not published, so none is given."""
    from ..reference import large_sites

    p.require("map:read")
    return large_sites.consumers()
