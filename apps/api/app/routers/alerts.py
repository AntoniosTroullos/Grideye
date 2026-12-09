from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import audit, get_principal
from ..core.clock import utcnow
from ..core.db import get_db
from ..core.models import Alert, Event, Notification, NotificationDelivery, UserPreference
from .common import event_summary, iso

router = APIRouter(tags=["alerts"])


@router.get("/notifications")
def notifications(unread_only: bool = False, limit: int = 50, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    stmt = select(Notification).where(Notification.employee_id == p.employee_id, Notification.kind.not_in(("bot_user", "bot_reply")))
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = db.scalars(stmt.order_by(desc(Notification.created_at)).limit(limit)).all()
    out = []
    for n in rows:
        deliveries = [{"channel": d.channel, "status": d.status, "mode": d.mode, "detail": d.detail} for d in db.scalars(select(NotificationDelivery).where(NotificationDelivery.notification_id == n.id))]
        out.append({"id": n.id, "kind": n.kind, "priority": n.priority, "title": n.title, "body": n.body, "link": n.link, "routing_reason": n.routing_reason, "created_at": iso(n.created_at),
                    "read_at": iso(n.read_at), "acknowledged_at": iso(n.acknowledged_at), "alert_id": n.alert_id, "deliveries": deliveries})
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.employee_id == p.employee_id, Notification.read_at.is_(None))) or 0
    return {"unread": unread, "items": out}


def _own(db: Session, p: Principal, nid: int) -> Notification:
    n = db.get(Notification, nid)
    if not n or n.employee_id != p.employee_id:
        raise HTTPException(404, "Notification not found")
    return n


@router.post("/notifications/{nid}/read")
def read(nid: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    n = _own(db, p, nid)
    n.read_at = n.read_at or utcnow()
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def read_all(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    for n in db.scalars(select(Notification).where(Notification.employee_id == p.employee_id, Notification.read_at.is_(None))):
        n.read_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/notifications/{nid}/ack")
def ack(nid: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    n = _own(db, p, nid)
    n.acknowledged_at = n.acknowledged_at or utcnow()
    n.read_at = n.read_at or utcnow()
    if n.alert_id:
        a = db.get(Alert, n.alert_id)
        if a and a.status == "open":
            a.status = "acknowledged"
    audit(db, p, "alert.acknowledge", "notification", n.id)
    db.commit()
    return {"ok": True}


@router.get("/alerts")
def alerts(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:read")
    rows = db.scalars(select(Alert).where(Alert.org_id == p.org_id).order_by(Alert.priority, desc(Alert.created_at)).limit(100)).all()
    out = []
    for a in rows:
        e = db.get(Event, a.event_id)
        recips = db.scalars(select(Notification).where(Notification.alert_id == a.id)).all()
        out.append({"id": a.id, "priority": a.priority, "title": a.title, "status": a.status, "created_at": iso(a.created_at), "responsible_department": a.responsible_department,
                    "explanation": a.explanation, "escalate_after_minutes": a.escalate_after_minutes, "event": event_summary(e),
                    "recipients": len(recips), "acknowledged": sum(1 for n in recips if n.acknowledged_at)})
    return out


@router.post("/alerts/{alert_id}/escalate")
def escalate(alert_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("alerts:escalate")
    a = db.get(Alert, alert_id)
    if not a or a.org_id != p.org_id:
        raise HTTPException(404, "Alert not found")
    a.status = "escalated"
    audit(db, p, "alert.escalate", "alert", a.id)
    db.commit()
    return {"status": a.status}


class PrefIn(BaseModel):
    channels: dict[str, list[str]]
    min_priority: str = "P2"


@router.get("/preferences")
def get_prefs(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    pref = db.get(UserPreference, p.employee_id)
    return {"channels": pref.channels if pref else {}, "min_priority": pref.min_priority if pref else "P2", "delivery_mode": "sandbox"}


@router.put("/preferences")
def put_prefs(body: PrefIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    allowed = {"in_app", "web_push", "email", "sms"}
    chans = {k: [c for c in v if c in allowed] for k, v in body.channels.items() if k in ("P0", "P1", "P2", "P3")}
    pref = db.get(UserPreference, p.employee_id) or UserPreference(employee_id=p.employee_id)
    pref.channels, pref.min_priority = chans, body.min_priority
    db.add(pref)
    audit(db, p, "preferences.update")
    db.commit()
    return {"channels": pref.channels, "min_priority": pref.min_priority}
