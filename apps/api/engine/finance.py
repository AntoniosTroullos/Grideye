"""Deterministic delay-cost and financial comparison engine (`delay-cost-v1`, TASKS.md T5.2).

Model: unlevered, pre-tax, nominal, annual cash flows. CAPEX is spread evenly over
`construction_years` (years 0..n-1); operations run for `lifetime_years` after construction
plus `ceil(delay_months / 12)` delay years. Equipment price shocks scale the equipment share
of CAPEX; monthly delay carrying cost adds `delay_months * delay_cost_m_eur_per_month`.

Rules (CLAUDE.md §7 & §11):
* Stateless, deterministic Python only — no LLM arithmetic, no invented probabilities.
* Expected exposure `Σ w_i * ΔNPV_i` is computed ONLY when the caller passes explicit user
  weights summing to 1.0 (weights not summing to 1.0 are rejected with HTTP 422).
* Exact discounted present value of mitigation spend is used for BCR so
  `benefit_cost_ratio > 1.0` holds if and only if `net_npv_gain_m_eur > 0`.
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from engine.delay import KIND_SCREENING_DEFAULTS, ProjectKind
from engine.models import (
    ILLUSTRATIVE_SCREENING_DEFAULT,
    SOURCE_REQUEST,
    Assumption,
    EngineResponse,
)

FINANCE_MODEL_VERSION = "delay-cost-v1"
EXCLUSIONS: tuple[str, ...] = (
    "taxes",
    "debt / financing structure",
    "terminal value",
    "regulatory true-ups and allowed-revenue mechanics",
    "inflation (except explicit revenue escalation)",
)


class WeightedCaseInput(BaseModel):
    """One user-weighted scenario case for expected financial exposure."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    weight: float = Field(ge=0.0, le=1.0, description="Explicit user weight in [0, 1].")
    delay_months: float = Field(default=0.0, ge=0.0, le=72.0)
    equipment_price_shock_pct: float = Field(default=0.0, ge=-50.0, le=200.0)
    disruption_cost_m_eur: float = Field(default=0.0, ge=0.0, le=5000.0)
    reason: str = Field(default="", max_length=300)


class FinanceCompareRequest(BaseModel):
    """Input payload for POST /v1/finance/compare (`delay-cost-v1`)."""

    model_config = ConfigDict(extra="forbid")

    project_kind: ProjectKind = Field(
        default="onshore_line",
        description="Asset class used for illustrative defaults when financial fields are omitted.",
    )
    capex_m_eur: float | None = Field(default=None, gt=0.0, le=50000.0)
    annual_revenue_m_eur: float | None = Field(default=None, ge=0.0, le=10000.0)
    opex_m_eur_per_year: float | None = Field(default=None, ge=0.0, le=5000.0)
    lifetime_years: int | None = Field(default=None, ge=1, le=60)
    discount_rate_pct: float | None = Field(default=None, ge=0.1, le=30.0)
    construction_years: int | None = Field(default=None, ge=1, le=15)
    revenue_escalation_pct: float = Field(default=0.0, ge=-5.0, le=15.0)
    equipment_share_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    delay_months: float = Field(default=0.0, ge=0.0, le=72.0)
    delay_cost_m_eur_per_month: float | None = Field(default=None, ge=0.0, le=100.0)
    equipment_price_shock_pct: float = Field(default=0.0, ge=-50.0, le=200.0)
    disruption_cost_m_eur: float = Field(default=0.0, ge=0.0, le=5000.0)
    mitigation_cost_m_eur: float | None = Field(default=None, ge=0.0, le=5000.0)
    mitigation_delay_reduction_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    mitigation_equip_reduction_pct: float = Field(default=35.0, ge=0.0, le=100.0)
    weighted_cases: list[WeightedCaseInput] | None = Field(
        default=None,
        min_length=1,
        max_length=10,
        description="Optional explicit user-weighted cases (weights must sum to 1.0).",
    )
    weight_origin: str = Field(
        default="user_assumption",
        min_length=1,
        max_length=80,
        description="Provenance label for caller-supplied weights (never LLM-invented).",
    )

    @model_validator(mode="after")
    def _validate_weights(self) -> FinanceCompareRequest:
        if self.weighted_cases is not None:
            w_sum = sum(c.weight for c in self.weighted_cases)
            if abs(w_sum - 1.0) > 1e-4:
                msg = f"Scenario weights must sum to 1.0 (got {w_sum:.4f})."
                raise ValueError(msg)
        return self


