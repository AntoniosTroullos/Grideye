"""Event-driven scenario engine (scenario-spec-v2): drafting, running, costs, follow-ups, history and sharing."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.scenarios import costs, drafter, engine, zonal
from app.scenarios import spec as S


def test_spec_rejects_bad_drafts_and_hashes_inputs_only():
    with pytest.raises(ValidationError):
        S.validate_spec({"type": "outage", "title": "x", "params": {"disruption": "meteor"}})
    with pytest.raises(ValidationError):
        S.validate_spec({"type": "large_load", "title": "x", "params": {"sites": []}})
    a = S.validate_spec({"type": "price_policy", "title": "A", "why": {"co2_eur_t": "text"}, "params": {"co2_eur_t": 130}})
    b = S.validate_spec({"type": "price_policy", "title": "B", "params": {"co2_eur_t": 130}})
    assert S.spec_hash(a) == S.spec_hash(b)
    assert set(S.json_schema()["$defs"]) >= {"OutageSpec", "LargeLoadSpec", "PricePolicySpec"}


def test_rules_draft_three_data_centre_scenarios_in_france_and_germany():
    r = drafter.propose(None, 1, text="Simulate the load if 5 new datacenters are built in France and Germany")
    assert r["drafted_by"] == "rules" and r["classified_as"] == "large_load" and len(r["proposals"]) == 3
    sites = r["proposals"][0]["spec"]["params"]["sites"]
    assert len(sites) == 5 and {s["country"] for s in sites} == {"FR", "DE"}
    assert all(p["source"] for p in r["proposals"][0]["params"] if p["key"] == "site")


def test_large_load_runs_dc_flow_and_maps_to_zonal_load():
    sp = S.validate_spec({"type": "large_load", "title": "2 GW in Belgium",
                          "params": {"sites": [{"name": "A", "lat": 51.2, "lon": 4.4, "country": "BE", "mw": 1000}, {"name": "B", "lat": 50.9, "lon": 4.4, "country": "BE", "mw": 1000}]}})
    r = engine.run(sp)
    assert r["engines"][0] == "dcflow-gridkit-v1" and r["outputs"]["overloaded_lines"]["value"] is not None
    assert r["outputs"]["elia_cost_eur"]["unit"] == "EUR" and r["outputs"]["elia_cost_eur"]["definition"]
    changes, note = zonal.to_changes(sp)
    assert changes == [{"type": "zone_load_add", "zone": "BE", "mw": 1800.0}] and "load factor" in note


def test_price_shock_uses_stated_rule_without_surrogate():
    r = engine.run(S.validate_spec({"type": "price_policy", "title": "CO2 130", "params": {"co2_eur_t": 130}}))
    pc = r["outputs"]["price_change_eur_mwh"]
    assert pc["engine"] == engine.RULE and pc["value"]["BE"] == round(55 * 0.37, 1) and "75" in pc["formula"]
    assert r["outputs"]["overloaded_lines"]["value"] is None and r["badge"] == "estimate"


def test_cost_engine_shows_formula_and_source_for_every_item():
    from app.infra.network import network

    a, b = list(network().buses)[:2]
    dc = {"impact": {"new_overloads": [{"risk_mw": 1200.0, "risk_loading_pct": 120.0, "from_bus": a, "to_bus": b, "kv": 380}]},
          "risk": {"value_of_lost_load": [{"country": "BE", "unserved_mwh": 10, "voll_eur_mwh": 16033, "eur": 160330, "source": "s", "url": "u"}]}}
    c = costs.compute(dc, 10)
    red = c["breakdown"][0]
    assert red["item"] == "Redispatch" and red["value"] == round(200 * 10 * costs.REDISPATCH_EUR_MWH) and red["source"]
    assert c["elia_cost_eur"] == red["value"] + 160330
    assert all(i.get("source") and i.get("formula") for i in c["breakdown"])
    assert costs.compute({"impact": {"new_overloads": [{"risk_mw": 1200.0, "risk_loading_pct": 120.0, "from_bus": -1, "to_bus": -2, "kv": 380}]}}, 10)
    assert round(costs.annuity(1e9)) == round(1e9 * 0.072 / (1 - 1.072 ** -40))


def test_followup_rules_change_only_what_was_asked():
    sp = S.validate_spec({"type": "price_policy", "title": "CO2 at 80 EUR/t", "params": {"co2_eur_t": 80}})
    new, by = drafter.followup(sp, "what about 200 €/t for 2 weeks?")
    assert by == "rules" and new.params.co2_eur_t == 200 and new.duration_hours == 336
    with pytest.raises(ValueError):
        drafter.followup(sp, "hmm")


def test_api_propose_run_followup_history_and_share(client, as_user):
    h = as_user("lukas.weber")
    r = client.post("/v1/scenarios/propose", json={"text": "3 new data centres in Belgium, 200 MW each"}, headers=h)
    assert r.status_code == 200, r.text
    prop = r.json()["proposals"][0]
    run = client.post("/v1/scenarios/run", json={"spec": prop["spec"], "drafted_by": "rules"}, headers=h)
    assert run.status_code == 200, run.text
    card = run.json()
    assert card["id"] and card["badge"] == "estimate" and set(S.OUTPUTS) <= set(card["outputs"])
    fu = client.post(f"/v1/scenarios/{card['id']}/followup", json={"message": "make it 5 data centres"}, headers=h)
    assert fu.status_code == 200, fu.text
    assert fu.json()["parent_id"] == card["id"] and len(fu.json()["spec"]["params"]["sites"]) == 5
    hist = client.get("/v1/scenarios/history", headers=h).json()
    assert [x["id"] for x in hist[:2]] == [fu.json()["id"], card["id"]]
    other = as_user("pieter.claes")
    assert client.get(f"/v1/scenarios/{card['id']}", headers=other).status_code == 404
    assert client.post(f"/v1/scenarios/{card['id']}/share", json={"shared": True}, headers=h).status_code == 200
    bad = client.post("/v1/scenarios/run", json={"spec": {"type": "outage", "title": "x", "params": {"disruption": "meteor"}}}, headers=h)
    assert bad.status_code == 422


def test_api_confirm_queues_pypsa_request(client, as_user, db):
    from app.core.models import SimRequest

    h = as_user("lukas.weber")
    card = client.post("/v1/scenarios/run", json={"spec": {"type": "price_policy", "title": "CO2 200", "params": {"co2_eur_t": 200}}}, headers=h).json()
    c = client.post(f"/v1/scenarios/{card['id']}/confirm", json={}, headers=h)
    assert c.status_code == 200, c.text
    req = db.get(SimRequest, c.json()["pypsa_request_id"])
    assert req.status == "queued" and req.changes == [{"type": "co2_price", "eur_t": 200.0}]


def test_rule_drafter_reads_count_place_year_and_prices():
    from app.scenarios import drafter as D
    from app.scenarios import spec as S

    dc = D._rules("Three 300 MW data centres connect near Antwerp in 2028", None, None)[0]
    assert len(dc["params"]["sites"]) == 3 and dc["params"]["sites"][0]["mw"] == 300
    assert dc["params"]["online_year"] == 2028 and "Antwerp" in dc["title"]
    assert all("near near" not in s["name"] for s in dc["params"]["sites"])
    pp = D._rules("CO2 price rises to €130/t and gas costs 1.5x today", None, None)[0]["params"]
    assert pp["co2_eur_t"] == 130 and pp["gas_price_factor"] == 1.5
    sp = S.validate_spec(D._rules("CO2 price rises to €130/t", None, None)[0])
    assert D._followup_rules(sp, "what if CO2 goes to 200?")["params"]["co2_eur_t"] == 200
    assert all(r["source"] for r in D._card(sp)["params"])


def test_zonal_changes_carry_conditions_once():
    from app.scenarios import zonal

    sp = S.validate_spec({"type": "price_policy", "title": "t", "conditions": "low_wind", "params": {"co2_eur_t": 130}})
    ch, _ = zonal.to_changes(sp)
    assert [c for c in ch if c.get("source") == "conditions"] == zonal.CONDITION_CHANGES["low_wind"]
    sp = S.validate_spec({"type": "winter_stress", "title": "t", "conditions": "high_demand", "params": {}})
    ch, _ = zonal.to_changes(sp)
    assert sum(1 for c in ch if c["type"] == "load") == 1 and all(c.get("source") == "conditions" for c in ch if c["type"] in ("load", "renewables"))


def test_price_shock_costs_grid_loss_purchases_per_year():
    from app.scenarios import engine

    r = engine.run(S.validate_spec({"type": "price_policy", "title": "t", "params": {"co2_eur_t": 130}}))
    ec = r["outputs"]["elia_cost_eur"]
    assert ec["period_hours"] == 8760 and ec["value"] > 0
    loss = next(i for i in ec["breakdown"] if i["item"].startswith("Grid-loss"))
    assert loss["source"] and loss["url"] and loss["value"] == round(r["outputs"]["price_change_eur_mwh"]["value"]["BE"] * costs.LOSSES_MWH_YEAR)


def test_zeebrugge_substation_outage_cuts_offshore_wind_in_the_zonal_model():
    from app.infra.network import network
    from app.scenarios import zonal

    zee = next(k for k, v in network().buses.items() if v["name"] == "Zeebrugge" and v["kv"] == 380 and abs(v["lat"] - 51.3306) < 0.01)
    sp = S.validate_spec({"type": "outage", "title": "t", "params": {"disruption": "substation_outage", "bus_id": zee}})
    ch, note = zonal.to_changes(sp)
    assert any(c["type"] == "renewables" and c["groups"] == ["wind_offshore"] and c["zones"] == ["BE"] and c["factor"] < 1 for c in ch), note
    assert drafter._gas("co2 at 200 eur/t and gas x1.5") == 1.5
