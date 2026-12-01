"""End-to-end vertical slice against Postgres: replay ingestion -> events -> dashboards ->
company profile -> cited AI answer -> notifications -> knowledge loop -> finance/engineering.

Tests in this module run in order and share state (they replay stages 2 and 3)."""

from __future__ import annotations

import json

from sqlalchemy import select

from app.core.models import Event, NotificationDelivery, SourceDocument

ROLES = ["market_intel", "strategy_finance", "grid_engineering", "regulatory", "executive", "innovation"]


def _voltaris(db):
    return db.scalar(select(Event).where(Event.title.ilike("%Voltaris%")))


def test_stage1_background_events(client, as_user, db):
    h = as_user("sophie.laurent")
    events = client.get("/v1/events", headers=h).json()
    items = events["items"] if isinstance(events, dict) else events
    assert len(items) >= 6
    statuses = {e["title"]: e["status"] for e in items}
    assert any("Kestrel" in t and s == "disputed" for t, s in statuses.items()), statuses
    assert _voltaris(db) is None


def test_stage2_unverified_rumour_creates_p0_alert(client, as_user, db):
    h = as_user("demo.presenter")
    r = client.post("/v1/demo/replay/2", headers=h)
    assert r.status_code == 200, r.text
    db.expire_all()
    e = _voltaris(db)
    assert e is not None and e.status == "unverified" and e.priority == "P0"
    n = client.get("/v1/notifications", headers=as_user("pieter.claes")).json()
    alert = next(i for i in n["items"] if i["alert_id"])
    assert "UNVERIFIED" in alert["title"]
    assert alert["routing_reason"]
    channels = {d["channel"]: d["status"] for d in alert["deliveries"]}
    assert channels.get("in_app") == "delivered"
    assert all(s == "simulated" for c, s in channels.items() if c != "in_app")


def test_stage3_official_confirms_and_syndication_is_not_independent(client, as_user, db):
    h = as_user("demo.presenter")
    assert client.post("/v1/demo/replay/3", headers=h).status_code == 200
    db.expire_all()
    e = _voltaris(db)
    assert e.status == "confirmed"
    docs = db.scalars(select(SourceDocument).where(SourceDocument.event_id == e.id)).all()
    assert len(docs) == 3
    assert sum(1 for d in docs if not d.is_independent) == 1
    detail = client.get(f"/v1/events/{e.id}", headers=as_user("lukas.weber")).json()
    assert detail["scoring"] and detail["claims"]
    # Re-running a stage is idempotent: no duplicate documents.
    client.post("/v1/demo/replay/3", headers=h)
    db.expire_all()
    assert len(db.scalars(select(SourceDocument).where(SourceDocument.event_id == e.id)).all()) == 3


def test_every_role_dashboard_renders(client, as_user):
    for role in ROLES:
        r = client.get(f"/v1/dashboards/{role}", headers=as_user("demo.presenter", role))
        assert r.status_code == 200, (role, r.text)
        body = r.json()
        assert body["kpis"], role
        for k in body["kpis"]:
            assert "definition" in k and "unit" in k


def test_role_access_is_enforced(client, as_user):
    r = client.get("/v1/dashboards/executive", headers=as_user("amelie.dubois"))
    assert r.status_code == 403


def test_company_profile_and_brief(client, as_user, db):
    h = as_user("sophie.laurent")
    cos = client.get("/v1/companies", params={"q": "Voltaris"}, headers=h).json()
    cid = (cos["items"] if isinstance(cos, dict) else cos)[0]["id"]
    prof = client.get(f"/v1/companies/{cid}", headers=h).json()
    assert prof["name"].startswith("Voltaris")
    assert prof["recent_events"] and prof["internal"]["allowed"]
    brief = client.post(f"/v1/companies/{cid}/brief", headers=h)
    assert brief.status_code == 200, brief.text


def test_confidential_meeting_hidden_from_lower_clearance(client, as_user):
    lukas = client.get("/v1/meetings", headers=as_user("lukas.weber")).json()
    amelie = client.get("/v1/meetings", headers=as_user("amelie.dubois")).json()
    titles = lambda rows: {m["title"] for m in (rows["items"] if isinstance(rows, dict) else rows)}  # noqa: E731
    secret = {t for t in titles(lukas) if "audit" in t.lower()}
    assert secret, titles(lukas)
    assert not (secret & titles(amelie))


def _ask(client, h, question, **ctx):
    conv = client.post("/v1/research/conversations", json={"title": "test", **ctx}, headers=h).json()
    events = []
    with client.stream("POST", f"/v1/research/conversations/{conv['id']}/messages", json={"content": question}, headers=h) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:]))
    return conv, events


