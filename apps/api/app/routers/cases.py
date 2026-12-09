"""Case tracking for security analysts (cases-v1): open cases with status, timeline, assessment and indicators."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import get_principal
from ..core.db import get_db
from ..core.models import SecurityCase
from ..risk import cases

router = APIRouter(tags=["cases"])


class CaseIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    section: str
    severity: int = Field(default=1, ge=0, le=3)
    assessment: str = ""
    keywords: list[str] = []
    indicators: list[str] = []
    event_id: int | None = None


class IndicatorChange(BaseModel):
    index: int
    state: str


class CasePatch(BaseModel):
    status: str | None = None
    severity: int | None = Field(default=None, ge=0, le=3)
    assessment: str | None = None
    indicator: IndicatorChange | None = None
    add_indicator: str | None = None
    keywords: list[str] | None = None
    close_reason: str | None = None


class AttachIn(BaseModel):
    event_id: int
    note: str = ""


def _get(db: Session, p: Principal, case_id: int) -> SecurityCase:
    c = db.get(SecurityCase, case_id)
    if c is None or c.org_id != p.org_id:
        raise HTTPException(404, "Case not found")
    return c


@router.get("/cases")
def list_cases(include_closed: bool = False, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Open cases (most severe first), with new public events attached automatically by keyword."""
    p.require("events:read")
    return cases.listing(db, p.org_id, include_closed)


@router.get("/cases/{case_id}")
def get_case(case_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    c = _get(db, p, case_id)
    cases.match_new_events(db, c)
    db.commit()
    return cases.as_dict(db, c, full=True)


@router.post("/cases")
def create_case(body: CaseIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    try:
        c = cases.create(db, p, body.title, body.section, body.severity, body.assessment, body.keywords, body.indicators, body.event_id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    return cases.as_dict(db, c, full=True)


@router.patch("/cases/{case_id}")
def patch_case(case_id: int, body: CasePatch, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    c = _get(db, p, case_id)
    try:
        cases.update(db, p, c, status=body.status, severity=body.severity, assessment=body.assessment,
                     indicator=body.indicator.model_dump() if body.indicator else None, add_indicator=body.add_indicator,
                     keywords=body.keywords, close_reason=body.close_reason)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return cases.as_dict(db, c, full=True)


@router.post("/cases/{case_id}/events")
def attach_event(case_id: int, body: AttachIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    c = _get(db, p, case_id)
    try:
        cases.attach(db, p, c, body.event_id, body.note)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return cases.as_dict(db, c, full=True)
