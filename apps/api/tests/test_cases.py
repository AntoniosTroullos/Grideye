"""Case tracking (cases-v1): starter cases, keyword auto-attach, timeline, status rules."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.clock import utcnow
from app.core.models import Event, Organization


def _event(db, title: str, status: str = "corroborated") -> Event:
    org = db.scalar(select(Organization).order_by(Organization.id))
    e = Event(org_id=org.id, title=title, summary="", event_type="general", status=status, priority="P2", data_origin="live",
              first_published_at=utcnow() - timedelta(hours=2), first_detected_at=utcnow() - timedelta(hours=1), independent_source_count=2)
    db.add(e)
    db.commit()
    return e


def test_starter_cases_auto_attach_and_timeline(db, client, as_user):
    e = _event(db, "Gemeenten tekenen beroep aan tegen Ventilus-tracé")
    h = as_user("pieter.claes")
    r = client.get("/v1/cases", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == "cases-v1" and len(body["cases"]) >= 4
    v = next(c for c in body["cases"] if c["project_key"] == "ventilus")
    assert v["event_count"] >= 1 and v["indicators"][0]["state"] == "watching"
    full = client.get(f"/v1/cases/{v['id']}", headers=h).json()
    hit = next(t for t in full["timeline"] if t["kind"] == "event" and t["event_id"] == e.id)
    assert hit["label"] == "reported" and "ventilus" in hit["reason"]
    assert any(t["kind"] == "change" for t in full["timeline"])


def test_create_update_and_close_needs_reason(db, client, as_user):
    e = _event(db, "Drones spotted over Tihange nuclear plant", status="unverified")
    h = as_user("pieter.claes")
    c = client.post("/v1/cases", json={"title": "Drones over Tihange", "section": "state_hybrid", "severity": 2, "keywords": ["tihange drone"],
                                       "indicators": ["Second sighting within a week"], "event_id": e.id}, headers=h).json()
    assert c["event_count"] == 1 and next(t for t in c["timeline"] if t["kind"] == "event")["label"] == "unconfirmed"
    r = client.patch(f"/v1/cases/{c['id']}", json={"indicator": {"index": 0, "state": "seen"}, "severity": 3}, headers=h).json()
    assert r["indicators"][0]["state"] == "seen" and r["severity"] == 3
    assert client.patch(f"/v1/cases/{c['id']}", json={"status": "closed"}, headers=h).status_code == 422
    done = client.patch(f"/v1/cases/{c['id']}", json={"status": "closed", "close_reason": "Police confirmed hobby drone"}, headers=h).json()
    assert done["status"] == "closed" and done["closed_at"]
    assert client.post("/v1/cases", json={"title": "Bad", "section": "nope"}, headers=h).status_code == 422
