"""Strategy profile (competitors, partners, M&A segments) and the idempotent reference sync used on bootstrap."""

from __future__ import annotations

from sqlalchemy import delete, func, select

from app.core.models import Company, CompanyRelationship, Source
from app.seed.seed import sync_reference


def test_sync_reference_restores_missing_public_data_idempotently(db):
    db.execute(delete(Company).where(Company.name == "energyRe"))
    db.execute(delete(Source).where(Source.key == "gdelt-strategy"))
    db.commit()
    synthetic_before = db.scalar(select(func.count()).select_from(Company).where(Company.data_origin == "synthetic"))

    stats = sync_reference(db)
    db.commit()
    assert stats["companies_added"] == 1 and stats["sources_added"] == 1 and stats["relationships_added"] == 1
    e = db.scalar(select(Company).where(Company.name == "energyRe"))
    assert e.data_origin == "public_reference" and e.org_relationship == "partner"
    rel = db.scalar(select(CompanyRelationship).where(CompanyRelationship.to_company_id == e.id))
    assert rel.relation_type == "invests_in" and rel.data_origin == "user"

    again = sync_reference(db)
    db.commit()
    assert again == {"companies_added": 0, "companies_updated": 0, "sources_added": 0, "relationships_added": 0}
    assert db.scalar(select(func.count()).select_from(Company).where(Company.data_origin == "synthetic")) == synthetic_before


def test_competitors_carry_overlap_and_provenance(db):
    t = db.scalar(select(Company).where(Company.name == "National Grid"))
    assert t.org_relationship == "competitor" and "New York Bight" in t.description and "own assessment" in t.provenance


def test_strategy_profile_api(client, as_user):
    r = client.get("/v1/strategy/profile?days=365", headers=as_user("pieter.claes"))
    assert r.status_code == 200
    body = r.json()
    assert body["data_origin"] == "user" and [s["key"] for s in body["sections"]] == ["competitors", "partnerships", "m_and_a"]
    pillars = {p["key"]: p for s in body["sections"] for p in s["pillars"]}
    assert {c["name"] for c in pillars["co_investors"]["companies"]} == {"CPP Investments", "ATLAS Infrastructure", "BlackRock"}
    hits = pillars["subsea_interconnectors"]
    assert hits["match_count"] >= 1 and all(e["match_reasons"] for e in hits["events"])
