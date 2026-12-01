"""PyPSA market-simulation results (runs execute in GitHub Actions, see apps/sim). Read-only here."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import get_principal
from ..core.db import get_db
from ..core.models import SimRun, SimScenario
from .common import iso

router = APIRouter(tags=["simulation"])


def _run(r: SimRun, n: int | None = None) -> dict:
    return {"id": r.id, "model_version": r.model_version, "status": r.status, "runner": r.runner, "started_at": iso(r.started_at), "finished_at": iso(r.finished_at),
            "period_start": iso(r.period_start), "period_end": iso(r.period_end), "error": r.error, "scenarios": n, "data_origin": "model"}


@router.get("/sim/runs")
def sim_runs(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    counts = dict(db.execute(select(SimScenario.run_id, func.count()).group_by(SimScenario.run_id)).all())
    return [_run(r, counts.get(r.id, 0)) for r in db.scalars(select(SimRun).order_by(desc(SimRun.id)).limit(20))]


@router.get("/sim/latest")
def sim_latest(run_id: int | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """The latest successful run (or a given one) with every scenario's summary; hourly data is fetched per scenario."""
    p.require("events:read")
    r = db.get(SimRun, run_id) if run_id else db.scalar(select(SimRun).where(SimRun.status == "success").order_by(desc(SimRun.id)).limit(1))
    if r is None:
        return {"run": None, "scenarios": [], "inputs": None}
    scs = db.scalars(select(SimScenario).where(SimScenario.run_id == r.id).order_by(SimScenario.id)).all()
    return {"run": _run(r, len(scs)), "inputs": r.inputs,
            "scenarios": [{"id": s.id, "key": s.key, "title": s.title, "kind": s.kind, "description": s.description, "trigger": s.trigger, "changes": s.changes, "summary": s.summary} for s in scs]}


@router.get("/sim/scenarios/{scenario_id}")
def sim_scenario(scenario_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    s = db.get(SimScenario, scenario_id)
    if s is None:
        raise HTTPException(404, "Scenario not found")
    return {"id": s.id, "run_id": s.run_id, "key": s.key, "title": s.title, "kind": s.kind, "summary": s.summary, "hourly": s.hourly, "data_origin": "model"}
