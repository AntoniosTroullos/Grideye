"""Market series, power-plant reference layer and the GDELT adapter (recorded payload shapes)."""

from __future__ import annotations

from datetime import timedelta

from app.core.clock import utcnow
from app.core.models import MarketObservation, MarketSeries, Source
from app.ingestion.adapters import parse_gdelt
from app.ingestion.pipeline import run_source
from app.market import energy_charts as ec
from app.market import service

H0 = int((utcnow() - timedelta(hours=3)).timestamp()) // 3600 * 3600


def power_payload():
    return {"unix_seconds": [H0, H0 + 3600],
            "production_types": [
                {"name": "Nuclear", "data": [3900.0, 3950.0]},
                {"name": "Fossil gas", "data": [1500.0, None]},
                {"name": "Wind offshore", "data": [1200.0, 1300.0]},
                {"name": "Solar", "data": [0.0, 400.0]},
                {"name": "Battery Consumption", "data": [-50.0, -40.0]},
                {"name": "Cross border electricity trading", "data": [800.0, 600.0]},
                {"name": "Load", "data": [8500.0, 8800.0]},
                {"name": "Renewable share of load", "data": [20.0, 21.0]},
            ]}


def price_payload():
    return {"license_info": "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from Bundesnetzagentur | SMARD.de", "unix_seconds": [H0, H0 + 900, H0 + 3600],
            "price": [80.0, None, 100.0], "unit": "EUR / MWh"}


def test_parse_skips_derived_and_null_and_classifies():
    parsed = ec.parse_public_power("BE", power_payload())
    keys = {s.key: s for s in parsed.series}
    assert "Renewable share of load" in parsed.skipped
    assert keys["be.nuclear"].group == "nuclear" and keys["be.battery_consumption"].category == "storage"
    assert keys["be.cross_border_electricity_trading"].category == "cross_border"
    assert not any(p.series.key == "be.fossil_gas" and p.observed_at.timestamp() == H0 + 3600 for p in parsed.points)
    price = ec.parse_price("BE", price_payload())
    assert len(price.points) == 2 and price.license_note.startswith("CC BY")


def test_ingest_is_idempotent_and_overview_has_defined_kpis(db):
    calls = []

    def fp(country, start, end):
        calls.append(country)
        return power_payload()

    run = service.ingest(db, days=2, fetch_power=fp, fetch_price=lambda c, s, e: price_payload())
    assert run.status == "success" and set(calls) == {"BE", "DE"}
    n = db.query(MarketObservation).count()
    service.ingest(db, days=2, fetch_power=fp, fetch_price=lambda c, s, e: price_payload())
    assert db.query(MarketObservation).count() == n
    assert db.get(MarketSeries, "be.price.day_ahead").license_note.startswith("CC BY")

    ov = service.overview(db, "BE")
    assert ov["available"] and ov["data_origin"] == "live" and not ov["stale"]
    for k in ("avg_price", "avg_load", "renewable_share", "net_imports"):
        assert ov["kpis"][k]["unit"] and ov["kpis"][k]["definition"]
    assert ov["kpis"]["avg_price"]["value"] == 90.0
    assert "nuclear" in ov["groups"] and ov["license_notes"]


def test_failed_endpoint_does_not_lose_the_others(db):
    def boom(country, start, end):
        raise RuntimeError("upstream down")

    run = service.ingest(db, days=1, fetch_power=boom, fetch_price=lambda c, s, e: price_payload())
    assert run.status == "partial" and run.points > 0


def test_market_api(client, as_user):
    h = as_user("lukas.weber")
    r = client.get("/v1/market/overview?country=DE", headers=h)
    assert r.status_code == 200 and r.json()["country"] == "DE"
    assert client.get("/v1/market/overview?country=XX", headers=h).status_code == 400
    assert client.post("/v1/market/ingest", headers=h).status_code == 403  # admins only


def test_power_plants_link_owners_to_companies(client, as_user):
    r = client.get("/v1/reference/power-plants?country=DE,BE&min_mw=100", headers=as_user("pieter.claes"))
    assert r.status_code == 200
    body = r.json()
    assert body["license"] == "CC BY 4.0" and body["features"]
    assert {f["properties"]["country"] for f in body["features"]} <= {"DE", "BE"}
    linked = {f["properties"]["company"] for f in body["features"] if f["properties"]["company_id"]}
    assert "RWE" in linked


GDELT = {"articles": [
    {"url": "https://www.example-energy-news.com/a1", "title": "TenneT awards HVDC cable contract for North Sea grid link", "seendate": "20261201T080000Z", "domain": "example-energy-news.com", "language": "English", "sourcecountry": "Netherlands"},
    {"url": "https://www.another-outlet.de/b2", "title": "TenneT awards HVDC cable contract for North Sea link", "seendate": "20261201T090000Z", "domain": "another-outlet.de", "language": "English", "sourcecountry": "Germany"},
    {"url": "https://www.lemonde.fr/x", "title": "Réseau électrique", "seendate": "20261201T090000Z", "domain": "lemonde.fr", "language": "French"},
    {"url": "", "title": "no url"},
]}


def test_gdelt_items_flow_through_the_pipeline(db):
    items = parse_gdelt(GDELT)
    assert [i.publisher for i in items] == ["example-energy-news.com", "another-outlet.de"]
    assert items[0].published_at.hour == 8
    src = db.query(Source).filter(Source.key == "gdelt-grid-news").one()
    run = run_source(db, src, items=items)
    assert run.status == "success" and run.new_documents == 2


def test_public_refresh_is_rate_limited(client, db, monkeypatch):
    from app.core.models import MarketIngestRun

    db.add(MarketIngestRun(source="energy-charts", status="success"))
    db.commit()
    r = client.get("/v1/internal/refresh")
    assert r.status_code == 200 and r.json()["refreshed"] is False
