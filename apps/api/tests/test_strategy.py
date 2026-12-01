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


def test_simulation_endpoints(db, client, as_user):
    from app.core.models import SimRun, SimScenario

    r = SimRun(model_version="pypsa-zonal-v1", status="success", runner="test", inputs={"zones": {"BE": {"label": "Belgium"}}, "links": []})
    db.add(r)
    db.flush()
    s = SimScenario(run_id=r.id, key="base", title="Base case", kind="base", summary={"system_cost_meur": 1.0}, hourly={"t": ["2026-11-20T00:00:00Z"], "price": {"BE": [80.0]}})
    db.add(s)
    db.commit()
    h = as_user("marc.vermeulen")
    latest = client.get("/v1/sim/latest", headers=h).json()
    assert latest["run"]["id"] == r.id and latest["scenarios"][0]["key"] == "base" and "hourly" not in latest["scenarios"][0]
    one = client.get(f"/v1/sim/scenarios/{s.id}", headers=h).json()
    assert one["hourly"]["price"]["BE"] == [80.0] and one["data_origin"] == "model"
    assert client.get("/v1/sim/scenarios/999999", headers=h).status_code == 404
    assert client.get("/v1/sim/runs", headers=h).json()[0]["scenarios"] == 1
