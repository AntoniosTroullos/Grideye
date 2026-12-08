"""Infrastructure Map: real 220-380 kV grid layers, asset search, proximity and physics-informed screening."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import audit, get_principal
from ..core.db import get_db
from ..core.models import Company
from ..infra import load_allocation, network, service
from ..risk.simulate import _live_load

router = APIRouter(tags=["infrastructure"])


def _companies(db: Session, org_id: int) -> list[Company]:
    return list(db.scalars(select(Company).where(Company.org_id == org_id)))


@router.get("/infra/grid")
def infra_grid(p: Principal = Depends(get_principal)):
    """Transmission lines, HVDC links, substations and TYNDP 2020 projects (GeoJSON, public reference)."""
    p.require("events:read")
    return service.grid_geojson()


@router.get("/infra/summary")
def infra_summary(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return service.summary(_companies(db, p.org_id))


@router.get("/infra/substations")
def infra_substations(q: str = "", country: str | None = None, p: Principal = Depends(get_principal)):
    p.require("events:read")
    return {"substations": service.search_substations(q, country.upper() if country else None, limit=25)}


@router.get("/infra/nearby")
def infra_nearby(lat: float, lon: float, radius_km: float = 25.0, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return service.nearby(db, p.org_id, _companies(db, p.org_id), lat, lon, radius_km)


@router.get("/infra/hosting")
def infra_hosting(country: str = "BE", free_headroom_pct: float = 30.0, p: Principal = Depends(get_principal)):
    """Screening hosting capacity for every substation of a country (N-0, model output)."""
    p.require("events:read")
    return network.hosting_ranking(country.upper(), round(free_headroom_pct, 1), "load", 60)


@router.get("/infra/load")
def infra_load(country: str = "BE", total_mw: float | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Estimated load per substation (load-allocation-v1, model estimate). Without ``total_mw`` the latest stored live total
    load of the country is used; where none is stored only the shares are returned."""
    p.require("events:read")
    cc = country.upper()
    if cc not in load_allocation.load_buses():
        raise HTTPException(404, "Country not in the grid model.")
    live = _live_load(db).get(cc)
    total = total_mw if total_mw and total_mw > 0 else live
    out = load_allocation.table(cc, total, load_allocation.data_centre_loads(load_allocation.data_centre_rows(db)))
    out["total_source"] = "given" if total_mw and total_mw > 0 else ("live (latest stored hour)" if live else None)
    return out


class ConnectionIn(BaseModel):
    mw: float = Field(gt=0, le=5000)
    bus_id: int | None = None
    lat: float | None = None
    lon: float | None = None
    kind: Literal["load", "generation"] = "load"
    balance: Literal["country", "area"] = "country"
    free_headroom_pct: float = Field(30.0, gt=0, le=100)


@router.post("/infra/scenario/connection")
def infra_connection(body: ConnectionIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:create")
    res = network.connection_scenario(**body.model_dump())
    if "error" in res:
        raise HTTPException(400, res["error"])
    audit(db, p, "infra.scenario.connection", "substation", res["inputs"]["bus_id"], mw=body.mw, kind=body.kind)
    db.commit()
    return res


class OutageIn(BaseModel):
    line_id: int


@router.post("/infra/scenario/outage")
def infra_outage(body: OutageIn, p: Principal = Depends(get_principal)):
    p.require("scenarios:create")
    res = network.outage_scenario(body.line_id)
    if "error" in res:
        raise HTTPException(400, res["error"])
    return res
