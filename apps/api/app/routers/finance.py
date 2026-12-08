
"""API access to GRIDEYE's financial and economic risk calculations."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..auth.access import Principal
from ..auth.service import get_principal
from ..finance import interface as financial


router = APIRouter(tags=["finance"])


# ============================================================
# APPROVED FINANCIAL OPERATIONS
# ============================================================
# Explicitly register supported calculations.
#
# The frontend selects an operation and supplies its inputs.
# The financial module performs the actual calculations.
#
# Do not allow arbitrary Python functions to be executed
# through user or AI-generated requests.

OPERATIONS = {

    # Project expenditure and operating costs
    "capex": financial.calculate_capex_exposure,
    "operating-projection": financial.project_operating_amounts,

    # Financial valuation with macroeconomic assumptions
    "macro-valuation": financial.evaluate_with_macro_data,

    # Public macroeconomic data
    "inflation": financial.get_current_inflation,
    "inflation-forecast": financial.get_inflation_forecast,
    "policy-rate": financial.get_ecb_interest_rate,
    "borrowing-rate": financial.get_corporate_borrowing_rate,
    "construction-inflation": financial.get_construction_inflation,

    # System and economic consequences
    "system-impact": financial.calculate_system_impact,
    "deferred-benefits": financial.calculate_deferred_benefits,

    # Financing consequences
    "funding": financial.calculate_funding_requirements,
    "interest-exposure": financial.calculate_interest_exposure,
    "macro-financing": financial.evaluate_financing_with_macro_data,

    # Risk assessment and mitigation
    "risk-exposure": financial.calculate_risk_exposure,
    "mitigation": financial.compare_mitigation,
}


# ============================================================
# FINANCIAL ANALYSIS ENDPOINT
# ============================================================

@router.post("/finance/analysis/{operation}")
def financial_analysis(
    operation: str,
    body: dict,
    p: Principal = Depends(get_principal),
):
    # SECURITY:
    # Preserve the application's existing financial permissions.
    p.require("finance:calculate")

    calculation = OPERATIONS.get(operation)

    if calculation is None:
        raise HTTPException(
            status_code=404,
            detail="Unknown financial operation.",
        )

    # Validate common structured inputs before passing them
    # to the individual financial calculation functions.

    for key in ("assumptions", "baseline", "scenario"):
        if key in body and not isinstance(body[key], dict):
            raise HTTPException(
                status_code=422,
                detail=f"{key} must be an object.",
            )

    for key in ("country", "horizon", "loss_basis"):
        if key in body and not isinstance(body[key], str):
            raise HTTPException(
                status_code=422,
                detail=f"{key} must be a string.",
            )

    if "scenarios" in body:
        scenarios = body["scenarios"]

        if not isinstance(scenarios, list) or not all(
            isinstance(item, dict) for item in scenarios
        ):
            raise HTTPException(
                status_code=422,
                detail="Scenarios must be a list of objects.",
            )

    if (
        "use_hicp_opex_proxy" in body
        and not isinstance(body["use_hicp_opex_proxy"], bool)
    ):
        raise HTTPException(
            status_code=422,
            detail="use_hicp_opex_proxy must be a boolean.",
        )

    try:
        # Pass structured inputs directly to the approved function.
        # No financial mathematics is performed in the API router.
        return calculation(**body)

    except (TypeError, ValueError, OverflowError) as exc:
        # Missing or invalid financial assumptions.
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except (OSError, RuntimeError) as exc:
        # Upstream data or calculation service unavailable.
        # Do not silently substitute invented financial figures.
        raise HTTPException(
            status_code=503,
            detail=(
                "Financial analysis unavailable. "
                "Check data availability or provide explicit assumptions."
            ),
        ) from exc
