"""Signal quality (signal-quality-v1): title cleanup, topic and section-page gates, synthetic hiding,
duplicate merging, risk event types and source reliability."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace as NS

from sqlalchemy import select

from app.core.clock import utcnow
from app.core.models import Event, Source, SourceDocument
from app.intel import classify as C
from app.intel import quality as Q
from app.ml import noise


def test_clean_title_strips_newsroom_clutter_and_keeps_the_date():
    t, d = Q.clean_title("Energy Explained Winter Outlook: Complacency isn't an option 8 Oct 2025 - 4 minute read Whilst the Winter...")
    assert t == "Winter Outlook: Complacency isn't an option" and d == "8 Oct 2025"
    assert Q.clean_title("Elia awards HVDC contract")[0] == "Elia awards HVDC contract"


def test_topic_and_section_gates():
    assert Q.on_topic("Elia awards 2 GW HVDC contract") and Q.on_topic("Nieuwe hoogspanningslijn in West-Vlaanderen")
    assert not Q.on_topic("Four killed at Kyiv mall in third straight daytime raid")
    assert not Q.on_topic("PM Modi pays tribute to Dr BR Ambedkar")
    assert not Q.on_topic("Community invited to vigil honoring Xavien D. Elias")  # 'Elias' is not Elia
    assert Q.is_section_page("System Operability Framework (SOF)") and Q.is_section_page("Regional Development Programmes")
    assert not Q.is_section_page("NESO publishes Summer Outlook") and not Q.is_section_page("Ventilus permit 2026")
    ev = NS(title="Four killed at Kyiv mall", summary="", data_origin="live")
    assert "off-topic" in Q.rule_gate(ev, {"tier": 3, "adapters": {"gdelt"}})
    assert Q.rule_gate(ev, {"tier": 2, "adapters": {"rss"}}) is None  # only aggregator-only items are topic-gated
    sec = NS(title="System Operability Framework (SOF)", summary="", data_origin="live")
    assert "section" in Q.rule_gate(sec, {"tier": 1, "adapters": {"press_page"}})
    syn = NS(title="Elia HVDC award", summary="", data_origin="synthetic")
    assert "synthetic" in Q.rule_gate(syn, None) and Q.rule_gate(syn, None, show_synthetic=True) is None


def test_risk_event_types():
    assert C.classify("Copper theft at Elia substation in Liège")[0] == "security_threat"
    assert C.classify("Raad van State schorst vergunning Ventilus")[0] == "permit_decision"
    assert C.classify("Storm Ciarán floods high-voltage site")[0] == "extreme_weather"
    assert C.classify("Study on the functioning of the Belgian wholesale electricity market")[0] == "publication"


def test_same_story_rules():
    ok, why = Q.same_story("Atlanta Renewvia Raises $3M to Power Rural Nigeria with Solar", "Renewvia Raises USD 3M to Power 32,000+ in Niger Delta with Solar", frozenset({"raises", "power"}))
    assert ok and "renewvia" in why
    assert not Q.same_story("Tender: Germany – Transformers – Kontrakt Betonstationen", "Tender: Germany – Transformers – Rahmenvertrag Lieferung Transformator")[0]
    assert Q.same_story("Elia awards Ventilus cable contract to Nexans", "Elia awards Ventilus cable contract to Nexans SA")[0]


def _story(db, org_id, src, title, status, when):
    e = Event(org_id=org_id, title=title, summary="", event_type="contract_award", status=status, priority="P2", relevance=40, data_origin="live",
              first_published_at=when, occurred_at=when)
    db.add(e)
    db.flush()
    db.add(SourceDocument(org_id=org_id, source_id=src.id, event_id=e.id, url=f"https://x.test/{e.id}", canonical_url=f"https://x.test/{e.id}", title=title,
                          publisher=src.publisher, published_at=when, content_hash=f"h{e.id}", shingles=[], trust_tier=src.trust_tier, category=src.category))
    db.flush()
    return e


def test_merge_duplicates_moves_documents_to_the_stronger_event(db):
    src = db.scalar(select(Source).where(Source.data_origin == "live", Source.adapter == "rss").limit(1))
    now = utcnow()
    a = _story(db, src.org_id, src, "Quality test: Elia awards Ventilus cable contract to Nexans", "unverified", now - timedelta(days=1))
    b = _story(db, src.org_id, src, "Quality test: Elia awards Ventilus cable contract to Nexans SA", "confirmed", now)
    merged = Q.merge_duplicates(db, src.org_id)
    assert {"kept": b.id, "merged": a.id} == {k: v for k, v in next(m for m in merged if m["merged"] == a.id).items() if k != "reason"}
    db.refresh(a)
    assert a.superseded_by_id == b.id and a.status == "superseded" and a.is_noise
    assert db.scalar(select(SourceDocument.event_id).where(SourceDocument.url == f"https://x.test/{a.id}")) == b.id


def test_synthetic_hidden_unless_enabled(db, monkeypatch):
    from app.core.settings import get_settings

    org_id = db.scalar(select(Event.org_id).limit(1))
    monkeypatch.setattr(get_settings(), "show_synthetic_events", False)
    noise.score(db, org_id)
    syn = db.scalars(select(Event).where(Event.data_origin == "synthetic", Event.superseded_by_id.is_(None))).all()
    assert syn and all(e.is_noise and "synthetic" in e.noise_explanation["decision"] for e in syn)
    monkeypatch.setattr(get_settings(), "show_synthetic_events", True)
    noise.score(db, org_id)


def test_source_reliability_grades(db, client, as_user):
    r = client.get("/v1/sources/reliability", headers=as_user("sophie.laurent")).json()
    assert r["version"] == Q.VERSION and r["sources"]
    for s in r["sources"]:
        assert 0 <= s["score"] <= 100 and set(s["parts"]) == {"tier", "uptime", "signal", "corroboration"}
        if s["data_origin"] == "synthetic":
            assert s["grade"] == "demo"
    listed = client.get("/v1/sources", headers=as_user("sophie.laurent")).json()
    assert all("grade" in s["reliability"] for s in listed)
