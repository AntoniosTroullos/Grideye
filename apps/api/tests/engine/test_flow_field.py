"""Every line of the grid model for one scenario (`flow-field-v2`, POST /v1/scenario/flows)."""

from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from engine.grid import dcflow, flow_field, physics, zonal
from engine.grid.network import network
from engine.scenario import flows as scenario_flows
from engine.scenario import run as scenario_run

#: Drogenbos (BE): its outage cuts off load, and backfeed-v1 moves a part of it.
DROGENBOS = 5103
LARGE_LOAD = {
    "type": "large_load",
    "title": "5 GW in Belgium",
    "params": {
        "sites": [
            {"name": "A", "lat": 51.05, "lon": 3.7, "country": "BE", "mw": 2500},
            {"name": "B", "lat": 50.6, "lon": 5.6, "country": "BE", "mw": 2500},
        ]
    },
}


def _field(
    spec: Mapping[str, object], **kwargs: object
) -> scenario_flows.ScenarioFlowFieldResponse:
    return scenario_flows.run(
        scenario_flows.ScenarioFlowsRequest.model_validate({"spec": spec, **kwargs})
    )


def _outage(**params: object) -> dict[str, object]:
    return {"type": "outage", "title": "x", "params": params}


#: The key of a line: its ID with its two buses (one line ID of the grid file is not unique).
Key = tuple[int, int, int]


def _a_belgian_line() -> Key:
    net = network()
    return next(
        (br.id, br.b0, br.b1)
        for br in net.branches
        if br.kind == "line"
        and net.buses[br.b0]["country"] == "BE"
        and net.buses[br.b1]["country"] == "BE"
    )


def _key(row: dcflow.LineFlow | dcflow.OpenBranch | dcflow.N1Line) -> Key:
    return (row.id, row.from_bus, row.to_bus)


def _columns(lines: flow_field.FlowLines) -> dict[Key, tuple[float, float, float, float, str]]:
    return {
        (line_id, b0, b1): (base, risk, base_pct, risk_pct, state)
        for line_id, b0, b1, base, risk, base_pct, risk_pct, state in zip(
            lines.id,
            lines.from_bus,
            lines.to_bus,
            lines.base_mw,
            lines.risk_mw,
            lines.base_loading_pct,
            lines.risk_loading_pct,
            lines.state,
            strict=True,
        )
    }


def test_line_outage_gives_every_line_and_marks_the_line_out() -> None:
    line = _a_belgian_line()
    field = _field(_outage(disruption="line_outage", line_id=line[0]))
    net = network()

    lines = field.lines
    assert field.summary.lines == len(lines.id) == int(net.is_line.sum())
    # The order of the grid model, and each line one time by its ID and its buses.
    assert [(i, a, b) for i, a, b in zip(lines.id, lines.from_bus, lines.to_bus, strict=True)] == [
        (br.id, br.b0, br.b1) for br in net.branches if br.kind == "line"
    ]
    by_id = _columns(lines)
    assert len(by_id) == len(lines.id)
    base, risk, _base_pct, risk_pct, state = by_id[line]
    assert state == "out"
    assert (risk, risk_pct) == (0.0, 0.0)
    assert base != 0.0
    assert Counter(lines.state)["out"] == field.summary.lines_out == 1
    assert field.cut_off == []
    assert field.plants == []
    assert field.lost_link is None


def test_field_agrees_with_the_rows_of_the_load_flow() -> None:
    """The flows and the loadings of the field are those of `dcflow.run` for the same case."""
    case = dcflow.FlowCase(disruption="line_outage", line_id=_a_belgian_line()[0])
    result = dcflow.run(case)
    by_id = _columns(flow_field.build(case).lines)

    assert result.largest_flow_changes
    for row in result.largest_flow_changes:
        base, risk, base_pct, risk_pct, state = by_id[_key(row)]
        assert base == row.base_mw
        if row.out_of_service:
            assert state == "out"
            assert risk == 0.0
        else:
            assert risk == row.risk_mw
            assert (base_pct, risk_pct) == (row.base_loading_pct, row.risk_loading_pct)


