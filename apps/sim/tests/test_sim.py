"""Simulation package: Energy-Charts parsing, fleet calibration, news rules and a small end-to-end solve."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from grideye_sim import news
from grideye_sim.data import Inputs, calibrate_fleet, hourly_frame, load_plants
from grideye_sim.run import simulate

T0 = int(datetime(2026, 11, 20, tzinfo=UTC).timestamp())


def test_hourly_frame_groups_and_skips_derived():
    secs = [T0 + 900 * i for i in range(8)]
    payload = {"unix_seconds": secs, "production_types": [
        {"name": "Load", "data": [100.0] * 8}, {"name": "Fossil brown coal / lignite", "data": [10.0] * 8}, {"name": "Fossil hard coal", "data": [5.0] * 8},
        {"name": "Residual load", "data": [1.0] * 8}, {"name": "Wind onshore", "data": [None, 4.0, 4.0, 4.0, 8.0, 8.0, 8.0, 8.0]}]}
    f = hourly_frame(payload)
    assert list(f.index) == list(pd.to_datetime([T0, T0 + 3600], unit="s", utc=True))
    assert f["coal"].iloc[0] == 15.0 and "residual" not in "".join(f.columns) and f["wind_onshore"].iloc[0] == 4.0


def test_calibration_retires_idle_fuels_and_respects_observed_peak():
    plants = [{"id": "a", "name": "A", "country": "DE", "fuel": "Nuclear", "capacity_mw": 4000.0},
              {"id": "b", "name": "B", "country": "DE", "fuel": "Gas", "capacity_mw": 1000.0}]
    obs = pd.DataFrame({"nuclear": [0.0, 0.0], "gas": [1500.0, 900.0]})
    fleet, rep = calibrate_fleet(plants, obs, "DE")
    assert rep["nuclear"]["model_mw"] == 0 and "retired" in rep["nuclear"]["reason"]
    assert rep["gas"]["model_mw"] >= 1500 * 1.25 - 1 and [p["id"] for p in fleet] == ["b"]


def test_news_rules_build_scenarios_with_triggers():
    plants = [{"id": "WRI-T", "name": "Tihange", "country": "BE", "fuel": "Nuclear", "capacity_mw": 3000.0}]
    evs = [
        {"id": 1, "title": "Nemo Link interconnector tripped after cable fault", "summary": "", "priority": "P1", "status": "unverified", "data_origin": "live"},
        {"id": 2, "title": "Tihange reactor offline for unplanned repair", "summary": "", "priority": "P2", "status": "confirmed", "data_origin": "live"},
        {"id": 3, "title": "Gas prices surge on supply squeeze", "summary": "", "priority": "P2", "status": "confirmed", "data_origin": "live"},
        {"id": 4, "title": "Cold snap expected in Belgium next week", "summary": "", "priority": "P3", "status": "unverified", "data_origin": "live"},
        {"id": 5, "title": "Nemo Link interconnector tripped again", "summary": "", "priority": "P1", "status": "unverified", "data_origin": "live"},
        {"id": 6, "title": "Battery start-up raises seed round", "summary": "", "priority": "P3", "status": "unverified", "data_origin": "live"},
    ]
    sc = news.scenarios_from_events(evs, plants)
    rules = [s["trigger"]["rule"] for s in sc]
    assert rules == ["interconnector_outage", "nuclear_plant_outage", "gas_price_spike", "demand_spike"]  # duplicate Nemo item is merged
    assert sc[0]["changes"] == [{"type": "link_capacity", "link": "BE-GB", "factor": 0.0}] and sc[0]["trigger"]["event_id"] == 1
    assert sc[1]["changes"][0]["plant_ids"] == ["WRI-T"] and sc[3]["changes"][0]["zones"] == ["BE"]


def _inputs(hours: int = 48) -> Inputs:
    idx = pd.date_range("2026-11-20", periods=hours, freq="h", tz="UTC")
    day = 0.5 + 0.5 * np.sin(np.arange(hours) / 24 * 2 * np.pi)
    series = {
        "BE": pd.DataFrame({"load": 10000 + 2000 * day, "nuclear": 2000.0, "gas": 4000 * day, "wind_onshore": 1500 * (1 - day), "solar": 1000 * day}, index=idx),
        "DE": pd.DataFrame({"load": 60000 + 8000 * day, "coal": 15000 + 5000 * day, "gas": 12000.0, "wind_onshore": 20000 * (1 - day), "solar": 8000 * day, "biomass": 4500.0}, index=idx),
        "NL": pd.DataFrame({"load": 13000 + 2000 * day, "gas": 7000.0, "wind_offshore": 4000 * (1 - day), "solar": 2000 * day}, index=idx),
        "FR": pd.DataFrame({"load": 55000 + 6000 * day, "nuclear": 45000.0, "hydro": 7000.0, "wind_onshore": 6000.0, "gas": 3000 * day}, index=idx),
    }
    prices = {"BE": pd.Series(80 + 20 * day, index=idx), "DE": pd.Series(85 + 25 * day, index=idx)}
    return Inputs(idx[0].to_pydatetime(), idx[-1].to_pydatetime(), series, prices, load_plants(), [])


def test_simulate_end_to_end_with_news_scenario():
    evs = [{"id": 9, "title": "ALEGrO interconnector outage after converter fault", "summary": "", "priority": "P1", "status": "unverified", "data_origin": "live"}]
    res = simulate(_inputs(), evs)
    assert res["inputs"]["calibration"]["factor"] in (0.75, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5) and res["inputs"]["calibration"]["tried"]
    keys = [s["key"] for s in res["scenarios"]]
    assert keys[:5] == ["base", "be-nuclear-off", "nemo-alegro-out", "low-wind", "gas-spike"] and keys[5] == "news-9-interconnector_outage"
    base = res["scenarios"][0]["summary"]
    assert set(base["zones"]) == {"BE", "DE", "NL", "FR"} and base["hours"] == 48 and "BE" in base["validation"]
    assert len(res["scenarios"][0]["hourly"]["price"]["GB"]) == 48  # external market price is reported too
    news_sc = res["scenarios"][5]
    assert news_sc["summary"]["links"]["BE-DE"]["capacity_mw"] == 0 and "vs_base" in news_sc["summary"]
    off = next(s for s in res["scenarios"] if s["key"] == "be-nuclear-off")["summary"]
    assert off["zones"]["BE"]["mix_gwh"].get("nuclear", 0) == 0 and off["vs_base"]["system_cost_meur"] >= 0
    assert res["inputs"]["fleet"]["DE"]["nuclear"]["model_mw"] == 0  # German nuclear: no output, treated as retired


class _FakeConn:
    """Just enough of a psycopg connection for requests.process."""

    def __init__(self, rows):
        self.rows, self.updates = rows, []

    def execute(self, sql, params=()):
        if sql.startswith("select"):
            return type("R", (), {"fetchall": lambda _s: self.rows})()
        self.updates.append((sql, params))
        return None


def test_queued_risk_scenario_is_confirmed_against_the_base_case():
    from grideye_sim.requests import process

    conn = _FakeConn([(7, [{"type": "zone_generation_loss", "zone": "BE", "mw": 3000, "hours": 12}]), (8, [{"type": "link_capacity", "link": "BE-NL", "factor": 0.3}])])
    assert process(conn, _inputs()) == 2
    done = [p for sql, p in conn.updates if "status='success'" in sql]
    assert len(done) == 2
    res = json.loads(done[0][0])
    assert res["vs_base"]["system_cost_meur"] > 0 and set(res["base"]["zones"]) == {"BE", "DE", "NL", "FR"}


def test_new_large_load_and_co2_price_change_the_outcome():
    from grideye_sim.requests import process

    conn = _FakeConn([(9, [{"type": "zone_load_add", "zone": "BE", "mw": 500}]), (10, [{"type": "co2_price", "eur_t": 200}])])
    assert process(conn, _inputs()) == 2
    done = [json.loads(p[0]) for sql, p in conn.updates if "status='success'" in sql]
    assert len(done) == 2
    load, co2 = done
    assert load["vs_base"]["system_cost_meur"] > 0 and load["vs_base"]["avg_price"]["BE"] >= 0
    assert co2["vs_base"]["system_cost_meur"] > 0 and "curtailment_mwh" in co2["vs_base"]


def test_library_solves_queued_entries_and_reports_weekly_targets():
    from grideye_sim.library import solve_entries
    from grideye_sim.model import prepare
    from grideye_sim.run import calibrate

    inp = _inputs()
    pr = prepare(inp)
    saved = {}
    done, _base = solve_entries(pr, calibrate(pr, inp)["factor"], [(1, [{"type": "co2_price", "eur_t": 200}]), (2, [{"type": "zone_load_add", "zone": "BE", "mw": 800}]),
                                                                  (3, [{"type": "nope"}])], deadline=1e18, on_result=lambda i, s, r, e: saved.__setitem__(i, (s, r, e)))
    assert done == 3 and saved[1][0] == "success" and saved[2][0] == "success"
    t1, t2 = saved[1][1]["targets"], saved[2][1]["targets"]
    assert t1["price_change_BE"] > 0 and t1["system_cost_eur"] > 0 and saved[1][1]["hours"] == 48
    assert t2["system_cost_eur"] > 0 and set(t2) >= {"curtailment_mwh", "unserved_mwh", "co2_t"}


def test_worker_next_at_is_strictly_later_and_wraps_to_tomorrow():
    from grideye_sim.worker import next_at

    now = datetime(2026, 12, 9, 5, 30, tzinfo=UTC)
    assert next_at("06:00", now) == datetime(2026, 12, 9, 6, 0, tzinfo=UTC)
    assert next_at("05:30", now) == datetime(2026, 12, 10, 5, 30, tzinfo=UTC)
    assert next_at("04:00", now) == datetime(2026, 12, 10, 4, 0, tzinfo=UTC)