def test_ai_answer_is_cited_and_persisted(client, as_user):
    h = as_user("pieter.claes")
    conv, events = _ask(client, h, "What are the implications of the Helion acquisition of Voltaris for our projects?")
    done = next(e for e in events if e.get("type") == "done")
    text = "".join(e.get("text", "") for e in events if e.get("type") == "delta")
    assert "[" in text and done.get("citations"), done
    saved = client.get(f"/v1/research/conversations/{conv['id']}", headers=h).json()
    assert len(saved["messages"]) >= 2


def test_knowledge_request_loop(client, as_user):
    pieter, lukas = as_user("pieter.claes"), as_user("lukas.weber")
    experts = client.get("/v1/experts", params={"topic": "Voltaris"}, headers=pieter).json()
    lukas_id = next(x["id"] for x in experts if x["name"] == "Lukas Weber")
    vid = next(c["id"] for c in client.get("/v1/companies", params={"q": "Voltaris"}, headers=pieter).json())
    kr = client.post("/v1/knowledge-requests", json={"recipient_id": lukas_id, "company_id": vid, "question": "Does the NSL-2 cable contract contain a change-of-control clause?"}, headers=pieter)
    assert kr.status_code == 200, kr.text
    kid = kr.json()["id"]
    assert client.post(f"/v1/knowledge-requests/{kid}/answer", json={"answer": "Yes, clause 14.2 allows termination on change of control."}, headers=lukas).status_code == 200
    assert client.post(f"/v1/knowledge-requests/{kid}/confirm", json={"sensitivity": "confidential"}, headers=lukas).status_code == 200
    know = client.get("/v1/knowledge", params={"q": "change of control"}, headers=pieter).json()
    rows = know["items"] if isinstance(know, dict) else know
    assert any("14.2" in k["content"] for k in rows)
    # Spec step 14: another authorized follower of the company gets the enriched update.
    marc = client.get("/v1/notifications", headers=as_user("marc.vermeulen")).json()["items"]
    assert any(n["kind"] == "knowledge_update" and "Voltaris" in n["title"] for n in marc)
    brief = client.get("/v1/briefings/today", headers=as_user("marc.vermeulen")).json()
    assert any("14.2" in k["content"] for k in brief["new_internal_knowledge"]), brief["new_internal_knowledge"]
    # The answered gap no longer appears for the requester.
    gaps = client.get(f"/v1/companies/{vid}", headers=pieter).json()["knowledge_gaps"]
    assert not any("change-of-control" in g["question"] for g in gaps)


def test_meeting_note_requires_confirmation(client, as_user):
    h = as_user("lukas.weber")
    ms = client.get("/v1/meetings", headers=h).json()
    m = (ms["items"] if isinstance(ms, dict) else ms)[0]
    note = client.post(f"/v1/meetings/{m['id']}/notes", json={"text": "Voltaris confirmed delivery slot for NSL-2 moves to Q3 2027. Action: Lukas to review penalty clause by Friday."}, headers=h)
    assert note.status_code == 200, note.text
    nid = note.json()["id"]
    assert note.json()["status"] == "pending_review"
    assert client.post(f"/v1/notes/{nid}/confirm", headers=h).status_code == 200


def test_finance_and_engineering(client, as_user, db):
    h = as_user("pieter.claes")
    sc = client.get("/v1/scenarios", headers=h).json()
    sid = (sc["items"] if isinstance(sc, dict) else sc)[0]["id"]
    r = client.post(f"/v1/scenarios/{sid}/run", headers=h)
    assert r.status_code == 200, r.text
    eng = client.post("/v1/engineering/scenario", json={"bus": "DE-ROST", "added_mw": 400, "mode": "charge", "save": False}, headers=as_user("lukas.weber"))
    assert eng.status_code == 200, eng.text
    assert eng.json()["limitations"]
    # Finance is permission-gated.
    assert client.post("/v1/finance/calculate", json={"capex_m_eur": 1}, headers=as_user("nora.hendriks")).status_code == 403


def test_briefings_differ_by_role(client, as_user):
    a = client.get("/v1/briefings/today", headers=as_user("pieter.claes")).json()
    b = client.get("/v1/briefings/today", headers=as_user("amelie.dubois")).json()
    assert a != b


def test_ack_alert_and_audit(client, as_user, db):
    h = as_user("marc.vermeulen")
    n = client.get("/v1/notifications", headers=h).json()
    nid = next(i["id"] for i in n["items"] if i["alert_id"])
    assert client.post(f"/v1/notifications/{nid}/ack", headers=h).status_code == 200
    audit = client.get("/v1/audit", headers=as_user("demo.presenter")).json()
    assert any(a["action"] == "alert.acknowledge" for a in audit)
    assert db.scalar(select(NotificationDelivery).where(NotificationDelivery.status == "sent")) is None


def test_unauthenticated_and_cron(client):
    assert client.get("/v1/events").status_code == 401
    assert client.post("/v1/internal/ingest").status_code == 401


def test_bootstrap_is_idempotent(client):
    r = client.get("/v1/internal/bootstrap")
    assert r.status_code == 200 and r.json()["seeded"] is False
