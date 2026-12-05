"""Pure unit tests: deterministic engines and text analytics (no database)."""

from app.finance.engine import evaluate_scenario_assumptions, irr, npv
from app.intel import classify
from app.intel.text import canonical_url, minhash, minhash_similarity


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
