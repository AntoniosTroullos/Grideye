"""Scenario builder: spec, rule drafts, run, costs, actions and the HTTP endpoints
(`scenario-spec-v3`, `scenario-drafter-v1`, `scenario-engine-v3`, `elia-cost-v3`, `actions-v2`).

Ported from the reference project's `tests/test_scenarios.py`, plus the GRIDEYE changes.
"""

from collections.abc import Mapping

import pytest
from pydantic import ValidationError

from engine.grid import zonal
from engine.grid.network import network
from engine.models import ILLUSTRATIVE_SCREENING_DEFAULT
from engine.scenario import builder, costs, drafter
from engine.scenario import run as scenario_run
from engine.scenario.context import EventContext, GridContext, TrackedProject
from engine.scenario.spec import spec_hash, validate_spec

PROJECTS = [
    TrackedProject(
        key="ventilus", name="Ventilus", kind="onshore_line", terms=["Ventilus"], lat=51.0, lon=3.1
    ),
    TrackedProject(
        key="suedostlink",
        name="SuedOstLink",
        kind="onshore_hvdc",
        terms=["SüdOstLink", "Südostlink"],
        lat=51.0,
        lon=12.1,
    ),
]


def _run(spec: Mapping[str, object], **kwargs: object) -> scenario_run.ScenarioRunResponse:
    return scenario_run.run(
        scenario_run.ScenarioRunRequest.model_validate({"spec": spec, **kwargs})
    )


def test_spec_rejects_bad_drafts_and_hashes_inputs_only() -> None:
    with pytest.raises(ValidationError):
        validate_spec({"type": "outage", "title": "x", "params": {"disruption": "meteor"}})
    with pytest.raises(ValidationError):
        validate_spec({"type": "large_load", "title": "x", "params": {"sites": []}})
    with pytest.raises(ValidationError):
        validate_spec({"type": "asset_economics", "title": "x", "params": {}})

    a = validate_spec(
        {
            "type": "price_policy",
            "title": "A",
            "event_id": "0b8f6f0e-0000-4000-8000-000000000001",
            "why": {"co2_eur_t": "text"},
            "params": {"co2_eur_t": 130},
        }
    )
    b = validate_spec({"type": "price_policy", "title": "B", "params": {"co2_eur_t": 130}})
    assert spec_hash(a) == spec_hash(b)
    assert spec_hash(a) != spec_hash(
        validate_spec({"type": "price_policy", "title": "A", "params": {"co2_eur_t": 131}})
    )


def test_rules_draft_five_data_centres_in_france_and_germany() -> None:
    result = drafter.propose(
        "Simulate the load if 5 new datacenters are built in France and Germany", None, []
    )

    assert result.drafted_by == "rules"
    assert result.classified_as == "large_load"
    assert len(result.proposals) == 3
    first = result.proposals[0].spec
    assert first.type == "large_load"
    assert len(first.params.sites) == 5
    assert {s.country for s in first.params.sites} == {"FR", "DE"}
    assert all(row.source for row in result.proposals[0].params)
    assert set(result.context.hosting_capacity) == {"DE", "FR"}
    assert result.exposure is None


def test_rule_drafter_reads_count_place_year_and_prices() -> None:
    load = drafter.propose("Three 300 MW data centres connect near Antwerp in 2028", None, [])
    spec = load.proposals[0].spec
    assert spec.type == "large_load"
    assert len(spec.params.sites) == 3
    assert spec.params.sites[0].mw == 300
    assert spec.params.online_year == 2028
    assert "Antwerp" in spec.title
    assert all("near near" not in s.name for s in spec.params.sites)

    price = drafter.propose("CO2 price rises to €130/t and gas costs 1.5x today", None, [])
    first = price.proposals[0].spec
    assert first.type == "price_policy"
    assert first.params.co2_eur_t == 130
    assert first.params.gas_price_factor == 1.5
    assert [p.spec.params.co2_eur_t for p in price.proposals if p.spec.type == "price_policy"] == [
        130,
        80,
        200,
    ]


def test_rules_draft_an_outage_from_a_named_substation() -> None:
    result = drafter.propose("Zeebrugge substation out for 3 days with low wind", None, [])

    spec = result.proposals[0].spec
    assert spec.type == "outage"
    assert spec.params.disruption == "substation_outage"
    assert spec.duration_hours == 72
    assert spec.conditions == "low_wind"
    assert spec.params.bus_id is not None
    assert network().buses[spec.params.bus_id]["name"] == "Zeebrugge"
    substation = next(row for row in result.proposals[0].params if row.key == "bus_id")
    assert substation.value == "Zeebrugge (380 kV)"
    assert [p.spec.duration_hours for p in result.proposals] == [72, 168, 168]


