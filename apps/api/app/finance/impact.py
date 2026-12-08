
"""Deterministic economic impact calculations for GRIDEYE."""

from .engine import _number

IMPACT_VERSION = "impact-v1"


# ============================================================
# ELECTRICITY SYSTEM ECONOMIC IMPACT
# ============================================================
# PURPOSE:
# Compare baseline and disrupted electricity system scenarios.
#
# FINANCIAL RATIONALE:
# Infrastructure disruptions can increase system operating
# costs and result in electricity demand not being served.
#
# DATA REQUIREMENTS:
# Baseline and scenario simulation outputs from PyPSA.
# Both must cover the same period and geographical scope.
#
# VoLL = Value of Lost Load, expressed in EUR/MWh.
# It measures the economic value of electricity not supplied.
#
# IMPORTANT:
# PyPSA's objective already contains a load-shedding penalty.
# Remove that penalty before applying a separate VoLL estimate
# to avoid double counting.
#
# LIMITATION:
# System-wide economic costs are not necessarily financial
# losses incurred directly by Elia.
# ============================================================

def calculate_system_impact(
    baseline: dict,
    scenario: dict,
    model_penalty_eur_mwh: float,
    voll_eur_mwh: float | None = None,
) -> dict:

    # VALIDATION:
    # Scenarios must cover comparable simulation horizons.
    base_hours = _number(
        baseline.get("hours"), "baseline hours", 1
    )

    scenario_hours = _number(
        scenario.get("hours"), "scenario hours", 1
    )

    if base_hours != scenario_hours:
        raise ValueError(
            "Simulation durations must match."
        )

    # Retrieve modelled system costs in EUR million.
    base_cost = _number(
        baseline.get("system_cost_meur"),
        "baseline system cost"
    )

    scenario_cost = _number(
        scenario.get("system_cost_meur"),
        "scenario system cost"
    )

    # Retrieve unserved electricity in MWh.
    base_shed = _number(
        baseline.get("shed_mwh"),
        "baseline unserved energy", 0
    )

    scenario_shed = _number(
        scenario.get("shed_mwh"),
        "scenario unserved energy", 0
    )

    penalty = _number(
        model_penalty_eur_mwh,
        "model load-shedding penalty", 0
    )

    # CALCULATION:
    # Identify the incremental consequences of the scenario.
    delta_cost = scenario_cost - base_cost
    delta_shed = scenario_shed - base_shed

    # Calculate the penalty already embedded in the model.
    embedded_penalty = (
        delta_shed * penalty / 1_000_000
    )

    # Remove the existing penalty before revaluing lost load.
    non_shedding_cost = delta_cost - embedded_penalty

    societal_cost = None
    adjusted_economic_cost = None

    # Only calculate societal losses when a suitable
    # Value of Lost Load assumption is available.
    if voll_eur_mwh is not None:

        voll = _number(
            voll_eur_mwh,
            "value of lost load", 0
        )

        societal_cost = (
            delta_shed * voll / 1_000_000
        )

        adjusted_economic_cost = (
            non_shedding_cost + societal_cost
        )

    return {
        "model_version": IMPACT_VERSION,
        "simulation_hours": base_hours,
        "baseline_system_cost_m_eur": base_cost,
        "scenario_system_cost_m_eur": scenario_cost,
        "incremental_model_cost_m_eur": delta_cost,
        "incremental_unserved_energy_mwh": delta_shed,
        "embedded_penalty_m_eur": embedded_penalty,
        "incremental_non_shedding_cost_m_eur": non_shedding_cost,
        "incremental_societal_loss_m_eur": societal_cost,
        "adjusted_economic_cost_m_eur": adjusted_economic_cost,
        "voll_eur_mwh": voll_eur_mwh,
        "model_penalty_eur_mwh": penalty,
        "perspective": "system-wide economic impact",
    }

# ============================================================
# ECONOMIC COST OF DELAYED INFRASTRUCTURE BENEFITS
# ============================================================
# PURPOSE:
# Calculate the reduction in present value of economic
# benefits caused by postponing an infrastructure project.
#
# ECONOMIC RATIONALE:
# Delayed infrastructure can postpone congestion savings,
# market efficiency improvements and reliability benefits.
#
# DATA REQUIREMENTS:
# Annual economic benefits, expected operating lifetime,
# planned commissioning date and additional delay duration.
#
# Potential sources:
# - ENTSO-E project cost-benefit assessments
# - Internal infrastructure investment assessments
# - Comparable PyPSA baseline and investment simulations
#
# ASSUMPTIONS:
# Annual benefits remain constant.
# Benefits are received at the end of each operating year.
# The entire benefit stream is postponed, not shortened.
#
# LIMITATIONS:
# This is an economic cost, not necessarily a financial
# loss incurred by Elia.
# Do not add benefits already captured in another assessment.
# ============================================================

def calculate_deferred_benefits(
    annual_benefit_m_eur: float,
    lifetime_years: int,
    delay_months: float,
    discount_rate_pct: float,
    planned_commissioning_years: float = 0.0,
) -> dict:

    # VALIDATION:
    # Ensure all required economic inputs are available.
    benefit = _number(
        annual_benefit_m_eur, "annual economic benefit", 0
    )

    life = _number(
        lifetime_years, "operating lifetime", 1
    )

    if not life.is_integer() or life > 150:
        raise ValueError(
            "Lifetime must be a whole number of years, "
            "between 1 and 150."
        )

    delay = _number(
        delay_months, "delay months", 0
    ) / 12

    commissioning = _number(
        planned_commissioning_years,
        "planned commissioning time", 0
    )

    rate = _number(
        discount_rate_pct, "discount rate"
    ) / 100

    if rate <= -1:
        raise ValueError(
            "Discount rate must be greater than -100%."
        )

    # BASELINE:
    # Present value of benefits without the new delay.
    baseline_pv = sum(
        benefit / (1 + rate) ** (commissioning + year)
        for year in range(1, int(life) + 1)
    )

    # SCENARIO:
    # Discount the same benefits at their postponed dates.
    delayed_pv = sum(
        benefit / (1 + rate) ** (
            commissioning + delay + year
        )
        for year in range(1, int(life) + 1)
    )

    # ECONOMIC IMPACT:
    # Reduction in value attributable to the delay.
    deferred_benefit_cost = baseline_pv - delayed_pv

    return {
        "model_version": IMPACT_VERSION,
        "annual_benefit_m_eur": benefit,
        "delay_months": delay_months,
        "baseline_benefits_pv_m_eur": baseline_pv,
        "delayed_benefits_pv_m_eur": delayed_pv,
        "deferred_benefit_cost_m_eur": deferred_benefit_cost,
        "discount_rate_pct": discount_rate_pct,
        "perspective": "system-wide economic impact",
        "assumption": "constant benefits with unchanged operating lifetime",
    }
