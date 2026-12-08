
"""Regression tests for financial and economic risk analysis.

All figures are synthetic test assumptions.
No live APIs, LLM calls or database connections are required.
"""

import pytest

from app.finance.interface import (
    npv,
    irr,
    escalate_amount,
    evaluate_scenario_assumptions,
    calculate_system_impact,
    calculate_funding_requirements,
    calculate_deferred_benefits,
    calculate_risk_exposure,
    compare_mitigation,
)


def test_npv_and_irr():
    flows = [-100, 110]

    assert npv(0.10, flows) == pytest.approx(0)
    assert irr(flows) == pytest.approx(0.10)


def test_inflation_escalation():
    assert escalate_amount(1000, 3, 2) == pytest.approx(1060.9)


def test_forward_looking_valuation():
    assumptions = {
        "valuation_perspective": "forward_looking",
        "approved_capex_m_eur": 1000,
        "actual_capex_m_eur": 400,
        "remaining_capex_m_eur": 700,
        "incremental_capex_m_eur": 200,
        "remaining_construction_years": 2,
        "annual_revenue_m_eur": 120,
        "opex_m_eur_per_year": 20,
        "lifetime_years": 30,
        "discount_rate_pct": 6,
        "delay_months": 6,
        "delay_cost_m_eur_per_month": 2,
    }

    result = evaluate_scenario_assumptions(assumptions)
    budget = result["budget_exposure"]

    assert result["engine_version"] == "finance-v4"
    assert result["npv_m_eur"] == pytest.approx(376.3)
    assert budget["baseline_total_capex_m_eur"] == 1100
    assert budget["scenario_total_capex_m_eur"] == 1312
    assert budget["incremental_risk_capex_m_eur"] == 212
    assert budget["scenario_budget_variance_pct"] == pytest.approx(31.2)

    # Identical inputs must generate identical results.
    assert result == evaluate_scenario_assumptions(assumptions)


def test_system_impact_without_double_counting():
    baseline = {
        "hours": 168,
        "system_cost_meur": 10,
        "shed_mwh": 100,
    }

    scenario = {
        "hours": 168,
        "system_cost_meur": 14,
        "shed_mwh": 500,
    }

    result = calculate_system_impact(
        baseline,
        scenario,
        model_penalty_eur_mwh=3000,
        voll_eur_mwh=10000,
    )

    assert result["incremental_model_cost_m_eur"] == 4
    assert result["incremental_unserved_energy_mwh"] == 400
    assert result["embedded_penalty_m_eur"] == pytest.approx(1.2)
    assert result["incremental_non_shedding_cost_m_eur"] == pytest.approx(2.8)
    assert result["adjusted_economic_cost_m_eur"] == pytest.approx(6.8)


def test_deferred_benefits():
    result = calculate_deferred_benefits(10, 3, 6, 5)

    assert result["deferred_benefit_cost_m_eur"] == pytest.approx(
        0.6563008, abs=0.00001
    )


def test_funding_requirements():
    result = calculate_funding_requirements(200, 70)

    assert result["additional_debt_m_eur"] == 140
    assert result["additional_non_debt_funding_m_eur"] == 60


def test_invalid_funding_percentage():
    with pytest.raises(ValueError):
        calculate_funding_requirements(200, 150)


def test_expected_risk_exposure():
    scenarios = [
        {"name": "No disruption", "loss_m_eur": 0, "probability_pct": 50},
        {"name": "Moderate", "loss_m_eur": 50, "probability_pct": 30},
        {"name": "Severe", "loss_m_eur": 150, "probability_pct": 20},
    ]

    result = calculate_risk_exposure(
        scenarios,
        loss_basis="Project NPV loss",
    )

    assert result["expected_loss_m_eur"] == pytest.approx(45)
    assert result["maximum_loss_m_eur"] == 150


def test_unknown_probabilities():
    scenarios = [
        {"name": "Moderate", "loss_m_eur": 50},
        {"name": "Severe", "loss_m_eur": 150},
    ]

    result = calculate_risk_exposure(
        scenarios,
        loss_basis="Project NPV loss",
    )

    # Do not invent probabilities or expected losses.
    assert result["expected_loss_m_eur"] is None


def test_mitigation_decision():
    result = compare_mitigation(
        150, 60, 20,
        "Project NPV loss",
        30,
    )

    assert result["conditional_avoided_loss_m_eur"] == 90
    assert result["conditional_benefit_cost_ratio"] == pytest.approx(4.5)
    assert result["expected_net_benefit_m_eur"] == pytest.approx(7)
    assert result["break_even_probability_pct"] == pytest.approx(22.222222)
    assert result["financially_justified_on_expected_value"] is True