@pytest.mark.parametrize(
    "case",
    [
        dcflow.FlowCase(disruption="substation_outage", bus_id=DROGENBOS),
        dcflow.FlowCase(disruption="generation_trip", country="BE", mw=6000),
        dcflow.FlowCase(disruption="generation_trip", country="DE", mw=10000),
        dcflow.FlowCase(disruption="interconnector_outage", interconnector="Nemo"),
        dcflow.FlowCase(disruption="interconnector_outage", interconnector="FR-BE"),
        dcflow.FlowCase(extra_loads=((DROGENBOS, 2250.0),)),
    ],
    ids=["substation", "trip_be", "trip_de", "nemo", "ac_border", "large_load"],
)
def test_summary_agrees_with_the_load_flow_result(case: dcflow.FlowCase) -> None:
    field = flow_field.build(case)
    # `top` above every count, so that the rows of the result are not cut.
    result = dcflow.run(case, top=10_000)
    states = Counter(field.lines.state)
    by_id = _columns(field.lines)

    assert field.summary.lines_out == states["out"]
    assert states["out"] == sum(1 for b in result.open_branches if b.kind == "line")
    assert field.summary.new_overloads == states["overload"] == len(result.new_overloads)
    assert {_key(row) for row in result.new_overloads} == {
        key for key, row in by_id.items() if row[4] == "overload"
    }
    assert {_key(b) for b in result.open_branches if b.kind == "line"} == {
        key for key, row in by_id.items() if row[4] == "out"
    }
    assert field.summary.unserved_mw == result.unserved_mw
    assert result.n1_watch is not None
    assert field.summary.new_watch == states["watch"]
    watch_or_over = {key for key, row in by_id.items() if row[4] in ("watch", "overload")}
    assert {_key(row) for row in result.n1_watch.new_lines} <= watch_or_over
    for key, (_base, _risk, base_pct, risk_pct, state) in by_id.items():
        if state == "watch":
            assert risk_pct >= physics.N1_WATCH_PCT > base_pct, key
        if state == "overload":
            assert risk_pct >= physics.NEW_OVERLOAD_MIN_PCT, key


def test_the_line_id_that_is_not_unique_keeps_its_two_lines_apart() -> None:
    """Line 5392 of the grid file is a line near Stuttgart and a cable at Zeebrugge. An outage of
    the Zeebrugge substation opens only the cable."""
    net = network()
    zeebrugge = next(
        b for b in net.bus_ids if net.buses[b]["name"] == "Zeebrugge" and net.buses[b]["kv"] == 380
    )
    field = flow_field.build(dcflow.FlowCase(disruption="substation_outage", bus_id=zeebrugge))
    twins = {
        (a, b): state
        for line_id, a, b, state in zip(
            field.lines.id, field.lines.from_bus, field.lines.to_bus, field.lines.state, strict=True
        )
        if line_id == 5392
    }
    assert len(twins) == 2
    countries = {net.buses[a]["country"]: state for (a, _b), state in twins.items()}
    assert countries == {"BE": "out", "DE": "none"}


def test_capture_does_not_change_the_load_flow_result() -> None:
    for case in (
        dcflow.FlowCase(disruption="substation_outage", bus_id=DROGENBOS),
        dcflow.FlowCase(disruption="generation_trip", country="BE", mw=3000),
        dcflow.FlowCase(disruption="interconnector_outage", interconnector="alegro"),
    ):
        captured: list[dcflow.FlowCapture] = []
        assert dcflow.run(case, capture=captured).model_dump() == dcflow.run(case).model_dump()
        assert len(captured) == 1


