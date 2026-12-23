"""Endpoints of the web app (``/v1/ui``): the read models of its pages and the Scenario Builder. See app/ui/."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import audit, get_principal
from ..core.db import get_db
from ..ui import chats, events, monitoring, scenarios

router = APIRouter(prefix="/ui", tags=["web app"])


def _found(value, what: str):
    if value is None:
        raise HTTPException(404, f"This {what} does not exist.")
    return value


def _engine(fn, *args):
    try:
        return fn(*args)
    except scenarios.Rejected as e:
        raise HTTPException(422, str(e)) from e


# --------------------------------------------------------------------------------------------- monitoring


@router.get("/status")
def ui_status(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return events.status(db, p)


@router.get("/events")
def ui_events(limit: int = Query(50, ge=1, le=100), cursor: str | None = None, category: str | None = None, evidence: str | None = None, kind: str | None = None,
              country: str | None = None, minConfidence: int | None = Query(None, ge=0, le=100), view: Literal["important", "all"] = "important",  # noqa: N803 - the web app's name
              p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    try:
        return events.list_events(db, p, limit=limit, cursor=cursor, category=category, evidence=evidence, kind=kind, country=country, min_confidence=minConfidence, view=view)
    except ValueError as e:
        raise HTTPException(400, "The cursor is not valid.") from e


@router.get("/events/map")
def ui_events_map(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return events.map_events(db, p)


@router.get("/events/{event_id}/heading")
def ui_event_heading(event_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return {"heading": _found(events.get_event(db, p, event_id), "event").title}


@router.get("/articles")
def ui_articles(page: int = Query(1, ge=1, le=100_000), pageSize: int = Query(25, ge=1, le=100), result: Literal["passed", "skipped"] | None = None,  # noqa: N803
                rule: str | None = None, language: str | None = None, sourceId: str | None = None, tier: int | None = Query(None, ge=1, le=3),  # noqa: N803
                p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    return events.list_articles(db, p, page=page, page_size=pageSize, result=result, rule=rule, language=language, source_id=sourceId, tier=tier)


@router.get("/alerts/emergency")
def ui_emergency(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    return events.emergency_alerts(db, p)


@router.get("/weather")
def ui_weather(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("map:read")
    return monitoring.weather(db)


@router.get("/outages")
def ui_outages(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("map:read")
    return monitoring.outages(db)


# ----------------------------------------------------------------------------------------- administration


class ChannelIn(BaseModel):
    channel: Literal["web_push", "email", "sms"]
    enabled: bool


@router.get("/notifications")
def ui_notifications(page: int = Query(1, ge=1, le=100_000), p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    return monitoring.notification_log(db, p, page)


@router.get("/notification-channels")
def ui_channels(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return monitoring.channel_settings(db, p)


@router.patch("/notification-channels")
def ui_set_channel(body: ChannelIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    out = monitoring.set_channel(db, p, body.channel, body.enabled)
    audit(db, p, "preferences.update")
    db.commit()
    return out


# ---------------------------------------------------------------------------------------------- scenarios


class DraftIn(BaseModel):
    text: str | None = Field(default=None, max_length=2000)
    eventId: str | None = None  # noqa: N815 - the web app's name

    @model_validator(mode="after")
    def _needs_input(self) -> DraftIn:
        if not (self.text or "").strip() and not self.eventId:
            raise ValueError("Give a request or an event.")
        return self


class SpecIn(BaseModel):
    spec: dict[str, Any]


class FollowupIn(SpecIn):
    message: str = Field(min_length=2, max_length=2000)


class RunIn(SpecIn):
    weather: dict[str, Any] | None = None


class TurnIn(BaseModel):
    turn: dict[str, Any]
    eventId: str | None = None  # noqa: N815


@router.post("/scenarios/draft")
def ui_draft(body: DraftIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:create")
    return _found(_engine(scenarios.draft, db, p, (body.text or "").strip(), body.eventId), "event")


@router.post("/scenarios/followup")
def ui_followup(body: FollowupIn, p: Principal = Depends(get_principal)):
    p.require("scenarios:create")
    return _engine(scenarios.follow_up, body.spec, body.message)


@router.post("/scenarios/check")
def ui_check(body: SpecIn, p: Principal = Depends(get_principal)):
    p.require("scenarios:create")
    return _engine(scenarios.check, body.spec)


@router.post("/scenarios/run")
def ui_run(body: RunIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:create")
    return _engine(scenarios.run_scenario, db, p, body.spec, body.weather)


@router.get("/scenarios/runs")
def ui_runs(q: str = Query("", max_length=200), limit: int = Query(12, ge=1, le=100), p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return scenarios.list_runs(db, p, q, limit)


@router.get("/scenarios/map")
def ui_map_runs(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return scenarios.map_runs(db, p)


@router.get("/scenarios/runs/{run_id}")
def ui_get_run(run_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return _found(scenarios.get_run(db, p, run_id), "scenario run")


@router.get("/scenarios/runs/{run_id}/flows")
def ui_flows(run_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return _found(scenarios.flow_field(db, p, run_id), "scenario run")


@router.get("/scenarios/runs/{run_id}/zonal")
def ui_zonal(run_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return scenarios.get_zonal(db, p, run_id)


@router.post("/scenarios/runs/{run_id}/zonal")
def ui_run_zonal(run_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:create")
    return scenarios.run_zonal(db, p, run_id)


@router.get("/scenarios/runs/{run_id}/report")
def ui_report(run_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return {"report": scenarios.get_report(db, p, run_id)}


@router.post("/scenarios/runs/{run_id}/report")
def ui_create_report(run_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("reports:create")
    return {"report": _found(_engine(scenarios.create_report, db, p, run_id), "scenario run")}


@router.get("/scenarios/runs/{run_id}/report/pdf")
def ui_report_pdf(run_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    pdf, filename = _found(scenarios.get_report_pdf(db, p, run_id), "report")
    return Response(pdf, media_type="application/pdf", headers={"content-disposition": f'inline; filename="{filename}"'})


@router.get("/scenario-chats")
def ui_chats(limit: int = Query(30, ge=1, le=200), p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return chats.list_chats(db, p, limit)


@router.get("/scenario-chats/{chat_id}")
def ui_chat(chat_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return _found(chats.get_chat(db, p, chat_id), "chat")


@router.post("/scenario-chats/{chat_id}/turns")
def ui_chat_turn(chat_id: str, body: TurnIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:create")
    if not chats.add_turn(db, p, chat_id, body.turn, body.eventId):
        raise HTTPException(404, "This chat does not exist.")
    return {"ok": True}


@router.delete("/scenario-chats/{chat_id}")
def ui_delete_chat(chat_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:create")
    return _found(chats.delete_chat(db, p, chat_id), "chat")
