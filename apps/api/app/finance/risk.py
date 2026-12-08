
"""Financial risk exposure and mitigation analysis for GRIDEYE."""

import math

from .engine import _number

RISK_VERSION = "risk-v1"


# ============================================================
# FINANCIAL RISK SCENARIO COMPARISON
# ============================================================
# PURPOSE:
# Compare financial consequences across alternative outcomes.
#
# FINANCIAL RATIONALE:
# Emerging risks may have uncertain severity and duration.
# Comparing multiple scenarios allows decision-makers to
# understand the range of potential financial exposure.
#
# INPUTS:
# Each scenario contains:
# - name: descriptive scenario name
# - loss_m_eur: incremental loss in EUR million
# - probability_pct: optional probability from 0 to 100
#
# SIGN CONVENTION:
# Positive loss = adverse financial impact.
# Negative loss = financial improvement or benefit.
#
# IMPORTANT:
# All losses must use the same financial perspective,
# valuation date, comparison baseline and price basis.
#
# Probabilities must be explicitly supplied, mutually
# exclusive and collectively exhaustive.
# AI confidence scores are NOT event probabilities.
# ============================================================

def calculate_risk_exposure(
    scenarios: list[dict],
    loss_basis: str,
) -> dict:

    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("At least one scenario is required.")

    if not isinstance(loss_basis, str) or not loss_basis.strip():
        raise ValueError("A common loss basis is required.")

    results = []
    names = set()

    for scenario in scenarios:

        name = scenario.get("name")

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Each scenario requires a name.")

        name = name.strip()

        if name in names:
            raise ValueError("Scenario names must be unique.")

        names.add(name)

        loss = _number(
            scenario.get("loss_m_eur"),
            f"{name} financial loss"
        )

        probability = scenario.get("probability_pct")

        weighted_loss = None

        # Do not invent probabilities when unavailable.
        if probability is not None:

            probability = _number(
                probability,
                f"{name} probability",
                0
            )

            if probability > 100:
                raise ValueError(
                    "Probability cannot exceed 100%."
                )

            weighted_loss = loss * probability / 100

        results.append({
            "name": name,
            "loss_m_eur": loss,
            "probability_pct": probability,
            "weighted_loss_m_eur": weighted_loss,
        })

    # CONDITIONAL EXPOSURE:
    # Available even when no probabilities can be estimated.

    losses = [item["loss_m_eur"] for item in results]

    expected_loss = None
    probability_total = None

    supplied = [
        item["probability_pct"] is not None
        for item in results
    ]

    # Partial probability information cannot produce
    # a meaningful unconditional expected loss.
    if any(supplied) and not all(supplied):
        raise ValueError(
            "Supply probabilities for every scenario or none."
        )

    # EXPECTED LOSS:
    # Only calculate when complete probabilities exist.
    if all(supplied):

        probability_total = math.fsum(
            item["probability_pct"] for item in results
        )

        if not math.isclose(
            probability_total,
            100.0,
            rel_tol=0,
            abs_tol=0.000001,
        ):
            raise ValueError(
                "Scenario probabilities must sum to 100%."
            )

        expected_loss = math.fsum(
            item["weighted_loss_m_eur"]
            for item in results
        )

    return {
        "model_version": RISK_VERSION,
        "loss_basis": loss_basis,
        "scenario_count": len(results),
        "minimum_loss_m_eur": min(losses),
        "maximum_loss_m_eur": max(losses),
        "exposure_range_m_eur": max(losses) - min(losses),
        "expected_loss_m_eur": expected_loss,
        "probability_total_pct": probability_total,
        "probability_weighted": all(supplied),
        "scenarios": results,
        "assumption": (
            "Scenarios use a common financial baseline "
            "and loss measurement basis."
        ),
    }


