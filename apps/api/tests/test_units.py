"""Pure unit tests: deterministic engines and text analytics (no database)."""

from app.finance.engine import (
    capex_breakdown,
    compare_scenarios,
    evaluate_delay_and_capex,
    evaluate_scenario_assumptions,
    evaluate_weighted_exposure,
    irr,
    npv,
)
from app.intel import classify
from app.intel.text import canonical_url, minhash, minhash_similarity
from app.risk.delay import estimate_delay_from_radar


def test_npv_and_irr_are_consistent():
    flows = [-100.0] + [15.0] * 10
    r = irr(flows)
    assert r is not None and 0.08 < r < 0.09
    assert abs(npv(r, flows)) < 1e-6


def test_finance_is_deterministic_and_delay_hurts():
    a = {"capex_m_eur": 500, "annual_revenue_m_eur": 70, "opex_m_eur_per_year": 10, "lifetime_years": 30, "discount_rate_pct": 6}
    r1, r2 = evaluate_scenario_assumptions(a), evaluate_scenario_assumptions(dict(a))
    assert r1 == r2
    delayed = evaluate_scenario_assumptions({**a, "delay_months": 9, "delay_cost_m_eur_per_month": 2})
    assert delayed["npv_m_eur"] < r1["npv_m_eur"]
    assert delayed["delta_vs_baseline"]["npv_m_eur"] < 0
    assert r1["exclusions"]


def test_finance_v2_capex_breakdown_delay_cost_and_weighted_exposure():
    a = {
        "capex_m_eur": 600,
        "annual_revenue_m_eur": 85,
        "opex_m_eur_per_year": 12,
        "lifetime_years": 30,
        "discount_rate_pct": 6.5,
        "construction_years": 3,
        "delay_months": 12,
        "delay_cost_m_eur_per_month": 3.5,
        "equipment_share_pct": 45,
        "equipment_price_shock_pct": 20,
        "mitigation_cost_m_eur": 20,
        "mitigation_delay_reduction_pct": 60,
        "mitigation_equip_reduction_pct": 40,
    }
    bd = capex_breakdown(a)
    assert bd["equipment_shock_m_eur"] == 54.0 and bd["delay_carrying_m_eur"] == 42.0
    assert bd["total_capex_m_eur"] == 716.0  # includes 20m mitigation when present directly

    dc = evaluate_delay_and_capex(a)
    assert dc["engine_version"] == "delay-cost-v1" and dc["data_origin"] == "model"
    assert dc["risk"]["npv_m_eur"] < dc["baseline"]["npv_m_eur"]
    assert dc["mitigated"]["npv_m_eur"] > dc["risk"]["npv_m_eur"]
    assert dc["mitigation_analysis"]["recommended"] is True and dc["mitigation_analysis"]["benefit_cost_ratio"] > 1.0

    exp = evaluate_weighted_exposure(
        a,
        cases=[
            {"name": "calm", "weight": 0.5, "delay_months": 0, "equipment_price_shock_pct": 0},
            {"name": "stressed", "weight": 0.35, "delay_months": 12, "equipment_price_shock_pct": 20},
            {"name": "severe", "weight": 0.15, "delay_months": 24, "equipment_price_shock_pct": 30},
        ],
        weight_origin="user_assumption",
    )
    assert exp["expected_delta_npv_m_eur"] < 0 and exp["worst_case"]["name"] == "severe"
    assert exp["weight_origin"] == "user_assumption"
    # Regression check: unmitigated calm baseline must never inherit mitigation_cost_m_eur
    assert exp["cases"][0]["capex_overrun_m_eur"] == 0.0 and exp["cases"][0]["delta_npv_m_eur"] == 0.0
    # Regression check: mitigation never erodes negative equipment cost savings
    savings = evaluate_delay_and_capex({**a, "delay_months": 0, "equipment_price_shock_pct": -15})
    assert savings["mitigated"]["equipment_price_shock_pct"] == -15.0

    try:
        evaluate_weighted_exposure(a, cases=[{"name": "bad", "weight": 0.7}])
        assert False, "should reject weights not summing to 1.0"
    except ValueError:
        pass

    cmp = compare_scenarios([
        {"name": "Baseline", "assumptions": {"capex_m_eur": 600, "annual_revenue_m_eur": 85, "opex_m_eur_per_year": 12}},
        {"name": "Delayed", "assumptions": {"capex_m_eur": 600, "annual_revenue_m_eur": 85, "opex_m_eur_per_year": 12, "delay_months": 12, "delay_cost_m_eur_per_month": 3.5}},
    ])
    assert cmp["engine_version"] == "finance-v2" and cmp["scenarios"][1]["delta_vs_first"]["npv_m_eur"] < 0


def test_delay_v1_maps_permit_and_supply_signals_to_months():
    est = estimate_delay_from_radar({
        "permit_stage": {"value": "suspended", "label": "Permit suspended / works halted", "status": "confirmed"},
        "categories": [{"key": "permit_legal", "weight": 5.0}, {"key": "contractor_supply", "weight": 3.0}],
    })
    assert est["version"] == "delay-v1" and est["data_origin"] == "model"
    assert est["delay_months"]["base"] == 13 and est["delay_months"]["stressed"] == 21
    assert est["equipment_price_shock_pct"]["stressed"] == 18.0
    assert len(est["drivers"]) == 2

    quiet = estimate_delay_from_radar({"permit_stage": None, "categories": []})
    assert quiet["delay_months"]["base"] == 0 and quiet["delay_months"]["stressed"] == 6


def test_canonical_url_strips_tracking():
    assert canonical_url("https://Example.com/a/?utm_source=x&id=3#frag") == "https://example.com/a?id=3"


def test_minhash_detects_near_duplicates():
    a = "Helion Infrastructure Partners has agreed to acquire Voltaris Cables for 1.2 billion euros, the companies said on Monday."
    b = "Helion Infrastructure Partners has agreed to acquire Voltaris Cables for 1.2 billion euros, the companies said Monday."
    c = "The regulator opened a consultation on network tariffs for storage operators across the internal market."
    assert minhash_similarity(minhash(a), minhash(b)) > 0.55
    assert minhash_similarity(minhash(a), minhash(c)) < 0.3


def test_classification_handles_exit_and_future_in_force():
    assert classify.classify("Kestrel Offshore withdraws from the Belgian market")[0] == "market_entry"
    stage = classify.legal_stage("The network code will enter into force in 2027")
    assert stage != "in_force"


def test_department_insights_are_tailored(client, as_user):
    """Each department dashboard carries its own AI view: ranked for that team, with its role implications."""
    h = as_user("lukas.weber")
    me = client.get("/v1/auth/me", headers=h).json()
    ai = client.get(f"/v1/dashboards/{me['active_role']}?days=30", headers=h).json()["ai"]
    assert ai["version"] == "dept-insights-v1" and "no LLM" in ai["generated_by"]
    assert ai["headline"] and len(ai["questions"]) == 3
    assert all({"event_id", "so_what", "why"} <= set(i) for i in ai["insights"])
    other = client.get("/v1/dashboards/executive?days=30", headers=as_user("demo.presenter")).json()["ai"]
    assert other["department"] != ai["department"]
