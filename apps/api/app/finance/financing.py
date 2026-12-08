
"""Debt financing and interest rate exposure for GRIDEYE."""

from .engine import _number

FINANCING_VERSION = "financing-v1"


# ============================================================
# ADDITIONAL FUNDING REQUIREMENTS
# ============================================================
# PURPOSE:
# Estimate how additional project expenditure may be funded
# through debt and non-debt financing.
#
# FINANCIAL RATIONALE:
# Infrastructure cost overruns increase funding requirements,
# but not all additional expenditure is necessarily debt-funded.
#
# UNITS:
# Monetary amounts: EUR million.
# Debt funding share: percentage between 0 and 100.
#
# LIMITATION:
# Non-debt funding may include equity, retained earnings,
# grants or other available funding sources.
# ============================================================

def calculate_funding_requirements(
    additional_expenditure_m_eur: float,
    debt_funding_pct: float,
) -> dict:

    expenditure = _number(
        additional_expenditure_m_eur,
        "additional expenditure", 0
    )

    debt_share = _number(
        debt_funding_pct,
        "debt funding percentage", 0
    )

    if debt_share > 100:
        raise ValueError(
            "Debt funding percentage cannot exceed 100."
        )

    additional_debt = expenditure * debt_share / 100

    non_debt_funding = expenditure - additional_debt

    return {
        "model_version": FINANCING_VERSION,
        "additional_expenditure_m_eur": expenditure,
        "debt_funding_pct": debt_share,
        "additional_debt_m_eur": additional_debt,
        "additional_non_debt_funding_m_eur": non_debt_funding,
    }


# ============================================================
# INTEREST RATE AND ADDITIONAL DEBT EXPOSURE
# ============================================================
# PURPOSE:
# Compare baseline and scenario interest expenditure.
#
# FINANCIAL RATIONALE:
# Emerging infrastructure risks can increase financing costs
# through higher borrowing requirements or interest rates.
#
# Existing fixed-rate debt remains unchanged unless refinanced.
# Floating-rate debt may be exposed to interest rate increases.
# New borrowing is exposed to its applicable borrowing rate.
#
# INPUT SOURCES:
# - Internal financing and debt records
# - Company annual reports
# - ECB corporate borrowing benchmarks
# - User-defined financing scenarios
#
# ASSUMPTIONS:
# Debt balances remain constant throughout the assessment.
# Interest is calculated using simple annual interest.
# Rate changes apply throughout the specified exposure period.
#
# LIMITATIONS:
# Excludes principal repayments, fees, hedging, tax effects
# and detailed debt drawdown or refinancing schedules.
#
# This is a separate financing assessment. Do not automatically
# deduct interest from our unlevered project NPV.
# ============================================================

def calculate_interest_exposure(
    existing_fixed_debt_m_eur: float,
    existing_fixed_rate_pct: float,
    existing_floating_debt_m_eur: float,
    baseline_floating_rate_pct: float,
    scenario_floating_rate_pct: float,
    baseline_new_debt_m_eur: float,
    baseline_new_rate_pct: float,
    scenario_new_debt_m_eur: float,
    scenario_new_rate_pct: float,
    exposure_months: float = 12,
) -> dict:

    # VALIDATION:
    # Validate debt balances, interest rates and duration.

    fixed_debt = _number(
        existing_fixed_debt_m_eur, "fixed debt", 0
    )

    fixed_rate = _number(
        existing_fixed_rate_pct, "fixed interest rate"
    ) / 100

    floating_debt = _number(
        existing_floating_debt_m_eur, "floating debt", 0
    )

    base_floating_rate = _number(
        baseline_floating_rate_pct,
        "baseline floating rate"
    ) / 100

    risk_floating_rate = _number(
        scenario_floating_rate_pct,
        "scenario floating rate"
    ) / 100

    base_new_debt = _number(
        baseline_new_debt_m_eur,
        "baseline new debt", 0
    )

    risk_new_debt = _number(
        scenario_new_debt_m_eur,
        "scenario new debt", 0
    )

    base_new_rate = _number(
        baseline_new_rate_pct,
        "baseline new borrowing rate"
    ) / 100

    risk_new_rate = _number(
        scenario_new_rate_pct,
        "scenario new borrowing rate"
    ) / 100

    months = _number(
        exposure_months, "exposure months", 0
    )

    years = months / 12

    # FIXED-RATE DEBT:
    # Interest remains identical across both scenarios.

    fixed_interest = fixed_debt * fixed_rate * years

    # FLOATING-RATE DEBT:
    # Existing floating-rate balances may reprice.

    base_floating_interest = (
        floating_debt * base_floating_rate * years
    )

    risk_floating_interest = (
        floating_debt * risk_floating_rate * years
    )

    # NEW DEBT:
    # Both borrowing amounts and borrowing rates may change.

    base_new_interest = (
        base_new_debt * base_new_rate * years
    )

    risk_new_interest = (
        risk_new_debt * risk_new_rate * years
    )

    # TOTAL BASELINE AND SCENARIO FINANCING COSTS

    baseline_interest = (
        fixed_interest
        + base_floating_interest
        + base_new_interest
    )

    scenario_interest = (
        fixed_interest
        + risk_floating_interest
        + risk_new_interest
    )

    # DECOMPOSITION:
    # Separate additional borrowing from higher borrowing rates.
    #
    # The volume effect uses the baseline borrowing rate.
    # The rate effect uses the scenario borrowing balance.
    # Together they explain the entire change in new debt interest.

    borrowing_volume_effect = (
        (risk_new_debt - base_new_debt)
        * base_new_rate
        * years
    )

    borrowing_rate_effect = (
        risk_new_debt
        * (risk_new_rate - base_new_rate)
        * years
    )

    floating_rate_effect = (
        risk_floating_interest - base_floating_interest
    )

    return {
        "model_version": FINANCING_VERSION,
        "exposure_months": months,
        "fixed_debt_interest_m_eur": fixed_interest,

        "baseline": {
            "floating_interest_m_eur": base_floating_interest,
            "new_debt_interest_m_eur": base_new_interest,
            "total_interest_m_eur": baseline_interest,
        },

        "scenario": {
            "floating_interest_m_eur": risk_floating_interest,
            "new_debt_interest_m_eur": risk_new_interest,
            "total_interest_m_eur": scenario_interest,
        },

        "additional_debt_m_eur": (
            risk_new_debt - base_new_debt
        ),

        "incremental_interest_m_eur": (
            scenario_interest - baseline_interest
        ),

        "interest_cost_drivers": {
            "additional_borrowing_m_eur": borrowing_volume_effect,
            "new_borrowing_rate_change_m_eur": borrowing_rate_effect,
            "floating_rate_change_m_eur": floating_rate_effect,
        },

        "perspective": "financing cash expenditure",

        "assumption": (
            "Constant debt balances and simple interest "
            "throughout the exposure period."
        ),
    }