def test_substation_outage_gives_the_cut_off_load_and_the_backfeed() -> None:
    field = _field(_outage(disruption="substation_outage", bus_id=DROGENBOS))

    first = field.cut_off[0]
    assert (first.bus_id, first.name, first.country, first.lost) == (
        DROGENBOS,
        "Drogenbos",
        "BE",
        True,
    )
    assert first.cut_mw > first.unserved_mw > 0
    for row in field.cut_off:
        assert row.unserved_mw == pytest.approx(row.cut_mw - row.backfed_mw, abs=0.11)
    assert [row.cut_mw for row in field.cut_off] == sorted(
        (row.cut_mw for row in field.cut_off), reverse=True
    )
    summary = field.summary
    assert sum(row.cut_mw for row in field.cut_off) == pytest.approx(summary.cut_off_mw, abs=0.2)
    assert summary.unserved_mw == pytest.approx(summary.cut_off_mw - summary.backfed_mw, abs=0.11)
    assert summary.backfed_mw > 0
    assert field.backfeed
    assert sum(row.mw for row in field.backfeed) == pytest.approx(summary.backfed_mw, abs=0.3)
    assert all(row.bus_id != DROGENBOS and row.country == "BE" for row in field.backfeed)
    # The plant at the lost substation is lost, and other Belgian plants replace it.
    lost = [p for p in field.plants if p.lost]
    assert [p.name for p in lost] == ["DROGENBOS TGV"]
    assert lost[0].risk_mw == 0.0
    assert lost[0].delta_mw == -lost[0].base_mw
    belgium = next(c for c in field.countries if c.country == "BE")
    # fleet-calibration-v2: the units that the plant list does not name are at the load
    # substations, so their part at Drogenbos is lost with the substation.
    assert belgium.lost_mw > lost[0].base_mw
    assert belgium.up_mw + belgium.extra_import_mw == pytest.approx(belgium.lost_mw, abs=0.2)
    rest = [p for p in field.plants if not p.listed]
    assert rest
    assert all(not p.lost and (p.lat, p.lon) == (0.0, 0.0) for p in rest)


def test_generation_trip_shows_the_plants_that_replace_it() -> None:
    field = _field(_outage(disruption="generation_trip", country="BE", mw=3000))

    assert field.plants
    assert all(not p.lost and p.delta_mw >= flow_field.PLANT_MIN_DELTA_MW for p in field.plants)
    assert all(p.risk_mw == pytest.approx(p.base_mw + p.delta_mw, abs=0.11) for p in field.plants)
    # The upper limit of a plant is its nominal power (fleet-calibration-v2).
    assert all(p.risk_mw <= p.capacity_mw + 0.1 for p in field.plants)
    assert all(p.capacity_mw <= p.nominal_mw + 0.1 for p in field.plants)
    drogenbos = next(p for p in field.plants if p.name == "DROGENBOS TGV")
    assert (drogenbos.nominal_mw, drogenbos.listed) == (465.0, True)
    assert drogenbos.risk_mw <= 465.0
    assert [abs(p.delta_mw) for p in field.plants] == sorted(
        (abs(p.delta_mw) for p in field.plants), reverse=True
    )
    # The position is the plant's own: Coo is in the Ardennes, not at a substation near Liege.
    coo = next(p for p in field.plants if p.name == "COO")
    assert coo.lat == pytest.approx(50.39, abs=0.05)
    assert coo.lon == pytest.approx(5.86, abs=0.05)
    belgium = next(c for c in field.countries if c.country == "BE")
    assert belgium.lost_mw == 3000.0
    assert belgium.up_mw + belgium.extra_import_mw == pytest.approx(3000.0, abs=0.2)
    assert field.cut_off == []
    assert field.summary.lines_out == 0


def test_plant_list_has_a_limit_and_keeps_the_lost_plants() -> None:
    # 12,000 MW is more than the free capacity of the Belgian units at their nominal power.
    large = flow_field.build(dcflow.FlowCase(disruption="generation_trip", country="BE", mw=12000))
    assert len(large.plants) == flow_field.PLANT_LIMIT
    belgium = next(c for c in large.countries if c.country == "BE")
    assert belgium.extra_import_mw > 0
    # The countries count every plant, not only the plants of the list.
    assert sum(c.up_mw for c in large.countries) == pytest.approx(12000.0, abs=1.0)

    winter = _field(
        {
            "type": "winter_stress",
            "title": "Cold week",
            "params": {"plants_out": ["DOEL 4", "TIHANGE 3"]},
        }
    )
    assert {p.name for p in winter.plants if p.lost} == {"DOEL 4", "TIHANGE 3"}


def test_hvdc_outage_gives_the_ends_of_the_link() -> None:
    nemo = _field(_outage(disruption="interconnector_outage", interconnector="Nemo"))
    link = nemo.lost_link
    assert link is not None
    assert (link.key, link.kind) == ("BE-GB", "HVDC")
    assert link.name == physics.HVDC_LINKS["BE-GB"][0]
    assert link.landing is not None
    assert (link.landing.country, link.landing.substation) == ("BE", "Zeebrugge")
    assert (link.landing.lat, link.landing.lon) == physics.HVDC_LINKS["BE-GB"][2:4]
    assert link.far is None  # Great Britain is not in the synchronous model

    alegro = _field(_outage(disruption="interconnector_outage", interconnector="alegro"))
    assert alegro.lost_link is not None
    assert alegro.lost_link.far is not None
    assert alegro.lost_link.far.country == "DE"
    germany = next(c for c in alegro.countries if c.country == "DE")
    assert germany.down_mw > 0

    border = _field(_outage(disruption="interconnector_outage", interconnector="BE-FR"))
    assert border.lost_link is not None
    assert (border.lost_link.kind, border.lost_link.landing, border.lost_link.far) == (
        "AC",
        None,
        None,
    )
    assert border.summary.lines_out > 0


