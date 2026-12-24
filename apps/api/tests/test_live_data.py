"""Market series, power-plant reference layer and the GDELT adapter (recorded payload shapes)."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.core.clock import utcnow
from app.core.db import get_sessionmaker
from app.core.models import MarketIngestRun, MarketObservation, MarketSeries, Source
from app.ingestion.adapters import parse_gdelt
from app.ingestion.pipeline import run_source
from app.market import elexon, grid, service
from app.market import energy_charts as ec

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


def cbpf_payload(country="BE"):
    # Energy-Charts cbpf: GW, positive = import into the queried country.
    names = {"BE": [("France", [0.9, 1.1]), ("Netherlands", [-0.5, -0.4]), ("Great Britain", [0.3, 0.2]), ("Luxembourg", [None, 0.1]), ("sum", [0.7, 1.0])],
             "NL": [("Belgium", [0.5, 0.4]), ("Germany", [1.2, 1.0])], "DE": [("Netherlands", [-1.2, -1.0]), ("France", [-0.6, -0.6]), ("Belgium", [0.0, 0.0])],
             "FR": [("Belgium", [-0.9, -1.1]), ("Germany", [0.6, 0.6])]}
    return {"unix_seconds": [H0, H0 + 3600], "countries": [{"name": n, "data": d} for n, d in names[country]]}


def fuelinst_payload():
    rows = []
    for minute in (0, 5, 30):
        t = (utcnow() - timedelta(hours=3)).replace(minute=minute, second=0, microsecond=0).isoformat().replace("+00:00", "Z")
        rows += [{"startTime": t, "fuelType": "CCGT", "generation": 9000}, {"startTime": t, "fuelType": "WIND", "generation": 8000},
                 {"startTime": t, "fuelType": "NUCLEAR", "generation": 4000}, {"startTime": t, "fuelType": "INTNEM", "generation": -900},
                 {"startTime": t, "fuelType": "INTFR", "generation": 1000}, {"startTime": t, "fuelType": "INTIFA2", "generation": 500},
                 {"startTime": t, "fuelType": "INTXYZ", "generation": 1}]
    return {"data": rows}


def elia_rows(ds, dim, fields, start, end=None):
    t0 = datetime.fromtimestamp(H0, tz=UTC)
    stamps = [(t0 + timedelta(minutes=15 * k)).isoformat() for k in range(4)]
    if ds == "ods210":  # regional dataset with a Belgium total: only the total counts
        return [{"datetime": ts, "region": r, "measured": v, "mostrecentforecast": v + 10, "dayaheadforecast": v + 20, "monitoredcapacity": 9000.0}
                for ts in stamps for r, v in (("Belgium", 100.0), ("Flanders", 60.0), ("Wallonia", 40.0))]
    if ds == "ods086":  # regional without a total: regions are summed
        return [{"datetime": ts, "region": r, "realtime": v, "mostrecentforecast": None, "dayaheadforecast": v, "monitoredcapacity": 1000.0}
                for ts in stamps for r, v in (("Federal", 1200.0), ("Flanders", 600.0))]
    if ds == "ods192":
        return [{"datetime": t0.isoformat(), "production": 150.0, "consumption": 160.0}]
    return [{"datetime": ts, **{f: 50.0 for f in fields}} for ts in stamps]


STUBS = {"fetch_flows": lambda c, s, e: cbpf_payload(c), "fetch_gb": lambda s, e: fuelinst_payload(), "fetch_elia": elia_rows}


def test_parse_cbpf_and_fuelinst():
    flows = ec.parse_cbpf("BE", cbpf_payload())
    keys = {s.key: s for s in flows.series}
    assert set(keys) == {"be.flow.fr", "be.flow.nl", "be.flow.gb", "be.flow.lu"} and "sum" in flows.skipped
    fr = [p.value for p in flows.points if p.series.key == "be.flow.fr"]
    assert fr == [900.0, 1100.0] and keys["be.flow.fr"].category == "flow" and keys["be.flow.fr"].group == "FR"
    assert len([p for p in flows.points if p.series.key == "be.flow.lu"]) == 1  # null is a gap, not zero

    gb = elexon.parse_fuelinst(fuelinst_payload())
    by = {p.series.key: p for p in gb.points}
    assert by["gb.flow.fr"].value == 1500 and by["gb.flow.be"].value == -900  # three French links summed, hourly mean
    assert by["gb.ccgt"].series.group == "gas" and by["gb.ccgt"].series.source == "elexon-bmrs" and by["gb.ccgt"].duration_minutes == 60
    assert gb.skipped == ["INTXYZ"]


def test_grid_live_carbon_and_flows(db):
    service.ingest(db, days=2, fetch_power=lambda c, s, e: power_payload(), fetch_price=lambda c, s, e: price_payload(), **STUBS)
    out = grid.live(db, 48)
    assert out["available"] and out["data_origin"] == "live" and out["version"] == "grid-carbon-v1"
    f = out["frames"][out["hours"].index(datetime.fromtimestamp(H0, tz=UTC).isoformat())]
    be = f["zones"]["BE"]
    # Production mix at H0: nuclear 3900, gas 1500, wind offshore 1200, solar 0 (battery charging and trade excluded).
    expected = (3900 * 12 + 1500 * 490 + 1200 * 12) / 6600
    assert be["ci_production"] == round(expected)
    assert be["low_carbon_pct"] == round(100 * 5100 / 6600, 1) and be["renewable_pct"] == round(100 * 1200 / 6600, 1)
    # One-step import adjustment: FR import 900 MW at FR intensity, GB import 300 at GB intensity, LU outside the map is unknown.
    assert be["flows"]["FR"] == 900 and be["imports_mw"] == 1200 and be["exports_mw"] == 500
    assert be["ci"] != be["ci_production"]
    gb = f["zones"]["GB"]
    assert gb["ci_production"] == round((9000 * 490 + 8000 * 11 + 4000 * 12) / 21000)
    # Link orientation: BE-FR a->b = FR's import from BE = -900 (i.e. 900 MW FR -> BE).
    assert f["flows"]["BE-FR"] == -900 and f["flows"]["BE-NL"] == 500 and f["flows"]["BE-GB"] == -900  # GB (Elexon) report wins over BE when both exist
    assert out["factors"]["oil"]["source"] == "assumption" and out["attribution"] and out["notes"]["GB"]
    # Elia's own figures ride along for Belgium and are compared with this method.
    tso = be["tso"]
    assert tso["solar.measured"] == 100.0 and tso["wind.measured"] == 1800.0 and tso["co2.consumption"] == 160.0
    assert db.get(MarketSeries, "be.elia.solar.measured").source == "elia-open-data"
    assert out["tso_check"] is None or out["tso_check"]["elia_avg"] == 160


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

    run = service.ingest(db, days=2, fetch_power=fp, fetch_price=lambda c, s, e: price_payload(), **STUBS)
    assert run.status == "success" and set(calls) == {"BE", "DE", "NL", "FR"}
    n = db.query(MarketObservation).count()
    service.ingest(db, days=2, fetch_power=fp, fetch_price=lambda c, s, e: price_payload(), **STUBS)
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

    run = service.ingest(db, days=1, fetch_power=boom, fetch_price=lambda c, s, e: price_payload(), **STUBS)
    assert run.status == "partial" and run.points > 0


def test_slow_endpoint_is_dropped_and_the_run_is_already_recorded(db, monkeypatch):
    monkeypatch.setattr(service, "FETCH_BUDGET", 0.3)
    release = threading.Event()
    seen = []

    def slow(country, start, end):
        with get_sessionmaker()() as other:  # what a refresh sees if this one is cut off now
            seen.append(other.scalar(select(func.count()).select_from(MarketIngestRun).where(MarketIngestRun.status == "running")))
        release.wait(5)
        return power_payload()

    try:
        run = service.ingest(db, days=1, fetch_power=slow, fetch_price=lambda c, s, e: price_payload(), **STUBS)
    finally:
        release.set()
    assert seen and min(seen) >= 1
    assert run.status == "partial" and run.points > 0
    assert any("TimeoutError" in d.get("error", "") for d in run.detail)


def test_market_api(client, as_user):
    h = as_user("lukas.weber")
    r = client.get("/v1/market/overview?country=DE", headers=h)
    assert r.status_code == 200 and r.json()["country"] == "DE"
    assert client.get("/v1/market/overview?country=XX", headers=h).status_code == 400
    assert client.post("/v1/market/ingest", headers=h).status_code == 403  # admins only
    g = client.get("/v1/grid/live?hours=24", headers=h)
    assert g.status_code == 200 and set(g.json()["zones"]) == {"BE", "NL", "DE", "FR", "GB"}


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
    {"url": "https://www.elpais.es/y", "title": "Red eléctrica", "seendate": "20261201T090000Z", "domain": "elpais.es", "language": "Spanish"},
    {"url": "", "title": "no url"},
]}


def test_gdelt_items_flow_through_the_pipeline(db):
    items = parse_gdelt(GDELT)
    # English plus Belgium's and Germany's languages are kept (risk-taxonomy-v1 reads them); others are dropped.
    assert [i.publisher for i in items] == ["example-energy-news.com", "another-outlet.de", "lemonde.fr"]
    assert [i.language for i in items] == ["en", "en", "fr"]
    assert items[0].published_at.hour == 8
    src = db.query(Source).filter(Source.key == "gdelt-grid-news").one()
    run = run_source(db, src, items=items[:2])
    assert run.status == "success" and run.new_documents == 2


def test_public_refresh_is_rate_limited(client, db, monkeypatch):
    from app.core.models import MarketIngestRun
    from app.market import feeds
    from app.reference import data_centres
    from app.risk import demo_forecast

    monkeypatch.setattr(feeds, "FEEDS", [])  # no network in tests
    monkeypatch.setattr(data_centres, "due", lambda db: False)
    monkeypatch.setattr(demo_forecast, "berlin_due", lambda db: False)
    monkeypatch.setattr(demo_forecast, "dresden_due", lambda db: False)
    db.add(MarketIngestRun(source="energy-charts", status="success"))
    for s in db.query(Source):
        s.last_fetched_at = utcnow()  # every source fetched just now: nothing is due
    db.commit()
    r = client.get("/v1/internal/refresh")
    assert r.status_code == 200 and r.json()["refreshed"] is False


ACER_FEED = """<?xml version="1.0" encoding="utf-8"?><rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>www.acer.europa.eu</title><link>https://www.acer.europa.eu/</link>
<item><title>ACER seeks feedback on its preliminary model for assessing electricity flexibility needs in the EU</title><link>https://www.acer.europa.eu/news/acer-seeks-feedback</link>
<description>Public consultation open until January.</description><pubDate>Wed, 10/21/2026 - 08:50</pubDate></item></channel></rss>"""


def test_acer_style_dates_parse_as_brussels_time():
    from app.ingestion.adapters import parse_feed

    [item] = parse_feed(ACER_FEED)
    assert item.published_at == datetime(2026, 10, 21, 6, 50, tzinfo=UTC)  # 08:50 CEST


def test_official_feeds_are_synced_as_primary_sources(db):
    from app.seed.seed import sync_reference

    sync_reference(db)
    src = db.query(Source).filter(Source.key == "acer-news").one()
    assert src.trust_tier == 1 and src.category == "regulator" and src.adapter == "rss" and "2011/833/EU" in src.terms_note
    before = db.query(Source).count()
    sync_reference(db)
    assert db.query(Source).count() == before


PRESS_HTML = """<html><body><nav><a href="/en/press">Press</a><a href="/en/about">About Elia Group and its subsidiaries in Europe</a></nav>
<div class="item"><span>26 March 2025</span><a href="/nl/pers/2025/03/20250326_pressrelease_1">Elia Group publishes its annual report on grid investments</a></div>
<div class="item"><span>02.07.2025</span><a href="https://www.eliagroup.eu/en/news/press-releases/2025/07/innovation-alliance">Elia Group launches the Grid Innovation Alliance with peer TSOs</a></div>
<a href="https://twitter.com/eliagroup/status/12345">Follow Elia Group on social media for all the latest updates</a>
<a href="/en/press/short">Too short</a></body></html>"""


def test_press_page_headlines_are_same_site_and_dated():
    from app.ingestion.adapters import parse_press_page

    items = parse_press_page(PRESS_HTML, "https://www.eliagroup.eu/en/press")
    assert [i.title for i in items] == ["Elia Group publishes its annual report on grid investments", "Elia Group launches the Grid Innovation Alliance with peer TSOs"]
    assert items[0].published_at == datetime(2025, 3, 26, tzinfo=UTC) and items[1].published_at == datetime(2025, 7, 2, tzinfo=UTC)


def test_elia_regional_levels_are_not_double_counted_and_future_measurements_dropped():
    from app.market import elia

    now = datetime(2026, 12, 1, 12, 30, tzinfo=UTC)
    rows = [{"datetime": t, "region": r, "measured": v, "mostrecentforecast": v}
            for t in ("2026-12-01T12:00:00+00:00", "2026-12-01T13:00:00+00:00")
            for r, v in (("Flanders", 2000.0), ("Wallonia", 1500.0), ("Brussels", 50.0), ("Antwerp", 800.0), ("Hainaut", 600.0))]
    for r in rows:
        if r["datetime"].startswith("2026-12-01T13"):
            r["measured"] = 0.0  # what the export returns for a not-yet-measured quarter
    parsed = elia.parse_dataset("ods210", "region", {"measured": ("solar.measured", "PV", "MW"), "mostrecentforecast": ("solar.forecast", "PV f", "MW")}, rows, now=now)
    by = {(p.series.key, p.observed_at.hour): p.value for p in parsed.points}
    assert by[("be.elia.solar.measured", 12)] == 3550.0  # regions only, provinces ignored
    assert ("be.elia.solar.measured", 13) not in by and by[("be.elia.solar.forecast", 13)] == 3550.0


def test_gdelt_queries_quote_dashed_terms():
    import re

    from app.seed.seed import GDELT_SOURCES

    for _key, _name, query in GDELT_SOURCES:
        unquoted = re.sub(r'"[^"]*"', "", query)
        assert not re.search(r"\w-\w", unquoted), f"GDELT rejects unquoted dashes: {query}"
