"""Noise filter (noise-v1): weak labels, training, guardrails, feedback and the feed's hide/show behaviour."""

from __future__ import annotations

from types import SimpleNamespace as NS

from sqlalchemy import select

from app.core.clock import utcnow
from app.core.models import Event, MlModel
from app.ml import noise

FAR = ["Queensland battery project referred under EPBC Act", "Texas ERCOT solar auction closes", "India approves tariffs for 2GW of storage",
       "Australia's NEM storage hits record", "Japan utility buys battery cells", "California BESS fire prompts review", "Philippines rooftop solar costs fall",
       "Chile lithium output rises", "Brazil wind auction results", "Canadian solar factory stake"]
HOME = ["Belgium capacity market auction results", "Germany grid connection reform adopted", "North Sea offshore wind tender launched",
        "Dutch TSO congestion map updated", "French interconnector capacity rises", "UK subsea cable project approved", "EU network code consultation opens",
        "Poland battery storage auction", "Danish offshore hub delayed", "Luxembourg grid tariffs change"]


def _ev(title, **kw):
    return NS(id=kw.get("id", 1), title=title, summary="", priority=kw.get("priority", "P3"), relevance=kw.get("relevance", 10), data_origin="live", companies=[], country=kw.get("country"))


def test_geography_and_weak_labels():
    assert noise.geography(_ev("Elia expands grid in Belgium")) == "home"
    assert noise.geography(_ev("Contact us about Queensland storage")) == "far"
    assert noise.geography(_ev("Write to us about battery contracts")) == "none"  # 'us' the pronoun is not the USA
    assert noise.weak_label(_ev("Queensland battery", priority="P2")) == 0
    assert noise.weak_label(_ev("Queensland battery", priority="P1")) == 1  # P0/P1 are never weak noise
    assert noise.weak_label(_ev("New HansaLink interconnector milestone")) == 1  # strategy keyword
    assert noise.weak_label(_ev("Battery contracts explained", relevance=30)) is None


def _add(db, titles, org_id):
    for t in titles:
        db.add(Event(org_id=org_id, title=t, summary="", event_type="general", priority="P3", relevance=5, data_origin="live", first_published_at=utcnow()))
    db.flush()


def test_train_hides_noise_but_keeps_guarded_items(db, client, as_user):
    org_id = db.scalar(select(Event.org_id).limit(1))
    _add(db, [f"{t} (test {i})" for i in range(2) for t in FAR + HOME], org_id)
    m = noise.train(db, org_id)
    db.commit()
    assert m is not None and m.card["holdout"]["n"] > 0 and m.card["labels"]["rules:noise"] >= 10
    far = db.scalar(select(Event).where(Event.title == "Texas ERCOT solar auction closes (test 0)"))
    home = db.scalar(select(Event).where(Event.title == "Belgium capacity market auction results (test 0)"))
    assert far.is_noise and far.noise_explanation["decision"] == "noise" and far.noise_score > home.noise_score
    assert not home.is_noise
    assert db.scalar(select(Event).where(Event.priority.in_(["P0", "P1"]), Event.is_noise.is_(True))) is None

    h = as_user("sophie.laurent")
    feed = client.get("/v1/events?days=30&limit=200", headers=h).json()
    assert feed["noise_hidden"] >= 10 and far.id not in {e["id"] for e in feed["items"]}
    only = client.get("/v1/events?days=30&limit=200&noise=only", headers=h).json()
    assert far.id in {e["id"] for e in only["items"]}

    # A person marks a hidden item relevant: it comes back at once and stays guarded.
    r = client.post(f"/v1/events/{far.id}/feedback", json={"label": "relevant"}, headers=h)
    assert r.status_code == 200 and r.json()["is_noise"] is False and "marked relevant" in r.json()["noise_explanation"]["decision"]
    assert far.id in {e["id"] for e in client.get("/v1/events?days=30&limit=200", headers=h).json()["items"]}
    # And marking it noise hides it again.
    assert client.post(f"/v1/events/{far.id}/feedback", json={"label": "noise"}, headers=h).json()["is_noise"] is True
    card = client.get("/v1/ml/noise", headers=h).json()
    assert card["trained"] and card["feedback_count"] >= 1 and card["card"]["labels"].get("feedback:noise") == 1
    assert client.post("/v1/ml/noise/train", headers=as_user("lukas.weber")).status_code == 403
    assert db.scalar(select(MlModel).where(MlModel.org_id == org_id)).version == noise.VERSION


def test_the_filter_reads_recent_events_only_and_keeps_old_decisions(db):
    from datetime import timedelta

    from sqlalchemy import inspect

    from app.core.clock import utcnow
    from app.ml import noise

    e = db.query(Event).filter(Event.superseded_by_id.is_(None), Event.first_published_at.is_not(None)).first()
    assert e.id in {x.id for x in noise._events(db, e.org_id)}
    before = e.first_published_at
    e.first_published_at = utcnow() - timedelta(days=noise.WINDOW_DAYS + 1)
    db.flush()
    try:
        assert e.id not in {x.id for x in noise._events(db, e.org_id)}
    finally:
        e.first_published_at = before
        db.commit()
    db.expunge_all()
    assert {"scoring", "implications"} <= inspect(noise._events(db, e.org_id)[0]).unloaded