def test_derated_line_keeps_its_flow_and_gets_its_state() -> None:
    line = _a_belgian_line()
    field = _field(_outage(disruption="line_derate", line_id=line[0], capacity_reduction_pct=50))
    _base, risk, base_pct, risk_pct, state = _columns(field.lines)[line]
    assert state in ("derated", "watch", "overload")
    assert risk != 0.0
    # Half of the rating: the same flow is twice the loading (rounded to one decimal).
    assert risk_pct == pytest.approx(2 * base_pct, abs=0.6)


def test_field_and_run_of_one_spec_agree() -> None:
    """The numbers that tests/test_scenario.py pins for the run are also in the field."""
    grid = {"be_average_load_mw": 9500}
    run = scenario_run.run(
        scenario_run.ScenarioRunRequest.model_validate({"spec": LARGE_LOAD, "grid": grid})
    )
    field = _field(LARGE_LOAD, grid=grid)
    by_id = _columns(field.lines)

    assert field.spec_hash == run.spec_hash
    lines = run.outputs.overloaded_lines.value
    assert lines is not None
    assert [(line.id, line.loading_pct) for line in lines] == [
        (14133, 177.1),
        (3714, 133.5),
        (9959, 124.3),
        (537, 118.8),
    ]
    assert run.load_flow is not None
    buses = {row.id: _key(row) for row in run.load_flow.new_overloads}
    for line in lines:
        _base, _risk, base_pct, risk_pct, state = by_id[buses[line.id]]
        assert (state, risk_pct, base_pct) == ("overload", line.loading_pct, line.base_loading_pct)
    assert field.summary.new_overloads == len(lines)
    assert field.summary.unserved_mw == run.load_flow.unserved_mw
    assert field.limitations == run.load_flow.limitations
    assert field.weather == run.load_flow.weather


def test_field_uses_the_weather_forecast_as_the_run_does() -> None:
    """`weather-flow-v2`: a case with the conditions "normal" takes the forecast of the request,
    in the field as in the run. A named condition is the what-if and keeps the table."""
    forecast = zonal.WeatherForecast(
        start=datetime(2026, 12, 10, 0, tzinfo=UTC),
        source="test forecast",
        zones=[
            zonal.ZoneWeather(
                zone=z,
                temperature_c=[1.0] * 24,
                wind_speed_100m_ms=[12.5] * 24,
                shortwave_radiation_wm2=[0.0] * 24,
            )
            for z in zonal.ZONES
        ],
    ).model_dump(mode="json")
    trip = {"disruption": "generation_trip", "country": "BE", "mw": 1000}
    spec = {"type": "outage", "title": "Trip", "duration_hours": 24, "params": trip}

    windy = _field({**spec, "conditions": "normal"}, weather=forecast)
    table = _field({**spec, "conditions": "normal"})
    named = _field({**spec, "conditions": "low_wind"}, weather=forecast)
    run = scenario_run.run(
        scenario_run.ScenarioRunRequest.model_validate(
            {"spec": {**spec, "conditions": "normal"}, "weather": forecast}
        )
    )

    assert windy.weather is not None
    assert "test forecast" in windy.weather
    assert table.weather is None
    assert named.weather is None
    assert windy.lines.base_mw != table.lines.base_mw
    assert run.load_flow is not None
    assert windy.weather == run.load_flow.weather
    by_id = _columns(windy.lines)
    for row in run.load_flow.largest_flow_changes:
        base, risk, _base_pct, _risk_pct, _state = by_id[_key(row)]
        assert (base, risk) == (row.base_mw, row.risk_mw)


def test_a_type_with_no_load_flow_is_refused() -> None:
    with pytest.raises(ValueError, match="has no load flow"):
        _field({"type": "price_policy", "title": "CO2", "params": {"co2_eur_t": 80}})


