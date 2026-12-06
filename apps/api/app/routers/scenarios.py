"""Event-driven scenario engine: propose from an event or a request, run, follow up, keep history (scenario-spec-v2)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import get_principal
from ..core.db import get_db
from ..core.models import SimRequest, WhatIf
from ..scenarios import drafter, engine, zonal
from ..scenarios import spec as S
from .common import iso
from .risk import _dispatch

router = APIRouter(tags=["scenarios"])
#: Full PyPSA confirmations an engineer may queue per day (plan default).
MAX_CONFIRMS_PER_DAY = 5


def _visible(p: Principal):
    return (WhatIf.org_id == p.org_id) & or_(WhatIf.author_id == p.employee_id, (WhatIf.shared_department.is_(True)) & (WhatIf.department == p.department))


def _get(db: Session, p: Principal, sid: int) -> WhatIf:
    w = db.scalar(select(WhatIf).where(WhatIf.id == sid, _visible(p)))
    if w is None:
        raise HTTPException(404, "Scenario not found")
    return w


def _pypsa_result(db: Session, w: WhatIf) -> dict | None:
    if w.sim_request_id is None:
        return None
    r = db.get(SimRequest, w.sim_request_id)
    return r.result if r is not None and r.status == "success" else None


def _view(db: Session, w: WhatIf, refresh: bool = False) -> dict:
    """Saved card; refreshed from the engines when a PyPSA confirmation has finished since it was saved."""
    res = w.result
    req = db.get(SimRequest, w.sim_request_id) if w.sim_request_id else None
    if refresh and req is not None and req.status == "success" and w.badge != "confirmed":
        res = engine.run(S.validate_spec(w.spec), db, pypsa_result=req.result)
        w.result, w.badge = res, res["badge"]
        db.commit()
    return res | {"id": w.id, "parent_id": w.parent_id, "event_id": w.event_id, "message": w.message, "drafted_by": w.drafted_by, "shared": w.shared_department,
                  "created_at": iso(w.created_at), "pypsa_request_id": w.sim_request_id, "pypsa_status": req.status if req else None,
                  "pypsa_error": req.error if req is not None and req.status == "failed" else None}


@router.get("/scenarios/spec")
def scenarios_spec(p: Principal = Depends(get_principal)):
    p.require("events:read")
    return {"version": S.VERSION, "types": S.TYPE_LABELS, "outputs": {k: {"unit": u, "definition": d} for k, (u, d) in S.OUTPUTS.items()}, "badges": S.BADGES,
            "schema": S.json_schema()}


class ProposeIn(BaseModel):
    event_id: int | None = None
    text: str | None = Field(default=None, max_length=2000)


@router.post("/scenarios/propose")
def scenarios_propose(body: ProposeIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Three draft scenarios for an event or a request (Claude when configured, rules otherwise). Inputs only."""
    p.require("events:read")
    if body.event_id is None and not (body.text or "").strip():
        raise HTTPException(400, "Give an event_id or a text.")
    try:
        return drafter.propose(db, p.org_id, event_id=body.event_id, text=body.text)
    except ValueError as e:
        raise HTTPException(404 if "not found" in str(e).lower() else 400, str(e)) from e


class RunIn(BaseModel):
    spec: dict
    parent_id: int | None = None
    message: str | None = Field(default=None, max_length=4000)
    drafted_by: str = Field(default="user", pattern="^(claude|rules|user)$")


def _save_and_run(db: Session, p: Principal, sp: S.ScenarioSpec, *, parent_id: int | None, message: str, drafted_by: str) -> dict:
    h = S.spec_hash(sp)
    # A confirmed PyPSA run of the same inputs in this organisation answers at once.
    prior = db.scalar(select(WhatIf).where(WhatIf.org_id == p.org_id, WhatIf.spec_hash == h, WhatIf.badge == "confirmed").order_by(desc(WhatIf.id)).limit(1))
    pres = _pypsa_result(db, prior) if prior else None
    res = engine.run(sp, db, pypsa_result=pres)
    w = WhatIf(org_id=p.org_id, author_id=p.employee_id, department=p.department, parent_id=parent_id, event_id=sp.event_id, type=sp.type, title=sp.title,
               spec=sp.model_dump(mode="json"), spec_hash=h, message=message, drafted_by=drafted_by, badge=res["badge"], result=res,
               sim_request_id=prior.sim_request_id if pres else None)
    db.add(w)
    db.commit()
    return _view(db, w)


