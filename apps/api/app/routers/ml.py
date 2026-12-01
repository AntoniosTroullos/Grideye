"""Noise filter: model card, retraining, and people's relevant/noise feedback on events."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import audit, get_principal
from ..core.db import get_db
from ..core.models import Event, EventFeedback, MlModel
from ..ml import noise
from .common import iso

router = APIRouter(tags=["ml"])


def _card(db: Session, org_id: int) -> dict:
    m = db.scalar(select(MlModel).where(MlModel.org_id == org_id, MlModel.key == noise.KEY))
    counts = dict(db.execute(select(Event.is_noise, func.count()).where(Event.org_id == org_id).group_by(Event.is_noise)).all())
    feedback = db.scalar(select(func.count()).select_from(EventFeedback).where(EventFeedback.org_id == org_id)) or 0
    return {"trained": m is not None, "trained_at": iso(m.trained_at) if m else None, "card": m.card if m else None,
            "events_hidden": counts.get(True, 0), "events_kept": counts.get(False, 0), "feedback_count": feedback,
            "data_origin": "model", "version": noise.VERSION}


@router.get("/ml/noise")
def noise_card(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return _card(db, p.org_id)


@router.post("/ml/noise/train")
def noise_train(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("ingestion:run")
    m = noise.train(db, p.org_id)
    audit(db, p, "ml.noise.train", None, None, trained=m is not None)
    db.commit()
    if m is None:
        raise HTTPException(422, "Not enough labelled items yet: the filter needs at least 5 relevant and 5 noise examples.")
    return _card(db, p.org_id)


class FeedbackIn(BaseModel):
    label: Literal["relevant", "noise", "clear"]


@router.post("/events/{event_id}/feedback")
def event_feedback(event_id: int, body: FeedbackIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Record whether an event is relevant or noise for this person; retrains the filter so the feed learns at once."""
    p.require("events:read")
    e = db.get(Event, event_id)
    if not e or e.org_id != p.org_id:
        raise HTTPException(404, "Event not found")
    f = db.scalar(select(EventFeedback).where(EventFeedback.event_id == e.id, EventFeedback.employee_id == p.employee_id))
    if body.label == "clear":
        if f:
            db.delete(f)
    elif f:
        f.label = body.label
    else:
        db.add(EventFeedback(org_id=p.org_id, event_id=e.id, employee_id=p.employee_id, label=body.label))
    db.flush()
    m = noise.train(db, p.org_id)
    if m is None:  # not enough labels to train yet: still honour this person's explicit call
        e.is_noise = body.label == "noise"
    audit(db, p, "event.feedback", "event", e.id, label=body.label)
    db.commit()
    return {"id": e.id, "is_noise": e.is_noise, "noise_score": e.noise_score, "noise_explanation": e.noise_explanation, "your_label": None if body.label == "clear" else body.label}
