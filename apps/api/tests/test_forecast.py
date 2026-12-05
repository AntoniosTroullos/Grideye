"""Unit tests for forecast-v1, scenario-v1 and procure-rules-v1. History here is synthetic test data, not market data."""

import numpy as np
import pytest

from app.procurement import cost_model as cm
from app.procurement import decision as dec
from app.procurement import forecast as fc
from app.procurement import scenarios as sc


def synthetic_history(months: int = 180, seed: int = 1) -> dict:
    rng = np.random.default_rng(seed)
    start = {"copper": 8000.0, "aluminium": 2200.0, "lead": 2000.0, "zinc": 2500.0, fc.FX_KEY: 1.2}
    vol = {"copper": 0.06, "aluminium": 0.05, "lead": 0.05, "zinc": 0.06, fc.FX_KEY: 0.02}
    series = {}
    for k, p0 in start.items():
        lv = p0 * np.exp(np.cumsum(rng.normal(0, vol[k], months)))
        series[k] = {fc.add_months("2010-01", i): float(v) for i, v in enumerate(lv)}
    return {"series": series, "origin": {k: {"data_origin": "synthetic", "source": "test"} for k in series}, "errors": {}}


H = synthetic_history()
LAST = fc.add_months("2010-01", 179)


def test_month_helpers():
    assert fc.add_months("2026-11", 3) == "2027-02"
    assert fc.months_between("2026-11", "2027-02") == 3


def test_forecast_is_deterministic_and_ordered():
    a, b = fc.material_forecast(H, horizon=12), fc.material_forecast(H, horizon=12)
    assert a == b  # fixed seed: same inputs, same numbers
    cu = next(m for m in a["materials"] if m["key"] == "copper")
    for pt in cu["fan"]:
        assert pt["p10"] <= pt["p50"] <= pt["p90"]
    assert set(cu["short_term"]) == {"1m", "3m", "6m"} and set(cu["long_term"]) == {"12m"}
    # band widens with the horizon, median stays near today's price (zero drift)
    assert cu["fan"][-1]["p90"] - cu["fan"][-1]["p10"] > cu["fan"][0]["p90"] - cu["fan"][0]["p10"]
    assert cu["fan"][-1]["p50"] == pytest.approx(cu["last"]["value"], rel=0.1)
    held = {m["key"] for m in a["held_flat"]}
    assert "goes" in held and "copper" not in held


def test_user_view_moves_the_median():
    base = fc.material_forecast(H, horizon=12)
    up = fc.material_forecast(H, horizon=12, shocks_pct={"copper": 20})
    cu0 = next(m for m in base["materials"] if m["key"] == "copper")["fan"][-1]["p50"]
    cu1 = next(m for m in up["materials"] if m["key"] == "copper")["fan"][-1]["p50"]
    assert cu1 / cu0 == pytest.approx(1.2, rel=1e-4)


def test_backtest_reports_coverage():
    bt = fc.backtest(H, horizons=(3,), years=2, n=200)
    assert bt["status"] == "ok"
    cov = [r["coverage_p10_p90"]["value"] for r in bt["rows"]]
    assert all(0.4 <= c <= 1.0 for c in cov)  # random-walk test data: bootstrap bands roughly calibrated


def test_product_forecast_uses_cost_model():
    f = fc.product_forecast("cable_220kv_cu2500_land", H, horizon=12)
    pt = f["long_term"]["12m"]
    assert pt["p10"] < pt["p50"] < pt["p90"]
    # copper-light 150 kV aluminium cable has a narrower relative band than the copper cable
    g = fc.product_forecast("cable_150kv_al1600_land", H, horizon=12)["long_term"]["12m"]
    assert (g["p90"] - g["p10"]) / g["p50"] < (pt["p90"] - pt["p10"]) / pt["p50"]


def test_supply_chain_lead_times_follow_scenarios():
    s = fc.supply_chain_forecast(years=3)
    tr = next(p for p in s["products"] if p["key"] == "power_transformer_400mva")
    relief, tight = tr["scenarios"]["relief"], tr["scenarios"]["tight"]
    assert relief[-1]["lead_time_months"] < relief[0]["lead_time_months"] < tight[-1]["lead_time_months"]
    assert relief[-1]["lead_time_months"] >= cm.PRODUCTS["power_transformer_400mva"].lead_time_months
    assert tight[-1]["price_eur"] > relief[-1]["price_eur"]  # scarcity term in cost-v1
    assert s["backlog_cover"][0]["cover_years"]["value"] == pytest.approx(4.8, abs=0.1)


def test_timeline_formula():
    p = sc.PROJECTS["ventilus"]
    item = p.items[0]
    t = sc.timeline(p, item, sc.SCENARIOS["base"], "2026-12")
    lt = cm.PRODUCTS[item.product_key].current_lead_time_months
    assert t["order_by_in_months"] == pytest.approx(fc.months_between("2026-12", p.need_month) - lt - sc.TENDER_MONTHS - sc.TRANSPORT_MONTHS - sc.BUFFER_MONTHS)
    delayed = sc.timeline(p, item, sc.SCENARIOS["project_delay"], "2026-12")
    assert delayed["need_in_months"] == t["need_in_months"] + 12


def test_decision_rules():
    assert dec._decide(2, 100, 100, 100, 90)[0] == "LOCK"
    assert dec._decide(-5, 100, 100, 100, 90)[0] == "LOCK"
    assert dec._decide(12, 90, 100, 100, 90)[0] == "STOCK"
    assert dec._decide(12, 100, 100, 90, 95)[0] == "BUY"
    assert dec._decide(12, 100, 101, 100, 90)[0] == "WATCH"


def test_plan_table_is_explained_and_deterministic():
    a = dec.plan(H, "2026-12", projects=["ventilus", "dc_connection"], scenarios=["base", "tight_market"])
    b = dec.plan(H, "2026-12", projects=["ventilus", "dc_connection"], scenarios=["base", "tight_market"])
    assert a == b
    assert a["rows"] and all(r["decision"] in dec.PRIORITY for r in a["rows"])
    tr = next(r for r in a["rows"] if r["project"] == "ventilus" and r["product"] == "power_transformer_400mva")
    assert tr["decision"] == "LOCK"  # ~30-month lead time plus tender: the window is already closing
    assert tr["suppliers"] and all("reason" in s for s in tr["suppliers"])
    assert a["inputs"]["weights"]["reason"].startswith("equal weights")
    assert [PRI for PRI in (dec.PRIORITY[r["decision"]] for r in a["rows"])] == sorted(dec.PRIORITY[r["decision"]] for r in a["rows"])


def test_plan_runs_without_history():
    out = dec.plan({"series": {}, "origin": {}, "errors": {}}, "2026-12", projects=["dc_connection"], scenarios=["base"])
    assert out["rows"]


def test_suppliers_for_hvdc_cable_need_hvdc_products():
    rows = dec.suppliers_for("cable_525kv_hvdc_cu2500_sub", dec.load_suppliers(), top=10)
    assert rows and all(r["supplier"] for r in rows)
