"""Daily threat brief (threat-brief-v2): sections, severity 0-3, labels, distance from Elia HQ, quiet sections."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.clock import utcnow
from app.core.models import Event, Organization
from app.risk import threat_brief as tb


def _event(db, title: str, status: str = "corroborated", hours_ago: int = 5, **kw) -> Event:
    org = db.scalar(select(Organization).order_by(Organization.id))
    e = Event(org_id=org.id, title=title, summary=kw.pop("summary", ""), event_type="general", status=status, priority="P2", data_origin="live",
              first_published_at=utcnow() - timedelta(hours=hours_ago), independent_source_count=2, document_count=3, **kw)
    db.add(e)
    db.commit()
    return e


def test_classify_sections_in_four_languages():
    assert tb.classify("Linksextremisten bekennen sich zu Brandanschlag auf Strommast")[0] == "far_left"
    assert tb.classify("Russian spy ship seen near North Sea subsea cables")[0] == "state_hybrid"
    assert tb.classify("Drones spotted over Doel nuclear plant")[0] == "state_hybrid"
    assert tb.classify("Mayors file appeal against Ventilus line")[0] == "projects"
    assert tb.classify("Nouveau centre de données près de Mons")[0] == "projects"
    assert tb.classify("Airspace over Israel closed, flights to Tel Aviv cancelled")[0] == "travel"
    assert tb.classify("NAVO verhoogt paraatheid na raketaanval in Oekraïne")[0] == "geopolitics"
    assert tb.classify("Elia publishes quarterly results")[0] is None
    assert tb.classify("How AI turns utility-scale solar drone imagery into field action")[0] is None
    assert tb.classify("Alberta outlook leans on gas as data centers drive demand", "CA")[0] is None
    assert tb.classify("Microsoft plans data centre in Antwerp")[0] == "projects"


def test_severity_scale_and_cap():
    lvl, why = tb.severity("far_left", "Arson on substation", "reported", 12.0, {"sabotage_physical": ["arson"]})
    assert lvl == 3 and any("energy infrastructure" in w for w in why)
    lvl, why = tb.severity("far_left", "Arson on substation", "unconfirmed", None, {})
    assert lvl == 2 and any("capped" in w for w in why)
    assert tb.severity("geopolitics", "NATO summit", "reported", None, {})[0] == 1


def test_brief_endpoint_stay_alert_with_km_and_quiet_sections(db, client, as_user):
    _event(db, "Brandanschlag auf Umspannwerk in Berlin-Adlershof: Linksextremisten bekennen sich", lat=52.43, lon=13.54, geo_precision="city", country="DE")
    _event(db, "Unverified post claims drones over Zeebrugge port", status="unverified")
    r = client.get("/v1/risk/threat-brief?hours=24", headers=as_user("pieter.claes"))
    assert r.status_code == 200
    b = r.json()
    assert b["version"] == "threat-brief-v2" and b["status"]["value"] == "stay_alert" and b["bottom_line"]
    far = next(s for s in b["sections"] if s["key"] == "far_left")
    hit = next(i for i in far["items"] if "Adlershof" in i["what_happened"]["headline"])
    assert hit["severity"] == 3 and hit["label"] == "reported" and hit["what_it_means"] and hit["what_to_do"]
    assert 600 < hit["km_from"]["elia-hq"] < 700 and hit["km_from"]["50hertz-hq"] < 30
    hyb = next(s for s in b["sections"] if s["key"] == "state_hybrid")
    assert all(i["severity"] <= 2 for i in hyb["items"] if i["label"] == "unconfirmed")
    assert any(s["quiet"] and s["quiet_text"] for s in b["sections"])
    assert "UNCONFIRMED" in b["text"] or "REPORTED" in b["text"]
    nl = client.get("/v1/risk/threat-brief?hours=24&lang=nl", headers=as_user("pieter.claes")).json()
    assert nl["status"]["label"] == "Blijf alert"


def test_regions_cover_belgium_and_50hertz_area_and_texts_are_translated(db, client, as_user):
    assert tb.region("Brandanschlag auf Strommast bei Leipzig", "DE", 51.34, 12.37) == "50HZ"
    assert tb.region("Blockade im Hamburger Hafen", None, None, None) == "50HZ"
    assert tb.region("Stroomstoring na sabotage in Gent", None, None, None) == "BE"
    assert tb.region("Sabotage in München", "DE", 48.14, 11.58) == "OTHER"
    _event(db, "Brandanschlag auf Umspannwerk bei Rostock: Linksextremisten bekennen sich", lat=54.09, lon=12.13, geo_precision="city", country="DE")
    h = as_user("pieter.claes")
    b = client.get("/v1/risk/threat-brief?hours=24&region=50HZ", headers=h).json()
    items = [i for s in b["sections"] for i in s["items"]]
    hit = next(i for i in items if "Rostock" in i["what_happened"]["headline"])
    assert hit["region"] == "50HZ" and all(i["region"] == "50HZ" for i in items)
    assert hit["nearest_site"]["name"].startswith("Bentwisch") and hit["severity"] == 3
    nl = client.get("/v1/risk/threat-brief?hours=24&lang=nl&region=50HZ", headers=h).json()
    nl_hit = next(i for s in nl["sections"] for i in s["items"] if i["event_id"] == hit["event_id"])
    assert "Dichtstbijzijnde site van Elia Group" in nl_hit["what_it_means"] and nl_hit["what_to_do"].startswith("Corporate Security: controleer")
    assert "onafhankelijke uitgever" in nl_hit["evidence_note"]
    fr = client.get("/v1/risk/threat-brief?hours=24&lang=fr&region=50HZ", headers=h).json()
    assert "Site d'Elia Group le plus proche" in next(i for s in fr["sections"] for i in s["items"] if i["event_id"] == hit["event_id"])["what_it_means"]
