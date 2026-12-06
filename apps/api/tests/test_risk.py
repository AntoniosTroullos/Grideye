"""Security Risk Intelligence: risk taxonomy, project delay radar, threats near assets and the siting screen."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.clock import utcnow
from app.core.models import Event, Organization
from app.risk import taxonomy


def test_taxonomy_tags_multilingual_permit_and_security_items():
    nl = taxonomy.tag("Raad voor Vergunningsbetwistingen schorst vergunning hoogspanningsstation Gezelle: beschermde soorten onvoldoende onderzocht")
    assert {"permit_legal", "environment"} <= set(nl) and all(nl.values())
    assert taxonomy.permit_stage("De vergunning werd geschorst, de werken zijn stilgelegd") == "suspended"
    assert taxonomy.permit_stage("Drie gemeenten trekken samen in beroep tegen Ventilus") == "appeal_filed"
    assert taxonomy.permit_stage("Le permis a été octroyé par le ministre") == "permit_granted"
    de = taxonomy.tag("Brandanschlag auf Strommast: Polizei ermittelt wegen Sabotage")
    assert "sabotage_physical" in de
    assert "cyber_hybrid" in taxonomy.tag("Drones spotted over Doel nuclear plant")
    assert taxonomy.tag("Elia publishes quarterly results") == {}


def _event(db, title: str, status: str = "confirmed", days_ago: int = 3, **kw) -> Event:
    org = db.scalar(select(Organization).order_by(Organization.id))
    e = Event(org_id=org.id, title=title, summary=kw.pop("summary", ""), event_type="general", status=status, priority="P2", data_origin="live",
              first_published_at=utcnow() - timedelta(days=days_ago), independent_source_count=2, **kw)
    db.add(e)
    db.commit()
    return e


def test_radar_ranks_project_with_suspension_and_explains_it(db, client, as_user):
    _event(db, "Permit council suspends Ventilus permit for Gezelle substation over protected species; works halted")
    _event(db, "Mayors file appeal against Ventilus line", status="unverified", days_ago=20)
    r = client.get("/v1/risk/radar?days=90", headers=as_user("pieter.claes"))
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == "risk-radar-v1" and "not a probability" in body["definition"]
    v = next(p for p in body["projects"] if p["key"] == "ventilus")
    assert v["risk_index"]["value"] > 0 and v["risk_index"]["reason"]
    assert v["permit_stage"]["value"] == "suspended"
    assert all(s["reason"] and s["status"] for s in v["signals"])
    confirmed = next(s for s in v["signals"] if s["status"] == "confirmed")
    unverified = next(s for s in v["signals"] if s["status"] == "unverified")
    assert confirmed["weight"] > unverified["weight"]
    assert any(p["key"] == "suedostlink" and p["operator"].startswith("50Hertz") for p in body["projects"])


def test_threats_and_siting(db, client, as_user):
    _event(db, "Arson attack on power pylons near Bruges substation", lat=51.21, lon=3.22, geo_precision="city", country="BE")
    h = as_user("pieter.claes")
    t = client.get("/v1/risk/threats", headers=h).json()
    hit = next(x for x in t["threats"] if "Bruges" in x["title"])
    assert "sabotage_physical" in hit["security_categories"] and hit["near_substation"]["distance_km"] >= 0
    s = client.post("/v1/risk/siting", json={"route": [{"lat": 51.21, "lon": 3.22}, {"lat": 50.5, "lon": 5.5}]}, headers=h).json()
    assert s["version"] == "siting-v1" and s["points"][0]["score"]["value"] > s["points"][1]["score"]["value"] >= 0
    assert s["layers"]["natura2000"] == "not connected yet"


def test_reddit_keeps_community_not_user_and_social_never_corroborates(monkeypatch):
    from app.ingestion.adapters import RedditAdapter, parse_reddit
    from app.intel.scoring import EvidenceDoc, evidence

    payload = {"data": {"children": [
        {"data": {"title": "Protest tonight against the new high-voltage line", "permalink": "/r/belgium/comments/x/", "subreddit": "belgium", "author": "someone",
                  "created_utc": 1764950400, "selftext": "", "score": 12, "num_comments": 4}},
        {"data": {"title": "nsfw", "permalink": "/r/x/", "over_18": True}},
    ]}}
    items = parse_reddit(payload)
    assert len(items) == 1 and items[0].publisher == "r/belgium" and items[0].author is None and "someone" not in repr(items[0])
    log: list = []
    monkeypatch.setattr("app.ingestion.adapters.get_settings", lambda: type("S", (), {"reddit_client_id": None, "reddit_client_secret": None})())
    assert RedditAdapter("belgium|Elia").fetch(log) == [] and "Not connected" in log[0]["note"]

    social = [EvidenceDoc(publisher=f"r/{s}", trust_tier=4, category="social", is_independent=True, publisher_is_subject=False) for s in ("belgium", "brussels", "Flanders")]
    status, _, n, expl = evidence(social, ["assert"] * 3)
    assert status == "unverified" and n == 0 and "never corroborate" in expl["social"]["reason"]
