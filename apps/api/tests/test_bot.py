"""Alert bot (bot-v1): subscribers only, Dutch output, follow-ups, calm one-liner, alerts once per item, sandboxed."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.alerts import brief_bot
from app.core.clock import utcnow
from app.core.models import Employee, Event, EventFeedback, Notification, Organization, SecurityCase


def _event(db, title: str, status: str = "corroborated", **kw) -> Event:
    org = db.scalar(select(Organization).order_by(Organization.id))
    e = Event(org_id=org.id, title=title, summary="", event_type="general", status=status, priority="P2", data_origin="live",
              first_published_at=utcnow() - timedelta(hours=3), first_detected_at=utcnow() - timedelta(hours=2),
              independent_source_count=2, document_count=3, **kw)
    db.add(e)
    db.commit()
    return e


def test_only_subscribers_get_the_brief_in_their_language(db, client, as_user):
    _event(db, "Brandanschlag auf Strommast bei Berlin: Linksextremisten bekennen sich", lat=52.45, lon=13.5, geo_precision="city", country="DE")
    h = as_user("pieter.claes")
    st = client.get("/v1/bot/status", headers=h).json()
    assert st["version"] == "bot-v1" and st["sandbox"] is True
    assert client.post("/v1/bot/subscribe", json={"on": True, "lang": "nl"}, headers=h).json() == {"subscribed": True, "lang": "nl"}
    other = db.scalar(select(Employee).where(Employee.email == "lukas.weber@grideye.demo"))
    before = db.scalar(select(Notification.id).where(Notification.employee_id == other.id, Notification.kind.like("bot_%")))
    r = client.post("/v1/bot/brief-now", headers=h).json()
    assert r["briefs"] == 1 and r["recipients"] == 1
    assert before is None and db.scalar(select(Notification.id).where(Notification.employee_id == other.id, Notification.kind.like("bot_%"))) is None
    msgs = client.get("/v1/bot/conversation", headers=h).json()["messages"]
    brief = next(m for m in msgs if m["kind"] == "bot_brief")
    assert "Dagelijkse dreigingsbriefing" in brief["title"] and "[1]" in brief["body"]
    teams = next(d for d in brief["deliveries"] if d["channel"] == "teams")
    assert teams["mode"] == "sandbox" and "SANDBOX" in teams["detail"]
    alert = next(m for m in msgs if m["kind"] == "bot_alert" and "Strommast" in m["title"])
    assert "Wat betekent het voor Elia" in alert["body"]


def test_follow_ups_details_case_and_feedback(db, client, as_user):
    e = _event(db, "Russian spy ship seen near North Sea subsea cables off Zeebrugge")
    h = as_user("sophie.laurent")
    client.post("/v1/bot/subscribe", json={"on": True, "lang": "en"}, headers=h)
    client.post("/v1/bot/brief-now", headers=h)
    msgs = client.get("/v1/bot/conversation", headers=h).json()["messages"]
    brief = [m for m in msgs if m["kind"] == "bot_brief"][-1]
    line = next(x for x in brief["body"].splitlines() if "spy ship" in x)
    n = int(line.split("]")[0].strip("["))
    d = client.post("/v1/bot/reply", json={"text": f"details {n}"}, headers=h).json()["answer"]
    assert "What it means for Elia" in d and "spy ship" in d
    assert client.post("/v1/bot/reply", json={"text": "999"}, headers=h).json()["answer"].startswith("There is no item 999")
    assert "Case opened" in client.post("/v1/bot/reply", json={"text": f"case {n}"}, headers=h).json()["answer"]
    db.expire_all()
    assert db.scalar(select(SecurityCase).where(SecurityCase.title.like("%spy ship%"))) is not None
    assert "relevant" in client.post("/v1/bot/reply", json={"text": f"belangrijk {n}"}, headers=h).json()["answer"]
    emp = db.scalar(select(Employee).where(Employee.email == "sophie.laurent@grideye.demo"))
    db.expire_all()
    assert db.scalar(select(EventFeedback.label).where(EventFeedback.event_id == e.id, EventFeedback.employee_id == emp.id)) == "relevant"
    assert "Commands" in client.post("/v1/bot/reply", json={"text": "help"}, headers=h).json()["answer"]
    # The analyst's own messages and the bot's replies stay out of the notifications inbox.
    inbox = client.get("/v1/notifications?limit=200", headers=h).json()["items"]
    assert not any(x["kind"] in ("bot_user", "bot_reply") for x in inbox) and any(x["kind"] == "bot_brief" for x in inbox)


def test_alerts_once_per_item_and_calm_day_is_one_line(db, client, as_user):
    h = as_user("amelie.dubois")
    client.post("/v1/bot/subscribe", json={"on": True, "lang": "fr"}, headers=h)
    emp = db.scalar(select(Employee).where(Employee.email == "amelie.dubois@grideye.demo"))
    org_id = emp.org_id
    brief_bot.run(db, org_id, only_employee=emp.id)
    n1 = len(db.scalars(select(Notification).where(Notification.employee_id == emp.id, Notification.kind == "bot_alert")).all())
    brief_bot.run(db, org_id, only_employee=emp.id)
    n2 = len(db.scalars(select(Notification).where(Notification.employee_id == emp.id, Notification.kind == "bot_alert")).all())
    assert n1 == n2
    calm = {"status": {"value": "calm", "label": "Calme"}, "bottom_line": "", "sections": []}
    import app.alerts.brief_bot as bb

    orig = bb.threat_brief.build
    bb.threat_brief.build = lambda *a, **k: calm
    try:
        for n in db.scalars(select(Notification).where(Notification.employee_id == emp.id, Notification.kind == "bot_brief")):
            db.delete(n)
        db.commit()
        r = bb.run(db, org_id, only_employee=emp.id, now_hour=7)
    finally:
        bb.threat_brief.build = orig
    assert r["calm_notes"] == 1
    last = db.scalars(select(Notification).where(Notification.employee_id == emp.id, Notification.kind == "bot_brief").order_by(Notification.id.desc())).first()
    assert last.body.startswith("Calme") and "\n" not in last.body


def test_unsubscribed_cannot_reply_and_unsubscribe_stops_messages(db, client, as_user):
    h = as_user("marc.vermeulen")
    assert client.post("/v1/bot/reply", json={"text": "help"}, headers=h).json()["ok"] is False
    assert client.post("/v1/bot/subscribe", json={"on": True}, headers=h).json() == {"subscribed": True, "lang": "en"}
    client.post("/v1/bot/subscribe", json={"on": False}, headers=h)
    emp = db.scalar(select(Employee).where(Employee.email == "marc.vermeulen@grideye.demo"))
    assert all(e.id != emp.id for e, _ in brief_bot.recipients(db, emp.org_id))
