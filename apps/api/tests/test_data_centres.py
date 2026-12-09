"""Data-centre layer from OpenStreetMap (osm-data-centres-v1), on an Overpass-shaped payload."""

from __future__ import annotations

from app.core.models import MarketIngestRun
from app.reference import data_centres as dc

PAYLOAD = {"elements": [
    {"type": "node", "id": 10, "lat": 50.47, "lon": 3.87, "tags": {"telecom": "data_center", "name": "Google St. Ghislain", "operator": "Google", "addr:country": "BE"}},
    # The same site also mapped as a building outline (way with a centre): one row, not two.
    {"type": "way", "id": 11, "center": {"lat": 50.4702, "lon": 3.8701}, "tags": {"building": "data_center", "name": "Google St. Ghislain"}},
    {"type": "way", "id": 12, "center": {"lat": 50.85, "lon": 4.35}, "tags": {"construction:telecom": "data_center", "power:capacity": "24 MW", "addr:country": "be"}},
    {"type": "node", "id": 13, "lat": 52.3, "lon": 4.9, "tags": {"planned:telecom": "data_center", "name": "Planned DC"}},
    {"type": "relation", "id": 14, "tags": {"telecom": "data_center"}},  # no position: dropped
]}


def test_parse_attributes_country_status_and_dedupes():
    rows = dc.parse(PAYLOAD)
    assert [(r["id"], r["country"], r["status"]) for r in rows] == [("osm:node/10", "BE", "existing"), ("osm:way/12", "BE", "construction"), ("osm:node/13", None, "planned")]  # no addr:country: not guessed
    assert rows[1]["mw"] == 24.0 and rows[0]["mw"] is None  # MW only when mapped
    assert rows[0]["url"] == "https://www.openstreetmap.org/node/10"


def test_query_is_one_bounding_box():
    q = dc.query((50.0, 3.0, 51.0, 4.0))
    assert "area" not in q and q.count("(50.0,3.0,51.0,4.0)") == len(dc._KEYS) and "out center tags" in q


def test_refresh_endpoint_runs_only_when_due(client, db, monkeypatch):
    monkeypatch.setattr(dc, "due", lambda db: False)
    r = client.get("/v1/internal/data-centres")
    assert r.status_code == 200 and r.json()["refreshed"] is False


def test_refresh_keeps_last_good_snapshot_and_layer_reports_source(db, client, as_user):
    db.query(MarketIngestRun).filter(MarketIngestRun.source == dc.SOURCE).delete()
    db.commit()
    empty = dc.layer(db)
    assert empty["available"] is False and empty["fallback"] and empty["features"]  # curated fallback, never empty
    assert all(f["properties"]["source"].startswith("Curated") and f["properties"]["mw"] is None for f in empty["features"])
    assert dc.refresh(db, fetcher=lambda: PAYLOAD).status == "success"
    assert dc.refresh(db, fetcher=lambda: (_ for _ in ()).throw(TimeoutError("slow"))).status == "failed"
    assert not dc.due(db)
    r = client.get("/v1/reference/data-centres?country=be", headers=as_user("sophie.laurent"))
    assert r.status_code == 200
    body = r.json()
    assert body["available"] and len(body["features"]) == 2
    f = body["features"][0]["properties"]
    assert f["source"] == "OpenStreetMap" and f["data_origin"] == "public_reference" and "ODbL" in body["source"]["license"]


def test_fetch_error_names_each_instance(monkeypatch):
    import httpx

    def handler(request):
        if "overpass-api.de" in str(request.url):
            return httpx.Response(429, text="<html><body>Too Many Requests</body></html>", headers={"content-type": "text/html"})
        return httpx.Response(200, text="<?xml version='1.0'?><osm><remark>runtime error</remark></osm>", headers={"content-type": "application/osm3s+xml"})

    real = httpx.Client
    monkeypatch.setattr(dc.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    try:
        dc.fetch(endpoints=dc.ENDPOINTS[:2])
        raise AssertionError("expected an error")
    except RuntimeError as e:
        msg = str(e)
    assert "overpass-api.de: HTTP 429" in msg and "Too Many Requests" in msg and "overpass.kumi.systems: HTTP 200" in msg and "runtime error" in msg


def test_large_consumers_publish_no_invented_demand(client, as_user):
    r = client.get("/v1/reference/large-consumers", headers=as_user("sophie.laurent"))
    assert r.status_code == 200
    body = r.json()
    assert len(body["features"]) >= 10 and "not published" in body["definition"]
    for f in body["features"]:
        p = f["properties"]
        assert p["demand"] is None and p["location"].startswith("approximate") and p["url"].startswith("https://") and p["basis"]
        lon, lat = f["geometry"]["coordinates"]
        assert 49.4 < lat < 51.6 and 2.5 < lon < 6.5  # inside Belgium


def test_fetch_treats_remark_as_failure_and_respects_budget(monkeypatch):
    import httpx

    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"elements": [], "remark": "runtime error: Query timed out"})

    real = httpx.Client
    monkeypatch.setattr(dc.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    try:
        dc.fetch(budget=50, endpoints=dc.ENDPOINTS[:2])
        raise AssertionError("expected an error")
    except RuntimeError as e:
        assert "Overpass remark: runtime error" in str(e) and len(calls) == 2
    calls.clear()
    try:
        dc.fetch(budget=3, endpoints=dc.ENDPOINTS[:2])
    except RuntimeError as e:
        assert "skipped (time budget)" in str(e) and not calls


def test_error_text_keeps_the_overpass_error_line():
    html = ("<html><body><p>The data included in this document is from www.openstreetmap.org.</p>\n"
            "<p><strong style=\"color:#FF0000\">Error</strong>: runtime error: Query timed out in \"query\" at line 1 after 40 seconds.</p></body></html>")
    assert "Query timed out" in dc._error_text(html) and "openstreetmap.org" not in dc._error_text(html)


def test_cli_skips_when_fresh_and_reports_failure(monkeypatch, capsys):
    monkeypatch.setattr(dc, "due", lambda db: False)
    assert dc.main(["--if-due"]) == 0 and "fresh" in capsys.readouterr().out
    monkeypatch.setattr(dc, "fetch", lambda budget: (_ for _ in ()).throw(RuntimeError("mirror down")))
    assert dc.main([]) == 1 and "failed" in capsys.readouterr().out