def test_text_with_no_asset_gives_no_draft_and_says_why() -> None:
    result = drafter.propose("Something happened somewhere", None, [])

    assert result.proposals == []
    assert "found no scenario" in result.note
    with pytest.raises(ValueError, match="Give an event or a request"):
        drafter.propose("  ", None, [])


def test_event_with_a_precise_point_gets_exposure_and_a_nearby_outage() -> None:
    event = EventContext(
        id="0b8f6f0e-0000-4000-8000-000000000002",
        title="Fire reported at a high-voltage site near the port",
        categories=["sabotage_physical"],
        evidence_status="unverified",
        lat=51.33,
        lon=3.2,
        location_precision="city",
    )

    result = drafter.propose(None, event, PROJECTS)

    assert result.exposure is not None
    assert result.exposure.substations[0].distance_km <= 25
    assert result.exposure.proposals[0].params.disruption == "substation_outage"
    assert [p.key for p in result.exposure.projects] == ["ventilus"]
    assert result.context.nearest_substation is not None
    spec = result.proposals[0].spec
    assert spec.type == "outage"
    assert spec.event_id == event.id
    assert spec.params.bus_id == result.exposure.proposals[0].params.bus_id
    assert "asset nearest to the event location" in spec.why["disruption"]


def test_event_with_a_country_level_point_gets_no_exposure() -> None:
    event = EventContext(
        title="Fire reported at a high-voltage site",
        categories=["sabotage_physical"],
        lat=50.5,
        lon=4.5,
        location_precision="country",
    )

    result = drafter.propose(None, event, PROJECTS)

    assert event.point() is None
    assert result.exposure is None
    assert result.context.nearest_substation is None
    assert result.proposals == []


def test_project_delay_draft_and_run_use_the_delay_finance_model() -> None:
    drafts = drafter.propose("Court suspends the Ventilus permit after an appeal", None, PROJECTS)
    assert drafts.classified_as == "project_delay"
    assert [
        p.spec.params.delay_years for p in drafts.proposals if p.spec.type == "project_delay"
    ] == [
        1,
        2,
        3,
    ]

    result = scenario_run.run(
        scenario_run.ScenarioRunRequest(spec=drafts.proposals[1].spec, projects=PROJECTS)
    )

    assert result.load_flow is None
    assert result.outputs.overloaded_lines.value is None
    assert result.outputs.elia_cost_eur.value is None
    finance = result.delay_finance
    assert finance is not None
    assert finance.model_version == "delay-cost-v1"
    assert finance.origin == ILLUSTRATIVE_SCREENING_DEFAULT
    assert finance.project_name == "Ventilus"
    assert finance.delay_months == 24
    assert finance.npv_loss_m_eur > 0
    assert "delay-cost-v1" in result.engines
    assert "illustrative" in result.headline
    assert len(result.actions.actions) == 3
    assert result.actions.actions[0].owner == "Project Management"


def test_large_load_runs_the_load_flow_and_costs_the_connection() -> None:
    result = _run(
        {
            "type": "large_load",
            "title": "5 GW in Belgium",
            "params": {
                "sites": [
                    {"name": "A", "lat": 51.05, "lon": 3.7, "country": "BE", "mw": 2500},
                    {"name": "B", "lat": 50.6, "lon": 5.6, "country": "BE", "mw": 2500},
                ]
            },
        },
        grid={"be_average_load_mw": 9500},
    )

    assert result.engines[0] == "dcflow-gridkit-v6"
    lines = result.outputs.overloaded_lines.value
    assert lines is not None
    assert [(line.id, line.loading_pct) for line in lines] == [
        (14133, 177.1),
        (3714, 133.5),
        (9959, 124.3),
        (537, 118.8),
    ]
    assert [s.drawn_mw for s in result.sites] == [2250.0, 2250.0]
    cost = result.outputs.elia_cost_eur
    assert cost.unit == "EUR"
    assert cost.definition
    items = {i.item: i for i in cost.breakdown}
    assert items["Grid connection (one-off capex)"].value == 2 * 8_204_000
    assert items["Redispatch"].value > 0
    assert cost.value == sum(i.value for i in cost.breakdown if i.kind == "operating")
    assert cost.one_off_capex_eur == sum(i.value for i in cost.breakdown if i.kind == "capex")
    assert result.outputs.tariff_eur_mwh.value is not None
    assert result.outputs.tariff_eur_mwh.value == pytest.approx(
        costs.annuity(cost.one_off_capex_eur or 0) / (9500 * 8760), rel=1e-3
    )
    assert all(i.formula and i.source for i in cost.breakdown)
    assert {a.owner for a in result.actions.actions} >= {"Grid Development", "Customer Connections"}