@router.post("/scenarios/run")
def scenarios_run(body: RunIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Run a spec on the instant engines (and any precomputed or confirmed PyPSA run of it) and save it to the user's history."""
    p.require("events:read")
    try:
        sp = S.validate_spec(body.spec)
    except ValidationError as e:
        raise HTTPException(422, f"Not a valid scenario: {e.errors()[:3]}") from e
    if body.parent_id is not None:
        _get(db, p, body.parent_id)
    try:
        return _save_and_run(db, p, sp, parent_id=body.parent_id, message=body.message or "", drafted_by=body.drafted_by)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


class FollowupIn(BaseModel):
    message: str = Field(min_length=2, max_length=2000)


@router.post("/scenarios/{scenario_id}/followup")
def scenarios_followup(scenario_id: int, body: FollowupIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """A chat follow-up ("make it 5 data centres", "what if it lasts 3 weeks?") becomes a child scenario."""
    p.require("events:read")
    parent = _get(db, p, scenario_id)
    try:
        sp, by = drafter.followup(S.validate_spec(parent.spec), body.message)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return _save_and_run(db, p, sp, parent_id=parent.id, message=body.message, drafted_by=by)


@router.get("/scenarios/history")
def scenarios_history(limit: int = 50, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    rows = db.scalars(select(WhatIf).where(_visible(p)).order_by(desc(WhatIf.id)).limit(max(1, min(limit, 200)))).all()
    return [{"id": w.id, "parent_id": w.parent_id, "title": w.title, "type": w.type, "badge": w.badge, "created_at": iso(w.created_at), "shared": w.shared_department,
             "mine": w.author_id == p.employee_id, "event_id": w.event_id, "headline": (w.result or {}).get("headline")} for w in rows]


@router.get("/scenarios/{scenario_id}")
def scenarios_get(scenario_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return _view(db, _get(db, p, scenario_id), refresh=True)


class ShareIn(BaseModel):
    shared: bool = True


@router.post("/scenarios/{scenario_id}/share")
def scenarios_share(scenario_id: int, body: ShareIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    w = _get(db, p, scenario_id)
    if w.author_id != p.employee_id:
        raise HTTPException(403, "Only the author can share or unshare a scenario.")
    w.shared_department = body.shared
    db.commit()
    return {"id": w.id, "shared": w.shared_department, "department": w.department}


@router.post("/scenarios/{scenario_id}/confirm")
def scenarios_confirm(scenario_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Queue the zonal PyPSA run for this scenario (GitHub Actions). The card updates to 'confirmed' when it finishes."""
    p.require("events:read")
    w = _get(db, p, scenario_id)
    if w.sim_request_id:
        return _view(db, w, refresh=True)
    from datetime import timedelta

    from ..core.clock import utcnow

    since = utcnow() - timedelta(days=1)
    n = db.query(WhatIf).filter(WhatIf.author_id == p.employee_id, WhatIf.sim_request_id.is_not(None), WhatIf.created_at >= since).count()
    if n >= MAX_CONFIRMS_PER_DAY and not p.is_admin:
        raise HTTPException(429, f"At most {MAX_CONFIRMS_PER_DAY} PyPSA confirmations per person per day.")
    sp = S.validate_spec(w.spec)
    try:
        changes, note = zonal.to_changes(sp)
    except zonal.NotZonal as e:
        raise HTTPException(422, str(e)) from e
    r = SimRequest(org_id=p.org_id, title=w.title[:300], params={"spec": w.spec, "spec_hash": w.spec_hash}, changes=changes, mapping_note=note)
    db.add(r)
    db.flush()
    w.sim_request_id = r.id
    db.commit()
    return _view(db, w) | {"dispatch": _dispatch()}
