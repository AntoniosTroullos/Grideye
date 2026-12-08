"""Infrastructure Map: grid layers, proximity, physics screening and the AI grid tools."""

from __future__ import annotations

import json

import numpy as np

from app.infra import network


def test_engine_is_physically_consistent():
    net = network.network()
    assert len(net.bus_ids) > 1500 and net.m > 2000
    # Injecting at a bus and withdrawing at the same bus moves nothing; KCL holds at every bus for a transfer.
    b = net.nearest_bus(51.27, 4.30, 220)
    tp = net.transfer_ptdf(b, "area")
    inj = np.zeros(len(net.bus_ids))
    np.add.at(inj, net.f, tp)
    np.add.at(inj, net.t, -tp)
    k = net.idx[b]
    assert abs(inj[k] - 1.0) < 1e-6  # one MW leaves the injection bus
    assert abs(inj.sum()) < 1e-6  # and is withdrawn somewhere in the area


def test_connection_scenario_scales_linearly_and_reports_limits():
    a = network.connection_scenario(mw=200, lat=51.27, lon=4.30)
    b = network.connection_scenario(mw=400, lat=51.27, lon=4.30)
    assert a["inputs"]["country"] == "BE"
    assert a["lines"][0]["delta_mw"] * 2 == b["lines"][0]["delta_mw"] or abs(a["lines"][0]["delta_mw"] * 2 - b["lines"][0]["delta_mw"]) < 0.2
    r = a["results"]
    assert 0 < r["hosting_capacity_n1_mw"] <= r["hosting_capacity_n0_mw"]
    assert r["verdict"]["value"] in ("fits", "n1_risk", "exceeds") and r["verdict"]["reason"]
    assert a["engine"] == network.ENGINE and a["limitations"]
    big = network.connection_scenario(mw=4500, lat=51.27, lon=4.30)
    assert big["results"]["verdict"]["value"] != "fits"


def test_outage_redistribution():
    s = network.connection_scenario(mw=300, lat=51.27, lon=4.30)
    o = network.outage_scenario(s["lines"][0]["id"])
    assert o.get("radial") or (o["lines"] and abs(o["lines"][0]["share_pct"]) <= 100.5)


def test_infra_endpoints(client, as_user):
    h = as_user("pieter.claes")
    g = client.get("/v1/infra/grid", headers=h).json()
    assert g["lines"]["features"] and g["substations"]["features"] and g["source"]["license"] == "CC BY 4.0"
    s = client.get("/v1/infra/summary", headers=h).json()
    be = next(r for r in s["countries"] if r["country"] == "BE")
    assert be["total_circuit_km"] > 1000 and be["tso"] == "Elia"
    n = client.get("/v1/infra/nearby?lat=51.33&lon=3.20&radius_km=30", headers=h).json()
    assert n["substations"] and n["substations"][0]["distance_km"] <= 30
    sub = client.get("/v1/infra/substations?q=doel", headers=h).json()["substations"]
    assert sub and "Doel" in sub[0]["name"]
    r = client.post("/v1/infra/scenario/connection", json={"mw": 300, "bus_id": sub[0]["bus_id"]}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["results"]["hosting_capacity_n0_mw"] > 0
    rank = client.get("/v1/infra/hosting?country=BE", headers=h).json()
    assert rank["substations"] and rank["data_origin"] == "model"
    assert client.get("/v1/infra/grid").status_code == 401


def test_ai_answers_grid_question_with_engine(client, as_user):
    h = as_user("pieter.claes")
    conv = client.post("/v1/research/conversations", json={"title": "grid"}, headers=h).json()
    events = []
    with client.stream("POST", f"/v1/research/conversations/{conv['id']}/messages", json={"content": "Can we connect a 300 MW data centre near Antwerp?"}, headers=h) as r:
        for line in r.iter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:]))
    text = "".join(e.get("text", "") for e in events if e.get("type") == "delta")
    done = next(e for e in events if e.get("type") == "done")
    assert "Grid screening" in text and "Hosting capacity" in text, text
    assert "/infrastructure?" in text
    assert any(c["kind"] == "calculation" for c in done["citations"])


def test_research_memory_is_personal(client, as_user):
    h = as_user("pieter.claes")
    client.post("/v1/research/conversations", json={"title": "memory check"}, headers=h)
    m = client.get("/v1/research/memory", headers=h).json()
    assert m["profile"]["name"] and m["prompts"]
    assert any(t["title"] == "memory check" for t in m["recent_topics"])
    assert client.get("/v1/research/memory").status_code == 401


def test_elia_group_assets_are_tagged():
    from app.infra.service import grid_geojson
    g = grid_geojson()
    ops = {f["properties"]["operator"] for f in g["substations"]["features"]}
    assert {"Elia", "50Hertz", None} <= ops
    doel = [f for f in g["substations"]["features"] if f["properties"]["name"] == "Doel"]
    assert doel and all(f["properties"]["operator"] == "Elia" for f in doel)
    assert any(f["properties"]["operator"] for f in g["tyndp"]["features"])


def test_load_allocation_sums_to_total_and_follows_population():
    from app.infra import load_allocation as la

    loads, summ = la.allocate({"BE": 10000.0, "DE": 60000.0})
    for cc, total in (("BE", 10000.0), ("DE", 60000.0)):
        got = sum(mw for b, mw in loads.items() if b in la.shares(cc))
        assert abs(got - total) < 1e-6 and summ[cc]["method"] == la.VERSION
    be = la.table("BE", 10000.0)
    top = be["substations"][0]
    # Brussels' substation serves the most people in Belgium, so it gets the largest share, far above an equal split.
    assert top["share_pct"] > 3 * 100 / be["count"] and top["population_served"] > 500_000
    assert be["data_origin"] == "model" and be["definition"] and be["source"]["license"] == "CC BY 4.0"


def test_load_allocation_places_data_centres_first():
    from app.infra import load_allocation as la

    rows = [{"country": "BE", "lat": 50.47, "lon": 3.82, "mw": 100.0, "status": "existing", "name": "DC test"},
            {"country": "BE", "lat": 50.47, "lon": 3.82, "mw": None, "status": "existing"},
            {"country": "BE", "lat": 50.47, "lon": 3.82, "mw": 50.0, "status": "planned"}]
    pls = la.data_centre_loads(rows)
    assert len(pls) == 1 and pls[0]["mw"] == round(100 * la.DC_UTILISATION * la.DC_PUE, 1)
    without, _ = la.allocate({"BE": 10000.0})
    with_dc, summ = la.allocate({"BE": 10000.0}, pls)
    b = pls[0]["bus_id"]
    assert with_dc[b] > without[b] and summ["BE"]["point_load_mw"] == pls[0]["mw"]
    assert abs(sum(with_dc.values()) - 10000.0) < 1e-6


def test_load_endpoint(client, as_user):
    h = as_user("pieter.claes")
    r = client.get("/v1/infra/load?country=BE&total_mw=9000", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["version"] == "load-allocation-v1" and d["total_source"] == "given" and d["unit"].startswith("MW")
    assert abs(sum(s["estimated_mw"] for s in d["substations"]) - 9000) < 1
    assert client.get("/v1/infra/load?country=XX", headers=h).status_code == 404
