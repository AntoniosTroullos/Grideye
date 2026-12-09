"""Alert bot for security analysts (bot-v1): subscribe, daily brief, alerts, follow-up conversation."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..alerts import brief_bot
from ..auth.access import Principal
from ..auth.service import get_principal
from ..core.db import get_db
from ..core.settings import get_settings

router = APIRouter(tags=["bot"])


class SubscribeIn(BaseModel):
    on: bool = True
    lang: str = "nl"


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.get("/bot/status")
def status(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """My subscription, how many analysts subscribed, and whether outside channels are sandboxed."""
    p.require("alerts:read")
    mode = get_settings().notification_mode
    return {"version": brief_bot.VERSION, **brief_bot.subscription(db, p.employee_id), "langs": list(brief_bot.LANGS),
            "subscribers": len(brief_bot.recipients(db, p.org_id)), "mode": mode, "sandbox": mode != "live",
            "daily_hour_utc": brief_bot.DAILY_HOUR_UTC,
            "rules": ["Only analysts who subscribe themselves receive messages; nobody can subscribe someone else.",
                      "Daily brief from 06:00 UTC; on a calm day with nothing new, one line only.",
                      "Alerts once per item: severity 3, or severity 2 when confirmed or reported.",
                      "Outside channels (Teams) are simulated unless NOTIFICATION_MODE=live."]}


@router.post("/bot/subscribe")
def subscribe(body: SubscribeIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    return brief_bot.subscribe(db, p, body.on, body.lang)


@router.post("/bot/brief-now")
def brief_now(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Send today's brief to me now (only to me, and only if I subscribed)."""
    p.require("alerts:read")
    if not brief_bot.subscription(db, p.employee_id)["subscribed"]:
        return {"ok": False, "detail": "Subscribe first."}
    return brief_bot.run(db, p.org_id, force_brief=True, only_employee=p.employee_id)


@router.get("/bot/conversation")
def conversation(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    return {"messages": brief_bot.conversation(db, p.employee_id)}


@router.post("/bot/reply")
def reply(body: ReplyIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    if not brief_bot.subscription(db, p.employee_id)["subscribed"]:
        return {"ok": False, "answer": None, "detail": "Subscribe first."}
    return brief_bot.reply(db, p, body.text)
