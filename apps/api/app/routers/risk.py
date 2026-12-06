"""Security Risk Intelligence: project delay radar, threats near assets and corridor siting screen."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import get_principal
from ..core.db import get_db
from ..risk import radar

router = APIRouter(tags=["risk"])


@router.get("/risk/radar")
def risk_radar(days: int = 180, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Tracked Elia Group build projects ranked by risk index, with permit stage, categories and the signals behind it."""
    p.require("events:read")
    return radar.radar(db, p.org_id, max(14, min(days, 730)))


@router.get("/risk/threats")
def risk_threats(days: int = 120, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Sabotage, theft, drone, cyber and subsea-cable items in the region, with the nearest project and substation."""
    p.require("events:read")
    return radar.threats(db, p.org_id, max(7, min(days, 730)))


class Waypoint(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class SitingIn(BaseModel):
    route: list[Waypoint] = Field(min_length=1, max_length=50)
    radius_km: float = Field(default=10.0, gt=0, le=50)


@router.post("/risk/siting")
def risk_siting(body: SitingIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Screen a candidate corridor (waypoints) against the public permit, opposition, environment and security record."""
    p.require("events:read")
    return radar.siting(db, p.org_id, [(w.lat, w.lon) for w in body.route], body.radius_km)