class CapexBreakdown(BaseModel):
    """Explicit CAPEX decomposition in EUR m."""

    model_config = ConfigDict(extra="forbid")

    baseline_capex_m_eur: float
    equipment_shock_m_eur: float
    delay_carrying_m_eur: float
    mitigation_cost_m_eur: float
    total_capex_m_eur: float
    overrun_m_eur: float
    overrun_pct: float


class ScenarioOutcome(BaseModel):
    """Financial summary for one evaluated case."""

    model_config = ConfigDict(extra="forbid")

    label: str
    delay_months: float
    equipment_price_shock_pct: float
    disruption_cost_m_eur: float
    npv_m_eur: float
    irr_pct: float | None
    payback_years: float | None
    total_capex_m_eur: float
    capex_breakdown: CapexBreakdown
    cash_flows_m_eur: list[float]


class RiskDelta(BaseModel):
    """Unmitigated risk case minus on-schedule baseline."""

    model_config = ConfigDict(extra="forbid")

    npv_m_eur: float
    npv_loss_m_eur: float
    irr_pct_points: float | None
    capex_overrun_m_eur: float
    overrun_pct: float
    delay_carrying_m_eur: float
    equipment_shock_m_eur: float


class MitigationAnalysis(BaseModel):
    """Discounted mitigation cost-benefit evaluation."""

    model_config = ConfigDict(extra="forbid")

    mitigation_cost_m_eur: float
    pv_mitigation_cost_m_eur: float
    delay_reduction_pct: float
    equip_reduction_pct: float
    avoided_npv_loss_m_eur: float
    net_npv_gain_m_eur: float
    benefit_cost_ratio: float | None
    recommended: bool
    reason: str


class WeightedCaseOutcome(BaseModel):
    """Evaluated outcome for one user-weighted exposure case."""

    model_config = ConfigDict(extra="forbid")

    name: str
    weight: float
    delay_months: float
    equipment_price_shock_pct: float
    npv_m_eur: float
    delta_npv_m_eur: float
    capex_overrun_m_eur: float
    reason: str


class WorstCaseSummary(BaseModel):
    """Downside case with the lowest ΔNPV among weighted cases."""

    model_config = ConfigDict(extra="forbid")

    name: str
    delta_npv_m_eur: float
    capex_overrun_m_eur: float


class WeightedExposure(BaseModel):
    """Explicit user-weight expected financial exposure (Σ w_i * ΔNPV_i)."""

    model_config = ConfigDict(extra="forbid")

    weight_origin: str
    weight_note: str
    baseline_npv_m_eur: float
    expected_npv_m_eur: float
    expected_delta_npv_m_eur: float
    expected_capex_overrun_m_eur: float
    worst_case: WorstCaseSummary
    cases: list[WeightedCaseOutcome]


class SensitivityPoint(BaseModel):
    """One deterministic NPV sensitivity perturbation."""

    model_config = ConfigDict(extra="forbid")

    variable: Literal[
        "capex_m_eur",
        "annual_revenue_m_eur",
        "opex_m_eur_per_year",
        "discount_rate_pct",
    ]
    change_pct: int | None = None
    change_pct_points: float | None = None
    npv_m_eur: float


class FinanceCompareResponse(EngineResponse):
    """Response of POST /v1/finance/compare (`delay-cost-v1`)."""

    model_config = ConfigDict(extra="forbid")

    model_version: str = Field(default=FINANCE_MODEL_VERSION)
    inputs_hash: str
    capex_breakdown: CapexBreakdown
    baseline: ScenarioOutcome
    unmitigated: ScenarioOutcome
    mitigated: ScenarioOutcome
    delta_unmitigated_vs_baseline: RiskDelta
    mitigation_analysis: MitigationAnalysis
    weighted_exposure: WeightedExposure | None = None
    sensitivity: list[SensitivityPoint]
    exclusions: list[str]


