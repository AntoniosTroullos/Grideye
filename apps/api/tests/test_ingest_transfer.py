"""A new item is compared with the stored items inside the database: same result as the Python rules, without sending the rows."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import event as sa_event
from sqlalchemy import func, select

from app.core.clock import utcnow
from app.core.db import get_engine
from app.core.models import Event, MlModel, Source, SourceDocument
from app.ingestion import pipeline
from app.intel.text import content_hash, minhash, minhash_similarity
from app.ml import noise
from app.routers import admin

STORY = "Storm damage takes a high voltage line near Lille out of service and the operator expects repairs to last until Sunday evening"


@pytest.fixture()
def stories(db):
    source = db.scalar(select(Source).order_by(Source.id).limit(1))
    now = utcnow()
    texts = [STORY, STORY + " at the earliest", STORY.replace("Lille", "Ghent"), "An unrelated story about a solar auction in Portugal and its first results", "Élia: the storm in Lille"]
    docs = []
    for i, t in enumerate(texts):
        e = Event(org_id=source.org_id, title=t[:80], summary=t, event_type="grid_incident", country="FR", priority="P3", data_origin="live", first_published_at=now - timedelta(hours=9 - i))
        db.add(e)
        db.flush()
        d = SourceDocument(org_id=source.org_id, source_id=source.id, event_id=e.id, url=f"https://example.org/transfer/{i}", canonical_url=f"https://example.org/transfer/{i}", title=t[:80],
                           summary=t, content=t, publisher="Example", published_at=now - timedelta(hours=9 - i), content_hash=content_hash(t, str(i)), shingles=minhash(t))
        docs.append(d)
        db.add(d)
    db.flush()
    yield source.org_id, docs, now
    db.rollback()


def test_the_nearest_document_is_the_one_of_the_python_rule(db, stories):
    org_id, _, now = stories
    stored = db.execute(select(SourceDocument.id, SourceDocument.shingles).where(SourceDocument.org_id == org_id, SourceDocument.published_at >= now - timedelta(days=30))
                        .order_by(SourceDocument.published_at, SourceDocument.id).limit(1000)).all()
    for text in (STORY, STORY + " say reports", "A new text about nothing that is stored here at all today", "Portugal solar auction in Portugal and its first results"):
        sig = minhash(text)
        best, origin = 0.0, None
        for row in stored:
            if (sim := minhash_similarity(sig, row.shingles)) > best:
                best, origin = sim, row.id
        found = pipeline._nearest_document(db, org_id, sig, now)
        assert (found.similarity, found.id) == (pytest.approx(best), origin) if origin else found is None


def test_a_headline_finds_its_event(db, stories):
    org_id, docs, now = stories

    def match(title):
        return pipeline._match_event(db, org_id, "grid_incident", [], title, now, "FR")

    assert match("Storm damage takes a high voltage line near Lille out of service and the operator").id == docs[0].event_id
    assert match("ÉLIA: The Storm in Lille").id == docs[4].event_id
    assert match("Completely different headline words") is None and match("—") is None


def test_a_new_item_does_not_load_the_stored_items(db, stories):
    org_id, _, now = stories
    seen: list[tuple[str, int]] = []

    def record(conn, cursor, statement, *_):
        seen.append((statement, cursor.rowcount))

    sa_event.listen(get_engine(), "after_cursor_execute", record)
    try:
        pipeline._nearest_document(db, org_id, minhash(STORY), now)
        pipeline._match_event(db, org_id, "general", [], "Nothing that shares words", now, None)
    finally:
        sa_event.remove(get_engine(), "after_cursor_execute", record)
    assert [n for _, n in seen] == [1, 0]
    assert db.scalar(select(func.count()).select_from(SourceDocument).where(SourceDocument.org_id == org_id)) > 5


def test_the_full_pass_runs_twice_a_day(db):
    org_id = db.scalar(select(Event.org_id).limit(1))
    m = db.scalar(select(MlModel).where(MlModel.org_id == org_id, MlModel.key == noise.KEY))
    if m is None:
        assert admin._retrain_due(db, org_id)
        m = MlModel(org_id=org_id, key=noise.KEY, version=noise.VERSION, params={}, card={})
        db.add(m)
    m.trained_at = utcnow() - timedelta(hours=11)
    db.flush()
    assert not admin._retrain_due(db, org_id)
    m.trained_at = utcnow() - timedelta(hours=12)
    db.flush()
    assert admin._retrain_due(db, org_id)
    db.rollback()
