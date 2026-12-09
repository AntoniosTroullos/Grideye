"""Scenario library (scenario-library-v1), surrogate-v1, event-type-v1 and the reference data (workstream C).

The PyPSA solve itself is tested in apps/sim; here solved results come from a known synthetic function so the
surrogate's training, range checks and the endpoints can be checked exactly. Nothing synthetic is stored outside
the test database.
"""

from __future__ import annotations

import numpy as np
import pytest

from app.core.models import ScenarioLibraryEntry, ScenarioLibraryRun
from app.reference import land, presets_2030, unit_costs
from app.scenarios import classify, library, surrogate
from app.scenarios.spec import spec_hash, validate_spec

AVG = {"BE": 10000.0, "NL": 13000.0, "DE": 60000.0, "FR": 55000.0}


def _truth(f: dict) -> dict:
    """A smooth, known response to the features (stand-in for PyPSA in tests)."""
    be = 0.4 * (f["co2_eur_t"] - 75) + 30 * (f["gas_factor"] - 1) + 1.5 * f["load_BE_pct"] + 20 * (1 - f["link_BE-NL"]) + 25 * (1 - f["nuclear_BE"])
    return {"price_change_BE": be, "price_change_NL": 0.8 * be, "price_change_DE": 0.6 * be, "price_change_FR": 0.3 * be,
            "curtailment_mwh": 500 * (f["solar_factor"] - 1), "unserved_mwh": 0.0, "co2_t": 1000 * (f["load_BE_pct"] - 0.05 * (f["co2_eur_t"] - 75)),
            "system_cost_eur": 1e6 * be}


def test_features_from_changes_map_every_zonal_change_type():
    fleet = {"BE": {"D4": 3000.0, "T3": 1000.0}}
    ch = [{"type": "link_capacity", "link": "BE-NL", "factor": 0.0}, {"type": "zone_load_add", "zone": "BE", "mw": 1000}, {"type": "co2_price", "eur_t": 130},
          {"type": "fuel_cost", "fuel": "gas", "factor": 1.5}, {"type": "renewables", "groups": ["wind_onshore", "wind_offshore"], "factor": 0.3, "source": "conditions"},
          {"type": "plant_outage", "plant_ids": ["D4"]}, {"type": "link_capacity", "link": "DE-NL", "factor": 0.7}]
    f = surrogate.features_from_changes(ch, AVG, fleet)
    assert f["link_BE-NL"] == 0 and f["load_BE_pct"] == 10.0 and f["co2_eur_t"] == 130 and f["gas_factor"] == 1.5
    assert f["wind_factor"] == 0.3 and f["nuclear_BE"] == 0.25 and f["link_other"] == 0.7 and f["solar_factor"] == 1.0
    with pytest.raises(surrogate.Unsupported):
        surrogate.features_from_changes([{"type": "plant_outage", "plant_ids": ["GAS1"]}], AVG, fleet)


def test_surrogate_learns_a_known_response_and_refuses_out_of_range():
    rng = np.random.default_rng(0)
    rows = []
    for _ in range(150):
        f = {k: v[0] for k, v in surrogate.FEATURES.items()}
        f |= {"co2_eur_t": float(rng.uniform(40, 250)), "gas_factor": float(rng.uniform(0.6, 2.5)), "load_BE_pct": float(rng.uniform(0, 30)),
              "link_BE-NL": float(rng.choice([0.0, 0.5, 1.0])), "nuclear_BE": float(rng.choice([0.25, 1.0])), "solar_factor": float(rng.uniform(1, 3))}
        rows.append((f, _truth(f)))
    model, card = surrogate.train(rows)
    h = card["holdout"]["price_change_BE"]
    assert card["samples"] == 150 and h["skill"] > 0.6 and h["mae"] < h["naive_mae"]
    f = rows[0][0] | {"co2_eur_t": 130.0, "gas_factor": 1.0, "load_BE_pct": 10.0, "link_BE-NL": 1.0, "nuclear_BE": 1.0, "solar_factor": 1.5}
    est = surrogate.estimate(model, card, f, 168)
    assert est["in_range"] and est["badge"] == "estimate"
    assert abs(est["outputs"]["price_change_eur_mwh"]["BE"] - _truth(f)["price_change_BE"]) < 12
    day = surrogate.estimate(model, card, f, 24)
    assert abs(day["outputs"]["system_cost_eur"] - est["outputs"]["system_cost_eur"] / 7) < 2  # energy and cost scale with duration
    far = surrogate.estimate(model, card, f | {"co2_eur_t": 900.0}, 168)
    assert not far["in_range"] and far["outputs"] is None and "co2_eur_t" in far["reason"]


def test_classifier_reads_the_demo_headlines():
    assert classify.classify("Microsoft plans 3 data centres near Antwerp") == "large_load"
    assert classify.classify("Nemo Link interconnector tripped") == "outage"
    assert classify.classify("CO2 price hits 130 euros") == "price_policy"
    assert classify.classify("RvVb schorst vergunning Ventilus") == "project_delay"
    c = classify.card()
    assert c["cv_accuracy"] > c["chance"] * 2 and c["examples"] >= 70