def npv(rate: float, flows: list[float]) -> float:
    """Net present value of annual cash flows at `rate` (decimal, e.g. 0.065)."""
    return sum(cf / ((1.0 + rate) ** t) for t, cf in enumerate(flows))


def irr(flows: list[float], lo: float = -0.99, hi: float = 1.0, iters: int = 200) -> float | None:
    """Bisection IRR; returns None if cash flows do not change sign or no root exists in range."""
    if not (any(f < 0.0 for f in flows) and any(f > 0.0 for f in flows)):
        return None
    f_lo, f_hi = npv(lo, flows), npv(hi, flows)
    if f_lo * f_hi > 0.0:
        return None
    for _ in range(iters):
        mid = (lo + hi) / 2.0
        f_mid = npv(mid, flows)
        if abs(f_mid) < 1e-9:
            return mid
        if f_lo * f_mid < 0.0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2.0


def payback_year(flows: list[float]) -> float | None:
    """Simple undiscounted payback year (linear interpolation within the crossover year)."""
    cum = 0.0
    for t, cf in enumerate(flows):
        prev = cum
        cum += cf
        if cum >= 0.0 and t > 0 and cf > 0.0:
            return round(t - 1 + (-prev / cf), 2)
    return None


def _capex_breakdown(
    *,
    capex_m_eur: float,
    equipment_share_pct: float,
    equipment_price_shock_pct: float,
    delay_months: float,
    delay_cost_m_eur_per_month: float,
    mitigation_cost_m_eur: float,
) -> CapexBreakdown:
    equip_shock = capex_m_eur * (equipment_share_pct / 100.0) * (equipment_price_shock_pct / 100.0)
    delay_carrying = delay_months * delay_cost_m_eur_per_month
    total = capex_m_eur + equip_shock + delay_carrying + mitigation_cost_m_eur
    overrun = total - capex_m_eur
    overrun_pct = (overrun / capex_m_eur * 100.0) if capex_m_eur > 0.0 else 0.0
    return CapexBreakdown(
        baseline_capex_m_eur=round(capex_m_eur, 2),
        equipment_shock_m_eur=round(equip_shock, 2),
        delay_carrying_m_eur=round(delay_carrying, 2),
        mitigation_cost_m_eur=round(mitigation_cost_m_eur, 2),
        total_capex_m_eur=round(total, 2),
        overrun_m_eur=round(overrun, 2),
        overrun_pct=round(overrun_pct, 1),
    )


def _cash_flows(
    *,
    total_capex_m_eur: float,
    construction_years: int,
    delay_months: float,
    lifetime_years: int,
    annual_revenue_m_eur: float,
    opex_m_eur_per_year: float,
    revenue_escalation_pct: float,
) -> list[float]:
    build = max(1, construction_years)
    delay_years = math.ceil(delay_months / 12.0) if delay_months > 0.0 else 0
    esc = revenue_escalation_pct / 100.0
    flows: list[float] = [-total_capex_m_eur / build for _ in range(build)] + [0.0] * delay_years
    for y in range(lifetime_years):
        flows.append(annual_revenue_m_eur * ((1.0 + esc) ** y) - opex_m_eur_per_year)
    return flows