def test_tariff_effect_is_left_out_without_the_stored_belgian_load() -> None:
    result = _run(
        {
            "type": "large_load",
            "title": "One site",
            "params": {
                "sites": [{"name": "A", "lat": 51.2, "lon": 4.4, "country": "BE", "mw": 100}]
            },
        }
    )

    assert result.outputs.tariff_eur_mwh.value is None
    assert result.outputs.tariff_eur_mwh.engine is None
    assert any("Tariff effect left out" in note for note in result.notes)


def test_price_shock_uses_the_market_model_over_the_duration_of_the_person() -> None:
    pytest.importorskip("pypsa")  # optional: requirements-market.txt
    result = _run(
        {
            "type": "price_policy",
            "title": "CO2 130",
            "duration_hours": 24,
            "params": {"co2_eur_t": 130},
        }
    )

    market = result.market
    assert market is not None
    assert market.result is not None
    assert market.result.hours == 24
    price = result.outputs.price_change_eur_mwh
    assert price.engine == zonal.ZONAL_VERSION
    assert price.value is not None
    assert set(price.value) == set(zonal.ZONES)
    be = next(c for c in market.result.changes if c.zone == "BE")
    assert price.value["BE"] == round(be.avg_price_change_eur_mwh, 1)
    assert price.value["BE"] > 0
    assert price.formula is not None
    assert "CO2 at 130 EUR/t" in price.formula
    assert zonal.ZONAL_VERSION in result.engines
    assert "merit-order-rule-v1" not in result.engines
    assert result.outputs.overloaded_lines.value is None
    assert result.load_flow is None
    # The cost is for the 24 h of the spec, not for one year.
    cost = result.outputs.elia_cost_eur
    assert cost.period_hours == 24
    loss = next(i for i in cost.breakdown if i.item.startswith("Grid-loss"))
    assert loss.url
    base = next(z for z in market.result.baseline.zones if z.zone == "BE")
    risk = next(z for z in market.result.risk.zones if z.zone == "BE")
    hourly = [
        r - b for r, b in zip(risk.hourly_price_eur_mwh, base.hourly_price_eur_mwh, strict=True)
    ]
    assert loss.value == round(sum(hourly) * costs.LOSSES_MWH_HOUR)
    assert cost.value == loss.value
    assert result.actions.actions[0].owner == "Energy Procurement"
    assert result.actions.actions[0].eur_at_stake == loss.value
    assert "period of the price shock" in result.actions.actions[0].action
    names = {a.name for a in result.assumptions}
    assert {"zonal_model", "marginal_costs", "grid_loss_purchases", "duration"} <= names
    assert not {"gas_emission_factor", "base_co2_price", "base_gas_marginal_cost"} & names


def test_grid_loss_cost_counts_each_hour_of_the_duration() -> None:
    change = costs.LossPriceChange(hourly_eur_mwh=[1.0, 2.0, 3.0, 4.0, 5.0, 6.0], model="m")

    # 5.5 h: the first five hours, and half of the sixth.
    short = costs.compute(None, 5.5, loss_price=change)
    assert short.period_hours == 5.5
    assert short.elia_cost_eur == round(costs.LOSSES_MWH_HOUR * (1 + 2 + 3 + 4 + 5 + 3))
    assert not any("solves the first" in note for note in short.notes)

    # 10 h: the six solved hours, then their average change for the other four hours.
    long = costs.compute(None, 10, loss_price=change)
    assert long.elia_cost_eur == round(costs.LOSSES_MWH_HOUR * (21 + 4 * 3.5))
    assert any("solves the first 6 h" in note for note in long.notes)
    item = long.breakdown[0]
    assert "+ 4 h after them" in item.formula


def test_price_shock_with_no_value_gives_no_number() -> None:
    result = _run(
        {"type": "price_policy", "title": "Policy", "params": {"legal_stage": "consultation"}}
    )

    assert result.outputs.price_change_eur_mwh.value is None
    assert result.outputs.elia_cost_eur.value is None
    assert result.actions.actions[0].owner == "Regulatory Affairs"
    assert "no engine gives a result" in result.headline


def test_winter_drafts_with_other_factors_give_other_results() -> None:
    drafts = drafter.propose("Cold spell and dunkelflaute while Doel is offline", None, [])
    assert drafts.classified_as == "winter_stress"
    specs = [p.spec for p in drafts.proposals]
    assert all(s.type == "winter_stress" and s.params.plants_out == ["DOEL 4"] for s in specs)

    results = [scenario_run.run(scenario_run.ScenarioRunRequest(spec=s)) for s in specs[:2]]

    flows = [r.load_flow for r in results]
    assert flows[0] is not None
    assert flows[1] is not None
    demand = [next(c.demand_mw for c in f.countries if c.country == "BE") for f in flows if f]
    assert demand[0] != demand[1]
    assert any("'conditions' field is not used" in note for note in results[0].notes)
    assert results[0].actions.actions[-1].owner in {"System Operations", "National Control Centre"}


