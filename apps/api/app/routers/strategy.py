"""The organization's strategy profile (competitors, partners, M&A target segments) matched to current events."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import get_principal
from ..core.db import get_db
from ..strategy import profile
from .common import event_summary

router = APIRouter(tags=["strategy"])


@router.get("/strategy/profile")
def strategy_profile(days: int = 90, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return profile.build(db, p.org_id, max(1, min(days, 365)), event_summary)