def _eval_case(
    *,
    label: str,
    capex_m_eur: float,
    annual_revenue_m_eur: float,
    opex_m_eur_per_year: float,
    lifetime_years: int,
    discount_rate_pct: float,
    construction_years: int,
    revenue_escalation_pct: float,
    equipment_share_pct: float,
    delay_months: float,
    delay_cost_m_eur_per_month: float,
    equipment_price_shock_pct: float,
    disruption_cost_m_eur: float,
    mitigation_cost_m_eur: float,
) -> ScenarioOutcome:
    bd = _capex_breakdown(
        capex_m_eur=capex_m_eur,
        equipment_share_pct=equipment_share_pct,
        equipment_price_shock_pct=equipment_price_shock_pct,
        delay_months=delay_months,
        delay_cost_m_eur_per_month=delay_cost_m_eur_per_month,
        mitigation_cost_m_eur=mitigation_cost_m_eur,
    )
    flows = _cash_flows(
        total_capex_m_eur=bd.total_capex_m_eur,
        construction_years=construction_years,
        delay_months=delay_months,
        lifetime_years=lifetime_years,
        annual_revenue_m_eur=annual_revenue_m_eur,
        opex_m_eur_per_year=opex_m_eur_per_year,
        revenue_escalation_pct=revenue_escalation_pct,
    )
    rate = discount_rate_pct / 100.0
    case_irr = irr(flows)
    return ScenarioOutcome(
        label=label,
        delay_months=delay_months,
        equipment_price_shock_pct=equipment_price_shock_pct,
        disruption_cost_m_eur=round(disruption_cost_m_eur, 2),
        npv_m_eur=round(npv(rate, flows) - disruption_cost_m_eur, 1),
        irr_pct=round(case_irr * 100.0, 2) if case_irr is not None else None,
        payback_years=payback_year(flows),
        total_capex_m_eur=round(bd.total_capex_m_eur, 1),
        capex_breakdown=bd,
        cash_flows_m_eur=[round(f, 2) for f in flows],
    )


