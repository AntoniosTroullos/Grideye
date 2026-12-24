"""The baseline has no false overloads from plants at the wrong voltage (`plant-connection-v1`,
`load-cap-v2`)."""

from __future__ import annotations

import numpy as np
import pytest

from engine.grid import dcflow, physics, plants
from engine.grid.network import km, network


def _plant(name: str, fuel: str) -> plants.Plant:
    return next(p for p in plants.attached_plants() if p.name == name and p.fuel == fuel)


@pytest.mark.parametrize(
    "name", ["GRAVELINES", "TRICASTIN 1", "BUGEY", "CHINON", "DAMPIERRE", "CHOOZ"]
)
def test_large_nuclear_plants_connect_at_380_kv(name: str) -> None:
    assert network().buses[_plant(name, "Nuclear").bus]["kv"] >= 380


def test_large_plant_stays_at_220_kv_only_without_a_380_kv_bus_nearby() -> None:
    net = network()
    for p in plants.attached_plants():
        bus = net.buses[p.bus]
        if p.nominal_mw <= plants.LARGE_PLANT_MW or bus["kv"] >= 380:
            continue
        near = [
            b
            for b in net.bus_ids
            if net.buses[b]["kv"] >= 380
            and net.buses[b]["country"] == p.country
            and km(bus["lat"], bus["lon"], net.buses[b]["lat"], net.buses[b]["lon"])
            < plants.LARGE_PLANT_380_KM
        ]
        assert not near, p.name


def test_fessenheim_nuclear_is_closed_and_its_hydro_plant_runs() -> None:
    fuels = {p.fuel for p in plants.attached_plants() if p.name == "FESSENHEIM"}
    assert fuels == {"Hydro"}


def test_units_without_a_place_follow_the_capped_load() -> None:
    capture: list[dcflow.FlowCapture] = []
    dcflow.run(dcflow.FlowCase(), capture=capture)
    d = capture[0].d0
    french = np.array([c == "FR" for c in network().country])
    load = np.where(french, d.load, 0.0)
    share = next(s for i, s in d.spread.items() if d.plants[i].country == "FR")
    assert share == pytest.approx(load / load.sum())
    cap = dcflow._bus_capacity()
    assert (d.load <= cap + 1e-6).all()
    assert physics.LOAD_CAP_VERSION == "load-cap-v2"


def test_baseline_overloads_stay_few() -> None:
    """35 lines and 306 % before `dcflow-gridkit-v6`."""
    capture: list[dcflow.FlowCapture] = []
    result = dcflow.run(dcflow.FlowCase(), capture=capture)
    assert result.baseline_overloaded_lines <= 12
    lines = network().is_line
    assert np.nanmax(capture[0].load0[lines]) < 200
