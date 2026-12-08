
"""Central public financial interface for GRIDEYE.

This module provides one documented import location for
financial calculations and economic data retrieval.

Used by:
- AI risk and scenario generation
- Backend API endpoints
- Financial dashboard integrations

Conventions:
- Monetary amounts are in EUR million unless specified.
- Rates ending in _pct are percentages.
- Rate shocks ending in _pp are percentage points.
- Positive losses represent adverse financial impacts.
- Missing data must not be silently replaced with zero.

The underlying modules remain independently reusable.
"""

# ============================================================
# PROJECT FINANCE AND INVESTMENT VALUATION
# ============================================================

from .engine import (
    npv,
    irr,
    payback_year,
    escalate_amount,
    calculate_capex_exposure,
    project_operating_amounts,
    cash_flows,
    cash_flow_schedule,
    evaluate_scenario_assumptions,
    sensitivity,
)

# ============================================================
# MACROECONOMIC DATA AND FORECASTS
# ============================================================

from .macro_data import (
    get_current_inflation,
    get_inflation_forecast,
    get_ecb_interest_rate,
    get_corporate_borrowing_rate,
    get_construction_inflation,
    evaluate_with_macro_data,
)

# ============================================================
# ELECTRICITY SYSTEM ECONOMIC IMPACT
# ============================================================

from .impact import (
    calculate_system_impact,
    calculate_deferred_benefits,
)

# ============================================================
# FINANCING AND INTEREST EXPOSURE
# ============================================================

from .financing import (
    calculate_funding_requirements,
    calculate_interest_exposure,
    evaluate_financing_with_macro_data,
)

# ============================================================
# RISK EXPOSURE AND MITIGATION DECISIONS
# ============================================================

from .risk import (
    calculate_risk_exposure,
    compare_mitigation,
)

# ============================================================
# PUBLIC FUNCTION DIRECTORY
# ============================================================
# Explicitly identify supported public financial functions.
# Internal helpers and cache-management functions are excluded.

__all__ = [
    # Project finance
    "npv",
    "irr",
    "payback_year",
    "escalate_amount",
    "calculate_capex_exposure",
    "project_operating_amounts",
    "cash_flows",
    "cash_flow_schedule",
    "evaluate_scenario_assumptions",
    "sensitivity",

    # Macroeconomic data
    "get_current_inflation",
    "get_inflation_forecast",
    "get_ecb_interest_rate",
    "get_corporate_borrowing_rate",
    "get_construction_inflation",
    "evaluate_with_macro_data",

    # Economic impact
    "calculate_system_impact",
    "calculate_deferred_benefits",

    # Financing
    "calculate_funding_requirements",
    "calculate_interest_exposure",
    "evaluate_financing_with_macro_data",

    # Risk assessment
    "calculate_risk_exposure",
    "compare_mitigation",
]
