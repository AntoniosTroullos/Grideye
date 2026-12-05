"""Pure unit tests for the raw-material cost model (cost-v1); no database or network."""

import math
import random

import pytest

from app.procurement import cost_model as cm


def test_conductor_mass_from_physics():
    # 2,500 mm2 copper: 2500 * 8.96 / 1000 = 22.4 t/km before lay factor
    assert cm.conductor_mass_t_per_km(2500, "copper", lay_factor=1.0) == pytest.approx(22.4)
    assert cm.conductor_mass_t_per_km(1000, "aluminium", conductors=3, lay_factor=1.0) == pytest.approx(8.1)


def test_should_cost_is_deterministic_and_explained():
    a, b = cm.should_cost("cable_220kv_cu2500_land"), cm.should_cost("cable_220kv_cu2500_land")
    assert a == b
    assert a["model_version"] == "cost-v1"
    assert a["main_driver"]["value"] == "copper"
    assert sum(line["share_of_cost"] for line in a["lines"]) == pytest.approx(1.0, abs=1e-3)
    assert a["data_origin"] == "synthetic"  # no live prices supplied


def test_ten_percent_copper_matches_elasticity():
    base = cm.should_cost("cable_220kv_cu2500_land")
    s = cm.sensitivity("cable_220kv_cu2500_land", {"copper": 10})
    assert s["change_pct"]["value"] == pytest.approx(10 * base["elasticity"]["copper"]["value"], abs=0.02)
    # aluminium-conductor cable reacts far less to copper
    s_al = cm.sensitivity("cable_150kv_al1600_land", {"copper": 10})
    assert s_al["change_pct"]["value"] < s["change_pct"]["value"] / 3


def test_lead_time_stretch_raises_margin_only():
    p = cm.PRODUCTS["power_transformer_400mva"]
    normal = cm.should_cost(p.key, lead_time_months=p.lead_time_months)
    tight = cm.should_cost(p.key, lead_time_months=2 * p.lead_time_months)
    assert tight["cost_eur"] == normal["cost_eur"]
    assert tight["margin"]["value"] == pytest.approx(p.margin + p.kappa)


def test_transformer_calibration_reproduces_acer_and_2019_rise():
    t26 = cm.should_cost("power_transformer_400mva")  # today's prices, 30-month lead time
    assert t26["price_eur"] == pytest.approx(6.43e6, rel=0.01)  # ACER UIC 2026 average, 400/220 kV
    p19 = {"copper": {"price": 6010}, "goes": {"price": 1750}, "steel": {"price": 550}, "oil": {"price": 1300}}
    t19 = cm.should_cost("power_transformer_400mva", prices=p19, fx_usd_per_eur=1.12, lead_time_months=12, conversion_scale=1 / 1.25)
    assert t26["price_eur"] / t19["price_eur"] == pytest.approx(1.77, abs=0.03)  # Wood Mackenzie +77 % since 2019


def test_benchmarks_flag_where_model_and_references_disagree():
    assert cm.benchmark_check("cable_150kv_al1600_land")["verdict"] == "consistent"
    assert cm.benchmark_check("ohl_380kv_double_circuit")["verdict"] == "consistent"
    p23 = {"copper": {"price": 8490}, "lead": {"price": 2140}, "steel": {"price": 800}}
    hv = cm.benchmark_check("cable_525kv_hvdc_cu2500_sub", prices=p23, fx_usd_per_eur=1.08, lead_time_months=36)
    assert hv["implied_supply_share"]["value"] == pytest.approx(0.7, abs=0.01)  # calibration anchor
    assert cm.benchmark_check("cable_525kv_hvdc_cu2500_sub")["verdict"] == "model high"  # today above the 2023 award


def test_live_prices_override_snapshot_and_fx():
    prices = {"copper": {"price": 10000, "data_origin": "live", "source": "test", "as_of": "2026-11"}}
    r = cm.should_cost("cable_220kv_cu2500_land", prices=prices, fx_usd_per_eur=1.0)
    cu = next(line for line in r["lines"] if line["component"] == "copper")
    assert cu["price_eur_per_t"] == 10000 and cu["data_origin"] == "live"
    assert r["data_origin"] == "live"


def test_metal_and_index_clauses():
    m = cm.metal_clause(1_000_000, {"copper": 70}, {"copper": 9000}, {"copper": 10000})
    assert m["price_eur"] == 1_070_000
    i = cm.index_clause(100, 0.15, {"cu": 0.5, "labour": 0.35}, {"cu": 100, "labour": 100}, {"cu": 110, "labour": 100})
    assert i["price_eur"] == 105
    with pytest.raises(ValueError):
        cm.index_clause(100, 0.2, {"cu": 0.5}, {"cu": 1}, {"cu": 1})


def test_ecm_recovers_known_pass_through():
    rng = random.Random(7)
    cu, al, p = [9000.0], [2500.0], [100.0]
    for _ in range(179):
        cu.append(cu[-1] * math.exp(rng.gauss(0, 0.05)))
        al.append(al[-1] * math.exp(rng.gauss(0, 0.04)))
        target = math.log(100) + 0.4 * math.log(cu[-1] / 9000) + 0.1 * math.log(al[-1] / 2500)
        p.append(math.exp(math.log(p[-1]) + 0.3 * (target - math.log(p[-1])) + rng.gauss(0, 0.003)))
    r = cm.estimate_pass_through(p, {"copper": cu, "aluminium": al}, lags=1)
    assert r["long_run_pass_through"]["copper"]["value"] == pytest.approx(0.4, abs=0.05)
    assert r["long_run_pass_through"]["aluminium"]["value"] == pytest.approx(0.1, abs=0.05)
    assert -0.45 < r["adjustment_speed"]["value"] < -0.15


def test_parsers_and_live_fallback():
    assert cm.parse_fred_csv("observation_date,PCOPPUSDM\n2026-09-01,14474.1\n2026-10-01,.\n") == [("2026-09-01", 14474.1)]
    ecb = "KEY,FREQ,TIME_PERIOD,OBS_VALUE\nEXR.D,D,2026-12-03,1.1612\nEXR.D,D,2026-12-04,1.1650\n"
    assert cm.parse_ecb_csv(ecb) == ("2026-12-04", 1.165)

    def fetch(url):
        if "PCOPPUSDM" in url:
            return "observation_date,PCOPPUSDM\n2026-11-01,11000\n"
        if "ecb" in url:
            return ecb
        raise RuntimeError("blocked")

    live = cm.live_prices(fetch=fetch)
    assert live["prices"]["copper"]["price"] == 11000 and live["fx"]["value"] == 1.165
    assert "aluminium" in live["errors"]