def compare_finance(req: FinanceCompareRequest) -> FinanceCompareResponse:
    """Evaluate Baseline vs Unmitigated Risk vs Mitigated Case + optional user-weighted exposure."""
    d = KIND_SCREENING_DEFAULTS[req.project_kind]

    def _resolve_float(
        val: float | None,
        default_key: str,
        unit: str | None,
        assumptions: list[Assumption],
    ) -> float:
        if val is not None:
            assumptions.append(
                Assumption(name=default_key, value=val, unit=unit, source=SOURCE_REQUEST)
            )
            return val
        dv = d[default_key]
        assumptions.append(
            Assumption(
                name=default_key,
                value=dv,
                unit=unit,
                source=ILLUSTRATIVE_SCREENING_DEFAULT,
            )
        )
        return dv

    def _resolve_int(
        val: int | None,
        default_key: str,
        unit: str | None,
        assumptions: list[Assumption],
    ) -> int:
        if val is not None:
            assumptions.append(
                Assumption(name=default_key, value=val, unit=unit, source=SOURCE_REQUEST)
            )
            return val
        dv = int(d[default_key])
        assumptions.append(
            Assumption(
                name=default_key,
                value=dv,
                unit=unit,
                source=ILLUSTRATIVE_SCREENING_DEFAULT,
            )
        )
        return dv

    assumptions: list[Assumption] = [
        Assumption(name="project_kind", value=req.project_kind, unit=None, source=SOURCE_REQUEST),
    ]
    capex = _resolve_float(req.capex_m_eur, "capex_m_eur", "EUR m", assumptions)
    revenue = _resolve_float(
        req.annual_revenue_m_eur, "annual_revenue_m_eur", "EUR m/yr", assumptions
    )
    opex = _resolve_float(req.opex_m_eur_per_year, "opex_m_eur_per_year", "EUR m/yr", assumptions)
    lifetime = _resolve_int(req.lifetime_years, "lifetime_years", "years", assumptions)
    discount = _resolve_float(req.discount_rate_pct, "discount_rate_pct", "%", assumptions)
    build = _resolve_int(req.construction_years, "construction_years", "years", assumptions)
    equip_share = _resolve_float(req.equipment_share_pct, "equipment_share_pct", "%", assumptions)
    delay_cost = _resolve_float(
        req.delay_cost_m_eur_per_month, "delay_cost_m_eur_per_month", "EUR m/month", assumptions
    )
    mit_cost = _resolve_float(
        req.mitigation_cost_m_eur, "mitigation_cost_m_eur", "EUR m", assumptions
    )
    assumptions.extend(
        [
            Assumption(
                name="delay_months", value=req.delay_months, unit="months", source=SOURCE_REQUEST
            ),
            Assumption(
                name="equipment_price_shock_pct",
                value=req.equipment_price_shock_pct,
                unit="%",
                source=SOURCE_REQUEST,
            ),
            Assumption(
                name="disruption_cost_m_eur",
                value=req.disruption_cost_m_eur,
                unit="EUR m",
                source=SOURCE_REQUEST,
            ),
            Assumption(
                name="mitigation_delay_reduction_pct",
                value=req.mitigation_delay_reduction_pct,
                unit="%",
                source=SOURCE_REQUEST,
            ),
            Assumption(
                name="mitigation_equip_reduction_pct",
                value=req.mitigation_equip_reduction_pct,
                unit="%",
                source=SOURCE_REQUEST,
            ),
        ]
    )

    baseline = _eval_case(
        label="Baseline (on schedule)",
        capex_m_eur=capex,
        annual_revenue_m_eur=revenue,
        opex_m_eur_per_year=opex,
        lifetime_years=lifetime,
        discount_rate_pct=discount,
        construction_years=build,
        revenue_escalation_pct=req.revenue_escalation_pct,
        equipment_share_pct=equip_share,
        delay_months=0.0,
        delay_cost_m_eur_per_month=0.0,
        equipment_price_shock_pct=0.0,
        disruption_cost_m_eur=0.0,
        mitigation_cost_m_eur=0.0,
    )

    unmitigated = _eval_case(
        label="Unmitigated Risk",
        capex_m_eur=capex,
        annual_revenue_m_eur=revenue,
        opex_m_eur_per_year=opex,
        lifetime_years=lifetime,
        discount_rate_pct=discount,
        construction_years=build,
        revenue_escalation_pct=req.revenue_escalation_pct,
        equipment_share_pct=equip_share,
        delay_months=req.delay_months,
        delay_cost_m_eur_per_month=delay_cost,
        equipment_price_shock_pct=req.equipment_price_shock_pct,
        disruption_cost_m_eur=req.disruption_cost_m_eur,
        mitigation_cost_m_eur=0.0,
    )

    delay_cut = req.mitigation_delay_reduction_pct / 100.0
    equip_cut = req.mitigation_equip_reduction_pct / 100.0
    mit_delay = round(req.delay_months * (1.0 - delay_cut), 1)
    # Mitigation only reduces adverse equipment escalation; never erodes negative cost savings.
    mit_equip = (
        round(req.equipment_price_shock_pct * (1.0 - equip_cut), 2)
        if req.equipment_price_shock_pct > 0.0
        else req.equipment_price_shock_pct
    )
    mit_disruption = round(req.disruption_cost_m_eur * (1.0 - delay_cut), 2)

    mitigated = _eval_case(
        label="Mitigated Case",
        capex_m_eur=capex,
        annual_revenue_m_eur=revenue,
        opex_m_eur_per_year=opex,
        lifetime_years=lifetime,
        discount_rate_pct=discount,
        construction_years=build,
        revenue_escalation_pct=req.revenue_escalation_pct,
        equipment_share_pct=equip_share,
        delay_months=mit_delay,
        delay_cost_m_eur_per_month=delay_cost,
        equipment_price_shock_pct=mit_equip,
        disruption_cost_m_eur=mit_disruption,
        mitigation_cost_m_eur=mit_cost,
    )
    mit_no_spend = _eval_case(
        label="Mitigated (gross before spend)",
        capex_m_eur=capex,
        annual_revenue_m_eur=revenue,
        opex_m_eur_per_year=opex,
        lifetime_years=lifetime,
        discount_rate_pct=discount,
        construction_years=build,
        revenue_escalation_pct=req.revenue_escalation_pct,
        equipment_share_pct=equip_share,
        delay_months=mit_delay,
        delay_cost_m_eur_per_month=delay_cost,
        equipment_price_shock_pct=mit_equip,
        disruption_cost_m_eur=mit_disruption,
        mitigation_cost_m_eur=0.0,
    )

    pv_mit_cost = round(mit_no_spend.npv_m_eur - mitigated.npv_m_eur, 2)
    gross_avoided = round(mit_no_spend.npv_m_eur - unmitigated.npv_m_eur, 1)
    net_gain = round(mitigated.npv_m_eur - unmitigated.npv_m_eur, 1)
    bcr = round(gross_avoided / pv_mit_cost, 2) if pv_mit_cost > 0.0 else None

    if mit_cost <= 0.0:
        mit_reason = "No mitigation spend specified; provide mitigation_cost_m_eur for BCR."
        recommended = False
    elif net_gain > 0.0:
        mit_reason = (
            f"Mitigation spend of EUR {mit_cost:.1f}m (PV EUR {pv_mit_cost:.1f}m) improves "
            f"risk-case NPV by +{net_gain:.1f} EUR m (discounted BCR {bcr:.2f}x)."
        )
        recommended = True
    else:
        mit_reason = (
            f"Mitigation spend of EUR {mit_cost:.1f}m (PV EUR {pv_mit_cost:.1f}m) exceeds "
            f"avoided NPV loss by {abs(net_gain):.1f} EUR m (discounted BCR {bcr:.2f}x)."
        )
        recommended = False

    irr_delta = (
        round(unmitigated.irr_pct - baseline.irr_pct, 2)
        if unmitigated.irr_pct is not None and baseline.irr_pct is not None
        else None
    )
    delta = RiskDelta(
        npv_m_eur=round(unmitigated.npv_m_eur - baseline.npv_m_eur, 1),
        npv_loss_m_eur=round(baseline.npv_m_eur - unmitigated.npv_m_eur, 1),
        irr_pct_points=irr_delta,
        capex_overrun_m_eur=unmitigated.capex_breakdown.overrun_m_eur,
        overrun_pct=unmitigated.capex_breakdown.overrun_pct,
        delay_carrying_m_eur=unmitigated.capex_breakdown.delay_carrying_m_eur,
        equipment_shock_m_eur=unmitigated.capex_breakdown.equipment_shock_m_eur,
    )

    weighted_exposure: WeightedExposure | None = None
    if req.weighted_cases is not None:
        outcomes: list[WeightedCaseOutcome] = []
        exp_npv = exp_delta = exp_overrun = 0.0
        for wc in req.weighted_cases:
            # Unmitigated exposure cases never inherit mitigation_cost_m_eur.
            oc = _eval_case(
                label=wc.name,
                capex_m_eur=capex,
                annual_revenue_m_eur=revenue,
                opex_m_eur_per_year=opex,
                lifetime_years=lifetime,
                discount_rate_pct=discount,
                construction_years=build,
                revenue_escalation_pct=req.revenue_escalation_pct,
                equipment_share_pct=equip_share,
                delay_months=wc.delay_months,
                delay_cost_m_eur_per_month=delay_cost,
                equipment_price_shock_pct=wc.equipment_price_shock_pct,
                disruption_cost_m_eur=wc.disruption_cost_m_eur,
                mitigation_cost_m_eur=0.0,
            )
            d_npv = round(oc.npv_m_eur - baseline.npv_m_eur, 1)
            ov = oc.capex_breakdown.overrun_m_eur
            exp_npv += wc.weight * oc.npv_m_eur
            exp_delta += wc.weight * d_npv
            exp_overrun += wc.weight * ov
            outcomes.append(
                WeightedCaseOutcome(
                    name=wc.name,
                    weight=round(wc.weight, 4),
                    delay_months=wc.delay_months,
                    equipment_price_shock_pct=wc.equipment_price_shock_pct,
                    npv_m_eur=oc.npv_m_eur,
                    delta_npv_m_eur=d_npv,
                    capex_overrun_m_eur=ov,
                    reason=wc.reason,
                )
            )
        worst = min(outcomes, key=lambda x: x.delta_npv_m_eur)
        weighted_exposure = WeightedExposure(
            weight_origin=req.weight_origin,
            weight_note=(
                "Scenario weights are explicit caller-supplied assumptions, "
                "never calibrated probabilities or LLM estimates."
            ),
            baseline_npv_m_eur=baseline.npv_m_eur,
            expected_npv_m_eur=round(exp_npv, 1),
            expected_delta_npv_m_eur=round(exp_delta, 1),
            expected_capex_overrun_m_eur=round(exp_overrun, 1),
            worst_case=WorstCaseSummary(
                name=worst.name,
                delta_npv_m_eur=worst.delta_npv_m_eur,
                capex_overrun_m_eur=worst.capex_overrun_m_eur,
            ),
            cases=outcomes,
        )

    sens: list[SensitivityPoint] = []
    sens_vars: tuple[
        tuple[Literal["capex_m_eur", "annual_revenue_m_eur", "opex_m_eur_per_year"], float], ...
    ] = (
        ("capex_m_eur", capex),
        ("annual_revenue_m_eur", revenue),
        ("opex_m_eur_per_year", opex),
    )
    for var_name, base_val in sens_vars:
        if base_val <= 0.0:
            continue
        for pct in (-20, -10, 10, 20):
            factor = 1.0 + pct / 100.0
            s_out = _eval_case(
                label="sens",
                capex_m_eur=capex * factor if var_name == "capex_m_eur" else capex,
                annual_revenue_m_eur=(
                    revenue * factor if var_name == "annual_revenue_m_eur" else revenue
                ),
                opex_m_eur_per_year=opex * factor if var_name == "opex_m_eur_per_year" else opex,
                lifetime_years=lifetime,
                discount_rate_pct=discount,
                construction_years=build,
                revenue_escalation_pct=req.revenue_escalation_pct,
                equipment_share_pct=equip_share,
                delay_months=req.delay_months,
                delay_cost_m_eur_per_month=delay_cost,
                equipment_price_shock_pct=req.equipment_price_shock_pct,
                disruption_cost_m_eur=req.disruption_cost_m_eur,
                mitigation_cost_m_eur=0.0,
            )
            sens.append(
                SensitivityPoint(
                    variable=var_name,
                    change_pct=pct,
                    npv_m_eur=s_out.npv_m_eur,
                )
            )
    for delta_pt in (-1.0, 1.0):
        s_out = _eval_case(
            label="sens",
            capex_m_eur=capex,
            annual_revenue_m_eur=revenue,
            opex_m_eur_per_year=opex,
            lifetime_years=lifetime,
            discount_rate_pct=max(0.1, discount + delta_pt),
            construction_years=build,
            revenue_escalation_pct=req.revenue_escalation_pct,
            equipment_share_pct=equip_share,
            delay_months=req.delay_months,
            delay_cost_m_eur_per_month=delay_cost,
            equipment_price_shock_pct=req.equipment_price_shock_pct,
            disruption_cost_m_eur=req.disruption_cost_m_eur,
            mitigation_cost_m_eur=0.0,
        )
        sens.append(
            SensitivityPoint(
                variable="discount_rate_pct",
                change_pct_points=delta_pt,
                npv_m_eur=s_out.npv_m_eur,
            )
        )

    inputs_hash = hashlib.sha256(
        json.dumps(req.model_dump(mode="json"), sort_keys=True).encode("utf-8")
    ).hexdigest()

    return FinanceCompareResponse(
        inputs_hash=inputs_hash,
        capex_breakdown=unmitigated.capex_breakdown,
        baseline=baseline,
        unmitigated=unmitigated,
        mitigated=mitigated,
        delta_unmitigated_vs_baseline=delta,
        mitigation_analysis=MitigationAnalysis(
            mitigation_cost_m_eur=round(mit_cost, 2),
            pv_mitigation_cost_m_eur=pv_mit_cost,
            delay_reduction_pct=round(req.mitigation_delay_reduction_pct, 1),
            equip_reduction_pct=round(req.mitigation_equip_reduction_pct, 1),
            avoided_npv_loss_m_eur=gross_avoided,
            net_npv_gain_m_eur=net_gain,
            benefit_cost_ratio=bcr,
            recommended=recommended,
            reason=mit_reason,
        ),
        weighted_exposure=weighted_exposure,
        sensitivity=sens,
        exclusions=list(EXCLUSIONS),
        assumptions=assumptions,
    )