def test_evidence_gate_puts_verify_first_and_makes_the_rest_conditional() -> None:
    net = network()
    drogenbos = next(k for k, v in net.buses.items() if v["name"] == "Drogenbos" and v["kv"] == 380)
    spec = {
        "type": "outage",
        "title": "Drogenbos out",
        "params": {"disruption": "substation_outage", "bus_id": drogenbos},
    }
    event = {
        "title": "Unconfirmed report of damage at Drogenbos",
        "categories": ["sabotage_physical"],
        "evidence_status": "unverified",
    }

    gated = _run(spec, event=event)
    confirmed = _run(spec, event={**event, "evidence_status": "confirmed"})

    assert gated.actions.gated is True
    assert gated.actions.actions[0].kind == "verify"
    assert all(a.conditional for a in gated.actions.actions[1:])
    assert all(
        a.action.startswith("Prepare (do not execute yet)") for a in gated.actions.actions[1:]
    )
    assert [a.rank for a in gated.actions.actions] == list(range(1, len(gated.actions.actions) + 1))
    assert confirmed.actions.gated is False
    assert not any(a.conditional for a in confirmed.actions.actions)
    assert any(a.owner == "Corporate Security" for a in confirmed.actions.actions)
    unserved = next(a for a in confirmed.actions.actions if "restoration" in a.action)
    assert unserved.eur_at_stake == 190570288
    assert unserved.eur_basis.startswith("Unserved energy (BE)")
    assert confirmed.outputs.unserved_mwh.value == 11886.1


def test_a_calm_case_gives_one_monitor_action() -> None:
    result = _run(
        {
            "type": "outage",
            "title": "Small derate",
            "params": {"disruption": "line_derate", "line_id": 5392, "capacity_reduction_pct": 10},
        }
    )

    assert [a.kind for a in result.actions.actions] == ["monitor"]
    assert result.actions.eur_at_stake_total is None
    assert result.outputs.elia_cost_eur.value == 0
    assert "no operating cost for the grid operator" in result.headline


def test_followup_rules_change_only_what_the_message_asks() -> None:
    spec = validate_spec(
        {"type": "price_policy", "title": "CO2 at 80 EUR/t", "params": {"co2_eur_t": 80}}
    )

    new = drafter.followup(spec, "what about 200 €/t for 2 weeks?")

    assert new.type == "price_policy"
    assert new.params.co2_eur_t == 200
    assert new.duration_hours == 336
    assert new.why["co2_eur_t"].startswith("follow-up")
    with pytest.raises(ValueError, match="found nothing to change"):
        drafter.followup(spec, "hmm")

    load = drafter.propose("3 new data centres in Belgium, 200 MW each", None, []).proposals[0].spec
    more = drafter.followup(load, "make it 5 data centres")
    assert more.type == "large_load"
    assert len(more.params.sites) == 5
    assert more.title.startswith("5 new data centres")


def test_parse_reads_a_generation_trip_and_a_line_derate() -> None:
    trip = builder.parse("Cyber attack trips 4 GW of solar inverters in Germany")
    assert (trip.disruption, trip.mw, trip.country, trip.missing) == (
        "generation_trip",
        4000.0,
        "DE",
        None,
    )

    derate = builder.parse("The line at Zeebrugge is limited by 40% for 2 weeks")
    assert derate.disruption == "line_derate"
    assert derate.capacity_reduction_pct == 40
    assert derate.duration_hours == 336
    assert derate.line_id is not None

    unknown = builder.parse("A pylon fell")
    assert unknown.disruption == "line_outage"
    assert unknown.missing == "line_id"


def test_every_run_reports_model_origin_and_sourced_assumptions() -> None:
    result = _run(
        {
            "type": "outage",
            "title": "DOEL 4 out",
            "params": {"disruption": "plant_outage", "plant_name": "DOEL 4"},
        },
        grid=GridContext(live_load_mw={"be": 9000}).model_dump(),
    )

    assert result.data_origin == "model"
    assert result.model_version == "scenario-engine-v3"
    assert result.spec_version == "scenario-spec-v3"
    assert result.assumptions
    assert all(a.source for a in result.assumptions)
    names = {a.name for a in result.assumptions}
    assert {"grid_topology", "plant_list", "redispatch_cost", "live_load_be", "duration"} <= names
    assert result.load_flow is not None
    assert any("2021" in text for text in result.load_flow.limitations)
    assert any("outside Belgium and Germany" in note for note in result.notes) or all(
        set(line.countries) <= {"BE", "DE"} for line in result.load_flow.new_overloads
    )