# ============================================================
# RISK MITIGATION COST-BENEFIT ANALYSIS
# ============================================================
# PURPOSE:
# Evaluate the financial value of a risk mitigation measure.
#
# FINANCIAL RATIONALE:
# Mitigation requires expenditure but may reduce the losses
# associated with an emerging infrastructure risk.
#
# INPUTS:
# - Loss without mitigation if the risk occurs
# - Residual loss with mitigation if the risk occurs
# - Cost of implementing the mitigation
# - Optional probability of the risk occurring
#
# ASSUMPTIONS:
# Mitigation expenditure is incurred regardless of whether
# the adverse event occurs.
#
# This model assumes mitigation reduces event severity,
# not the probability of the event occurring.
#
# All amounts must use the same valuation date and financial
# perspective. Mitigation cost must not already be included
# in the residual loss.
# ============================================================

def compare_mitigation(
    unmitigated_loss_m_eur: float,
    residual_loss_m_eur: float,
    mitigation_cost_m_eur: float,
    loss_basis: str,
    probability_pct: float | None = None,
) -> dict:

    if not isinstance(loss_basis, str) or not loss_basis.strip():
        raise ValueError("A common loss basis is required.")

    original_loss = _number(
        unmitigated_loss_m_eur,
        "unmitigated loss",
        0
    )

    residual_loss = _number(
        residual_loss_m_eur,
        "residual loss",
        0
    )

    mitigation_cost = _number(
        mitigation_cost_m_eur,
        "mitigation cost",
        0
    )

    # CONDITIONAL BENEFIT:
    # Financial losses avoided if the adverse event occurs.
    avoided_loss = original_loss - residual_loss

    conditional_net_benefit = (
        avoided_loss - mitigation_cost
    )

    # BENEFIT-COST RATIO:
    # Only meaningful when mitigation has a positive cost.
    benefit_cost_ratio = (
        avoided_loss / mitigation_cost
        if mitigation_cost > 0
        else None
    )

    # BREAK-EVEN PROBABILITY:
    # Minimum event probability at which expected avoided
    # losses equal the mitigation expenditure.
    #
    # A value above 100% indicates that break-even cannot
    # be reached under the supplied assumptions.

    break_even_probability = (
        mitigation_cost / avoided_loss * 100
        if avoided_loss > 0
        else None
    )

    expected_loss_without = None
    expected_cost_with = None
    expected_net_benefit = None

    # EXPECTED BENEFIT:
    # Only calculate when an explicit probability is supplied.
    if probability_pct is not None:

        probability_pct = _number(
            probability_pct,
            "event probability",
            0
        )

        if probability_pct > 100:
            raise ValueError(
                "Probability cannot exceed 100%."
            )

        probability = probability_pct / 100

        expected_loss_without = (
            original_loss * probability
        )

        expected_cost_with = (
            mitigation_cost
            + residual_loss * probability
        )

        expected_net_benefit = (
            expected_loss_without
            - expected_cost_with
        )

    return {
        "model_version": RISK_VERSION,
        "loss_basis": loss_basis,

        "unmitigated_loss_m_eur": original_loss,
        "residual_loss_m_eur": residual_loss,
        "mitigation_cost_m_eur": mitigation_cost,

        "conditional_avoided_loss_m_eur": avoided_loss,

        "conditional_net_benefit_m_eur": (
            conditional_net_benefit
        ),

        "conditional_benefit_cost_ratio": (
            benefit_cost_ratio
        ),

        "break_even_probability_pct": (
            break_even_probability
        ),

        "probability_pct": probability_pct,

        "expected_loss_without_mitigation_m_eur": (
            expected_loss_without
        ),

        "expected_cost_with_mitigation_m_eur": (
            expected_cost_with
        ),

        "expected_net_benefit_m_eur": (
            expected_net_benefit
        ),

        "financially_justified_on_expected_value": (
            None if expected_net_benefit is None
            else expected_net_benefit > 0
        ),

        "assumption": (
            "Mitigation reduces event severity. "
            "Mitigation cost is incurred regardless "
            "of event occurrence."
        ),
    }
