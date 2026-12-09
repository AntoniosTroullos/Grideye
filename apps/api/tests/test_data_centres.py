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
    assert dc.layer(db)["available"] is False
    assert dc.refresh(db, fetcher=lambda: PAYLOAD).status == "success"
    assert dc.refresh(db, fetcher=lambda: (_ for _ in ()).throw(TimeoutError("slow"))).status == "failed"
    assert not dc.due(db)
    r = client.get("/v1/reference/data-centres?country=be", headers=as_user("sophie.laurent"))
    assert r.status_code == 200
    body = r.json()
    assert body["available"] and len(body["features"]) == 2
    f = body["features"][0]["properties"]
    assert f["source"] == "OpenStreetMap" and f["data_origin"] == "public_reference" and "ODbL" in body["source"]["license"]


def test_fetch_falls_through_html_replies_and_says_why(monkeypatch):
    import httpx

    calls = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == "overpass-api.de":
            return httpx.Response(200, headers={"content-type": "text/html"}, text="<html><p>rate_limited</p></html>")
        return httpx.Response(200, json=PAYLOAD)

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    assert dc.fetch() == PAYLOAD
    assert calls == ["overpass-api.de", "overpass.kumi.systems"]

    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(
        lambda r: httpx.Response(429, headers={"content-type": "text/html"}, text="<h1>Too many requests</h1>")), **kw))
    try:
        dc.fetch()
        raise AssertionError("expected failure")
    except RuntimeError as e:
        assert "overpass-api.de: HTTP 429" in str(e) and "Too many requests" in str(e) and "private.coffee" in str(e)