def test_reference_data_carries_sources():
    c = unit_costs.line_cost(10, 380, 2)
    assert c["value"] == 10_500_000 and "ACER" in c["formula"] and c["inputs"]["assets_in_sample"] == 45
    assert unit_costs.line_per_km(220, 1)["median"] == 0.362
    assert presets_2030.preset("distributed_energy") is None and "not loaded" in presets_2030.UNAVAILABLE["distributed_energy"]
    nt = presets_2030.preset("national_trends")
    assert nt["kind"] == "national_targets_proxy" and nt["data"]["DE"]["solar_gw"]["value"] == 215.0
    assert presets_2030.demand_growth_pct("national_trends")["BE"]["pct"] == pytest.approx(33.8, abs=0.1)


def test_natura_geometry_inside_and_distance():
    square = {"geometry": {"rings": [[[4.0, 50.0], [4.1, 50.0], [4.1, 50.1], [4.0, 50.1], [4.0, 50.0]]]}, "attributes": {"SITECODE": "BE0000001", "SITENAME": "Test heath"}}
    inside = land.nearest_site(50.05, 4.05, [square])
    assert inside["inside"] and inside["site_code"] == "BE0000001" and inside["distance_km"] == 0
    out = land.nearest_site(50.05, 4.2, [square])
    assert not out["inside"] and 6.5 < out["distance_km"] < 7.5


def _solved_library(db) -> ScenarioLibraryRun:
    """Draft the real library (curated + samples), then fill results from the known response, as the sim job would."""
    run = library.draft(db, samples=60, events=False, runner="test")
    fleet = library.nuclear_fleet()
    for e in db.query(ScenarioLibraryEntry).filter_by(run_id=run.id):
        try:
            f = surrogate.features_from_changes(e.changes, AVG, fleet)
        except surrogate.Unsupported:
            e.status = "failed"
            continue
        e.status, e.result = "success", {"targets": _truth(f), "hours": 168}
    run.status, run.base = "solved", {"avg_load_mw": AVG}
    db.commit()
    return library.train(db, run)


@pytest.fixture()
def solved(db):
    run = _solved_library(db)
    yield run
    db.delete(run)  # other tests expect no trained library (the engine's rule fallback)
    db.commit()
    surrogate.clear_cache()


def test_library_draft_solve_train_and_endpoints(client, as_user, db, solved):
    run = solved
    assert run.status == "success" and run.surrogate_card["samples"] >= 40
    types = {e.type for e in db.query(ScenarioLibraryEntry).filter_by(run_id=run.id, origin="standard")}
    assert {"outage", "large_load", "price_policy"} <= types
    h = as_user("pieter.claes")

    std = next(s for s in library.standard_specs() if s["type"] == "price_policy")
    hit = client.post("/v1/scenario-library/predict", json={"spec": std}, headers=h).json()
    assert hit["badge"] == "precomputed" and hit["vs_base"]["avg_price"]["BE"] is not None and hit["data_origin"] == "model"
    assert library.lookup(db, spec_hash(validate_spec(std)))["entry_id"] == hit["entry_id"]

    new = {"type": "price_policy", "title": "CO2 at 140", "duration_hours": 24, "params": {"co2_eur_t": 140, "gas_price_factor": 1.1}}
    est = client.post("/v1/scenario-library/predict", json={"spec": new}, headers=h).json()
    assert est["badge"] == "estimate" and est["in_range"] and est["outputs"]["price_change_eur_mwh"]["BE"] > 0
    assert surrogate.predict(validate_spec(new), db)["version"] == "surrogate-v1"
    assert surrogate.predict(validate_spec(new | {"params": {"co2_eur_t": 900}}), db) is None

    lst = client.get("/v1/scenario-library?origin=standard", headers=h).json()
    assert lst["run"]["id"] == run.id and lst["entries"] and all("natura2000" in e["inputs_used"] for e in lst["entries"] if e["type"] == "large_load")
    card = client.get("/v1/scenario-library/surrogate", headers=h).json()
    assert card["trained"] and "price_change_BE" in card["holdout"]
    cls = client.post("/v1/scenario-library/classify", json={"text": "Hyperscaler asks for 500 MW connection"}, headers=h).json()
    assert cls["type"] == "large_load"
    assert client.post("/v1/scenario-library/predict", json={"spec": {"type": "outage"}}, headers=h).status_code == 422


def test_reference_endpoints(client, as_user):
    h = as_user("pieter.claes")
    layers = client.get("/v1/reference/layers", headers=h).json()["layers"]
    assert {ly["key"] for ly in layers} == {"natura2000", "corine", "nuts2", "gebco"} and all(ly["licence"] for ly in layers)
    assert client.get("/v1/reference/unit-costs", headers=h).json()["acer_2023"]
    assert client.get("/v1/reference/presets", headers=h).json()["unavailable"]
    fc = client.get("/v1/reference/forecasts?zone=NL", headers=h).json()
    assert fc["series"] == [] and "Belgian" in fc["reason"]
    assert client.get("/v1/reference/weather?zone=XX", headers=h).status_code == 400