# ============================================================
# AUTOMATIC FINANCING BENCHMARK INTEGRATION
# ============================================================
# PURPOSE:
# Connect live corporate borrowing benchmarks to the
# deterministic interest exposure model.
#
# FINANCIAL RATIONALE:
# Company-specific borrowing rates take priority.
# Where unavailable, use a geographical corporate borrowing
# benchmark as an illustrative approximation.
#
# SCENARIO DESIGN:
# Interest rate shocks are expressed in percentage points.
# Example: 4.1% + 1 percentage point = 5.1%.
#
# LIMITATIONS:
# Corporate borrowing benchmarks are not Elia's actual
# financing costs or forecasts of future interest rates.
#
# Rate shocks must be explicitly supplied rather than
# automatically inferred from an AI-generated risk score.
# ============================================================

def evaluate_financing_with_macro_data(
    assumptions: dict,
    country: str = "BE",
    new_borrowing_shock_pp: float = 0.0,
    floating_rate_shock_pp: float = 0.0,
) -> dict:

    from .macro_data import get_corporate_borrowing_rate

    # Preserve the original scenario assumptions.
    resolved = dict(assumptions)

    macro_data = {}
    warnings = []

    new_shock = _number(
        new_borrowing_shock_pp,
        "new borrowing rate shock"
    )

    floating_shock = _number(
        floating_rate_shock_pp,
        "floating rate shock"
    )

    # BASELINE BORROWING RATE:
    # Retrieve the corporate benchmark only when a specific
    # baseline borrowing rate has not been supplied.

    if "baseline_new_rate_pct" not in resolved:

        benchmark = get_corporate_borrowing_rate(country)

        resolved["baseline_new_rate_pct"] = (
            benchmark["value_pct"]
        )

        macro_data["corporate_borrowing_rate"] = benchmark

        warnings.append(
            "Corporate borrowing benchmark used instead "
            "of a company-specific borrowing rate."
        )

    # SCENARIO BORROWING RATE:
    # Preserve an explicitly supplied scenario rate.
    # Otherwise, apply the specified percentage-point shock.

    if "scenario_new_rate_pct" not in resolved:

        resolved["scenario_new_rate_pct"] = (
            _number(
                resolved["baseline_new_rate_pct"],
                "baseline borrowing rate"
            )
            + new_shock
        )

    # FLOATING-RATE EXPOSURE:
    # Existing floating-rate debt must use its own
    # baseline rate rather than a new borrowing benchmark.

    if "scenario_floating_rate_pct" not in resolved:

        resolved["scenario_floating_rate_pct"] = (
            _number(
                resolved["baseline_floating_rate_pct"],
                "baseline floating rate"
            )
            + floating_shock
        )

    # CALCULATION:
    # Reuse the deterministic financing engine.

    result = calculate_interest_exposure(**resolved)

    # DATA QUALITY:
    # Expose cache warnings in the main financial assessment
    # so the application can communicate them to the user.

    for indicator, observation in macro_data.items():

        if observation.get("cache_warning"):
            warnings.append(
                f"{indicator}: {observation['cache_warning']}"
            )
    # TRACEABILITY:
    # Preserve the rates and sources used in the assessment.

    result["resolved_inputs"] = resolved
    result["macro_data"] = macro_data
    result["macro_warnings"] = warnings

    return result
