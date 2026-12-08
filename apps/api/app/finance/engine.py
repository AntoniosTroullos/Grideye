"""Deterministic finance (finance-v4). No LLM produces these calculations.

Unlevered, pre-tax, nominal cash flows in EUR million. Existing full-project
inputs remain supported. Forward-looking valuation is optional. Annual
reporting is retained, but valuation uses explicit fractional-year timings.
All escalation assumptions are supplied by the caller, not retrieved here.
"""
from __future__ import annotations

import hashlib
import json
import math

ENGINE_VERSION = "finance-v4"
EXCLUSIONS = [
    "taxes", "debt / financing structure", "terminal value",
    "regulatory true-ups and allowed-revenue mechanics",
    "price escalation not explicitly supplied",
    "system-wide economic costs and benefits",
]


# ============================================================
# INPUT VALIDATION AND PRICE ESCALATION
# ============================================================
# Required financial figures must be known, including confirmed zeros.
# Numeric strings are accepted for compatibility with the existing API.
# No live API calls occur inside the financial engine.
def _number(value, name: str, minimum: float | None = None) -> float:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{name} must be a finite number.")
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be a finite number.") from exc
    if not math.isfinite(value) or (minimum is not None and value < minimum):
        raise ValueError(f"Invalid {name}; minimum is {minimum}.")
    return value


def _get(a: dict, name: str, default=None, minimum=None) -> float:
    return _number(a.get(name, default), name, minimum)


def _years(a: dict, name: str, default=None, minimum=0) -> int:
    value = _get(a, name, default, minimum)
    # Prototype guard against accidentally entering months as years.
    if not value.is_integer() or value > 150:
        raise ValueError(f"{name} must be a whole number of years, at most 150.")
    return int(value)


def _rate_pct(value, name: str) -> float:
    rate = _number(value, name)
    if rate <= -100:
        raise ValueError(f"{name} must be greater than -100%.")
    return rate


def escalate_amount(amount: float, annual_rate_pct: float, years: float) -> float:
    """Compound a base-price amount over a specified number of years."""
    # FINANCE: nominal amount = base amount * (1 + escalation)^years.
    # Use only for amounts that do NOT already include that escalation.
    amount = _number(amount, "amount", 0)
    rate = _rate_pct(annual_rate_pct, "annual_rate_pct") / 100
    years = _number(years, "years", 0)
    return _number(amount * (1 + rate) ** years, "escalated amount", 0)


# ============================================================
# NPV, IRR AND PAYBACK — annual or explicitly timed cash flows
# ============================================================
def _timed_inputs(flows, times=None):
    values = [_number(v, "cash flow") for v in flows]
    dates = list(range(len(values))) if times is None else [
        _number(t, "cash-flow time", 0) for t in times
    ]
    if len(dates) != len(values) or any(b <= a for a, b in zip(dates, dates[1:])):
        raise ValueError("Cash-flow times must be strictly increasing and match flows.")
    return values, dates


def npv(rate: float, flows: list[float], times=None) -> float:
    # FINANCE: discount each net cash flow to the valuation date (t=0).
    # rate is a decimal (0.06 = 6%). Times are years, including fractions.
    rate = _number(rate, "discount rate")
    if rate <= -1:
        raise ValueError("Discount rate must be greater than -100%.")
    values, dates = _timed_inputs(flows, times)
    return math.fsum(cf / (1 + rate) ** t for cf, t in zip(values, dates))


def irr(flows: list[float], lo: float = -0.99, hi: float = 1.0,
        iters: int = 200, times=None) -> float | None:
    """Annualised IRR via bisection; None for unsupported/ambiguous roots."""
    values, dates = _timed_inputs(flows, times)
    lo, hi = _number(lo, "IRR lower bound"), _number(hi, "IRR upper bound")
    if not -1 < lo < hi or not isinstance(iters, int) or iters < 1:
        raise ValueError("Invalid IRR search interval or iteration count.")
    # FINANCE: multiple sign changes can lead to ambiguous IRRs. Rather
    # than select an arbitrary root, this prototype does not report one.
    pairs = [(cf, t) for cf, t in zip(values, dates) if cf != 0]
    if sum((a[0] < 0) != (b[0] < 0) for a, b in zip(pairs, pairs[1:])) != 1:
        return None

    def objective(rate):
        # Scale NPV by a positive factor to avoid overflow near -100%.
        # This leaves its zero and sign unchanged.
        anchor = pairs[-1][1] if rate < 0 else pairs[0][1]
        return math.fsum(cf * (1 + rate) ** (anchor - t) for cf, t in pairs)

    f_lo, f_hi = objective(lo), objective(hi)
    if f_lo == 0:
        return lo
    if f_hi == 0:
        return hi
    if (f_lo < 0) == (f_hi < 0):
        return None  # root outside supported default range [-99%, 100%]
    for _ in range(iters):
        mid = (lo + hi) / 2
        f_mid = objective(mid)
        if f_mid == 0 or hi - lo < 1e-12:
            return mid
        if (f_lo < 0) != (f_mid < 0):
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return None  # do not report an unconverged result


def payback_year(flows: list[float], times=None) -> float | None:
    # FINANCE: first recovery of invested cash, WITHOUT discounting.
    # Linear interpolation between observations is an approximation.
    values, dates = _timed_inputs(flows, times)
    cum = 0.0
    for i, cf in enumerate(values):
        previous = cum
        cum += cf
        if previous < 0 <= cum and cf > 0 and i > 0:
            t0, t1 = dates[i - 1], dates[i]
            return round(t0 + (-previous / cf) * (t1 - t0), 2)
    return None  # no recovery observed or no initial investment to recover


# ============================================================
# CAPEX — BASELINE, FORECAST AND RISK EXPOSURE
# ============================================================
# All monetary amounts are in EUR million. Use the same price
# basis and project scope for all inputs. Actual expenditure is
# used for total cost reporting, not as a future cash outflow.
# Only capitalisable expenditure belongs here; OPEX is separate.


def calculate_capex_exposure(
    approved_capex_m_eur: float | None,
    actual_capex_m_eur: float,
    remaining_capex_m_eur: float,
    incremental_capex_m_eur: float,
) -> dict:
    """Assess project CAPEX before and after a conditional risk scenario."""

    # DATA REQUIREMENTS: actual and remaining CAPEX must be known.
    # The approved budget may be unavailable (None); budget variance
    # is then unknown, but we can still calculate forecast expenditure.
    inputs = {
        "actual_capex_m_eur": actual_capex_m_eur,
        "remaining_capex_m_eur": remaining_capex_m_eur,
        "incremental_capex_m_eur": incremental_capex_m_eur,
    }
    if approved_capex_m_eur is not None:
        inputs["approved_capex_m_eur"] = approved_capex_m_eur

    # VALIDATION: never silently replace missing or invalid values with zero.
    for name, value in inputs.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number in EUR million.")
    if actual_capex_m_eur < 0 or remaining_capex_m_eur < 0:
        raise ValueError("Actual and remaining CAPEX must be non-negative.")
    if approved_capex_m_eur is not None and approved_capex_m_eur <= 0:
        raise ValueError("Approved CAPEX must be positive when supplied.")

    # BASELINE: expected total project cost before the newly assessed risk.
    baseline = actual_capex_m_eur + remaining_capex_m_eur

    # FORWARD-LOOKING: only future expenditure enters a valuation from today.
    # Negative incremental CAPEX represents a saving relative to baseline.
    future = remaining_capex_m_eur + incremental_capex_m_eur
    if future < 0:
        raise ValueError("Scenario remaining CAPEX cannot be negative.")

    # SCENARIO: historical expenditure plus revised future expenditure.
    scenario = actual_capex_m_eur + future

    # BUDGET VARIANCE: distinguish pre-existing overruns from the new risk.
    approved = approved_capex_m_eur
    existing_variance = None if approved is None else baseline - approved
    scenario_variance = None if approved is None else scenario - approved

    # Return unrounded figures for subsequent financial calculations.
    # Round only at the presentation boundary to avoid rounding errors.
    return {
        "engine_version": ENGINE_VERSION,
        "approved_capex_m_eur": approved,
        "actual_capex_m_eur": actual_capex_m_eur,
        "remaining_capex_m_eur": remaining_capex_m_eur,
        "baseline_forecast_capex_m_eur": baseline,
        "incremental_capex_m_eur": incremental_capex_m_eur,
        "scenario_forecast_capex_m_eur": scenario,
        "future_capex_m_eur": future,
        "existing_budget_variance_m_eur": existing_variance,
        "scenario_budget_variance_m_eur": scenario_variance,
        "scenario_budget_variance_pct": None if approved is None else scenario_variance / approved * 100,
        "risk_impact_pct_of_budget": None if approved is None else incremental_capex_m_eur / approved * 100,
    }


# ============================================================
# OPEX AND REVENUE — BASELINE, SCENARIO AND ESCALATION
# ============================================================
# OPEX is recurring operational/maintenance expenditure, not CAPEX.
# Revenue is assumed project revenue, NOT electricity market turnover.
# Both inputs are annual amounts in EUR million. Their differences are
# scenario changes, not amounts already embedded in the baseline.
# Default escalation starts from first operating year (legacy convention).
# Use valuation_date for inputs stated in prices at the assessment date.
def project_operating_amounts(
    baseline_m_eur_per_year: float,
    incremental_m_eur_per_year: float,
    lifetime_years: int,
    escalation_pct: float = 0.0,
    first_operating_time_years: float = 0.0,
    price_basis: str = "first_operating_year",
) -> dict:
    baseline = _number(baseline_m_eur_per_year, "baseline annual amount", 0)
    change = _number(incremental_m_eur_per_year, "incremental annual amount")
    scenario = _number(baseline + change, "scenario annual amount", 0)
    life = _years({"life": lifetime_years}, "life", minimum=1)
    rate = _rate_pct(escalation_pct, "escalation_pct")
    start = _number(first_operating_time_years, "first operating time", 0)
    if price_basis not in ("first_operating_year", "valuation_date"):
        raise ValueError("Operating price basis must be first_operating_year or valuation_date.")
    offset = start if price_basis == "valuation_date" else 0.0
    amounts = [escalate_amount(scenario, rate, offset + y) for y in range(life)]
    return {
        "baseline_annual_m_eur": baseline,
        "incremental_annual_m_eur": change,
        "scenario_annual_m_eur": scenario,
        "annual_projection_m_eur": amounts,
        "total_nominal_m_eur": math.fsum(amounts),
        "escalation_pct": rate,
        "price_basis": price_basis,
    }


# ============================================================
# CONSTRUCTION EXPENDITURE AND VALUATION PERSPECTIVE
# ============================================================
# Full project: original capex_m_eur is the planned base investment.
# Forward looking: actual CAPEX is kept for reporting, but not discounted
# again. Only the remaining and incremental expenditure enters cash flow.
# Optional CAPEX escalation must explicitly use a base-year price basis.
# An already nominal forecast must NOT be inflated a second time.
def _capital_schedule(a: dict) -> dict:
    mode = a.get("valuation_perspective", "full_project")
    if mode == "full_project":
        actual = 0.0
        remaining = _get(a, "capex_m_eur", minimum=0)
        build = _years(a, "construction_years", 1, minimum=1)
    elif mode == "forward_looking":
        actual = _get(a, "actual_capex_m_eur", minimum=0)
        remaining = _get(a, "remaining_capex_m_eur", minimum=0)
        build = _years(a, "remaining_construction_years", minimum=0)
    else:
        raise ValueError("Unknown valuation_perspective.")
    incremental = _get(a, "incremental_capex_m_eur", 0)
    months = _get(a, "delay_months", 0, 0)
    if months > 1200:
        raise ValueError("delay_months exceeds the prototype's supported horizon.")
    monthly = _get(a, "delay_cost_m_eur_per_month", 0 if months == 0 else None, 0)
    capitalised = _get(a, "capitalised_delay_cost_fraction", 1, 0)
    if capitalised > 1:
        raise ValueError("capitalised_delay_cost_fraction must be between 0 and 1.")
    approved = a.get("approved_capex_m_eur")
    if approved is not None:
        approved = _number(approved, "approved_capex_m_eur", 0)
    exposure = calculate_capex_exposure(approved, actual, remaining, incremental)
    planned = exposure["future_capex_m_eur"]
    escalation = _rate_pct(a.get("capex_escalation_pct", 0), "capex_escalation_pct")
    basis = a.get("capex_price_basis", "nominal")
    if basis not in ("nominal", "valuation_date"):
        raise ValueError("capex_price_basis must be nominal or valuation_date.")
    if basis == "nominal" and escalation != 0:
        raise ValueError("Set capex_price_basis to valuation_date only if CAPEX excludes future escalation.")
    # The fraction of planned expenditure actually deferred is unknown by
    # default. A delay does not automatically shift all construction spend.
    deferred = _get(a, "deferred_capex_fraction", 0, 0)
    if deferred > 1:
        raise ValueError("deferred_capex_fraction must be between 0 and 1.")
    years_delayed = months / 12
    # Construction payments remain equal installments, as in finance-v1.
    # For an already operating project, remaining CAPEX is placed at t=0.
    payments = []
    for t in range(max(1, build)):
        amount = planned / max(1, build)
        for fraction, date in ((1 - deferred, float(t)), (deferred, t + years_delayed)):
            if fraction:
                payments.append((date, escalate_amount(amount * fraction, escalation, date)))
    # Delay costs occur DURING the delay, not in the original construction
    # installments. Monthly delay cost is assumed nominal at payment date;
    # it is NOT automatically escalated. Fractional months are prorated.
    delay_payments = []
    elapsed = 0.0
    while elapsed < months:
        duration = min(1.0, months - elapsed)
        elapsed += duration
        date = build + elapsed / 12
        delay_payments.append((date, duration * monthly))
    capex_payments = payments + [(t, c * capitalised) for t, c in delay_payments]
    # Non-capitalisable delay costs still affect cash flow, but not CAPEX.
    expensed_delay = [(t, c * (1 - capitalised)) for t, c in delay_payments]
    future_nominal = math.fsum(c for _, c in capex_payments)
    # Nominal outturn report combines incurred nominal spend and projected
    # nominal spend; approved budget must be comparable before interpreting variance.
    return {
        "mode": mode, "build": build, "months": months,
        "capex_payments": capex_payments, "expensed_delay": expensed_delay,
        "actual": actual, "future_nominal": future_nominal,
        "total_nominal": actual + future_nominal,
        "delay_cost_total": math.fsum(c for _, c in delay_payments),
        "capex_exposure_before_escalation_and_delay": exposure,
        "price_basis": basis,
    }


def _valuation_capex(a: dict) -> float:
    # Compatibility helper: total nominal construction CAPEX only.
    return _capital_schedule(a)["total_nominal"]


# ============================================================
# CASH FLOW TIMING — PRECISE VALUATION, ANNUAL REPORTING
# ============================================================
def cash_flow_schedule(a: dict) -> dict:
    capital = _capital_schedule(a)
    life = _years(a, "lifetime_years", 25, minimum=1)
    # Legacy convention: first annual operating cash flow at construction
    # completion. If already operating, first annual flow is at t=1.
    # A 3-month delay moves operating flows by exactly 0.25 years.
    start = max(1, capital["build"]) + capital["months"] / 12
    basis = a.get("operating_price_basis", "first_operating_year")
    revenue = project_operating_amounts(
        _get(a, "annual_revenue_m_eur", minimum=0),
        _get(a, "incremental_revenue_m_eur_per_year", 0), life,
        a.get("revenue_escalation_pct", 0), start, basis,
    )
    opex = project_operating_amounts(
        _get(a, "opex_m_eur_per_year", minimum=0),
        _get(a, "incremental_opex_m_eur_per_year", 0), life,
        a.get("opex_escalation_pct", 0), start, basis,
    )
    # Combine payments occurring at the same time before calculating IRR.
    events = {0.0: 0.0}
    def add(t, cf):
        t = round(t, 12)  # prevent floating-point duplicate dates
        events[t] = events.get(t, 0.0) + cf
    for t, cost in capital["capex_payments"] + capital["expensed_delay"]:
        add(t, -cost)
    for y, (rev, cost) in enumerate(zip(revenue["annual_projection_m_eur"], opex["annual_projection_m_eur"])):
        add(start + y, rev - cost)
    times = sorted(events)
    flows = [events[t] for t in times]
    return {"times_years": times, "flows_m_eur": flows,
            "capital": capital, "revenue": revenue, "opex": opex}


def _annual_reporting(schedule: dict) -> list[float]:
    # Existing frontend labels the array by year. Keep it annual, placing
    # fractional-year events in the year-ending bucket. This is reporting
    # ONLY; use the precise schedule for discounting and IRR calculations.
    buckets = [0.0] * (math.ceil(schedule["times_years"][-1]) + 1)
    for t, cf in zip(schedule["times_years"], schedule["flows_m_eur"]):
        buckets[math.ceil(t)] += cf
    return buckets


def cash_flows(a: dict) -> list[float]:
    """Annual reporting totals (not precise valuation timing)."""
    return _annual_reporting(cash_flow_schedule(a))


# ============================================================
# SCENARIO VALUATION AND BASELINE COMPARISON
# ============================================================
def _baseline(a: dict) -> dict:
    # Keep common macro assumptions constant. Remove only the new risk
    # or alternative's explicitly incremental effects.
    scenario_only = ("delay_months", "delay_cost_m_eur_per_month",
                     "incremental_capex_m_eur", "incremental_opex_m_eur_per_year",
                     "incremental_revenue_m_eur_per_year", "deferred_capex_fraction")
    return {k: v for k, v in a.items() if k not in scenario_only}


def _discount(a: dict) -> float:
    # Nominal cash flows require a nominal discount rate. The 7% legacy
    # default is illustrative, NOT a measured Elia WACC.
    return _rate_pct(a.get("discount_rate_pct", 7.0), "discount_rate_pct") / 100


def _metrics(schedule: dict, rate: float) -> dict:
    flows, times = schedule["flows_m_eur"], schedule["times_years"]
    r = irr(flows, times=times)
    return {"npv_m_eur": npv(rate, flows, times),
            "irr_pct": None if r is None else r * 100,
            "payback_years": payback_year(flows, times)}


def _display_metrics(metrics: dict) -> dict:
    return {"npv_m_eur": round(metrics["npv_m_eur"], 1),
            "irr_pct": None if metrics["irr_pct"] is None else round(metrics["irr_pct"], 2),
            "payback_years": metrics["payback_years"]}


def evaluate_scenario_assumptions(a: dict) -> dict:
    rate = _discount(a)
    schedule, base = cash_flow_schedule(a), cash_flow_schedule(_baseline(a))
    actual_metrics, base_metrics = _metrics(schedule, rate), _metrics(base, rate)
    capital, base_capital = schedule["capital"], base["capital"]

    # ========================================================
    # FINAL BUDGET EXPOSURE
    # ========================================================
    # Compare projected total nominal expenditure against the
    # original approved budget.
    #
    # Distinguish pre-existing cost overruns from additional
    # expenditure attributable to the newly assessed risk.
    #
    # Total nominal CAPEX includes applicable escalation and
    # capitalised delay expenditure.
    #
    # Historical expenditure is included in budget reporting,
    # even when excluded from forward-looking project NPV.
    #
    # The approved budget must have a comparable price basis
    # and project scope for the variance to be meaningful.

    approved = capital[
        "capex_exposure_before_escalation_and_delay"
    ]["approved_capex_m_eur"]

    baseline_total = base_capital["total_nominal"]

    scenario_total = capital["total_nominal"]

    budget_report = {
        "approved_capex_m_eur": approved,

        "baseline_total_capex_m_eur": baseline_total,

        "scenario_total_capex_m_eur": scenario_total,

        "incremental_risk_capex_m_eur": (
            scenario_total - baseline_total
        ),

        "baseline_budget_variance_m_eur": (
            None if approved is None
            else baseline_total - approved
        ),

        "scenario_budget_variance_m_eur": (
            None if approved is None
            else scenario_total - approved
        ),

        "scenario_budget_variance_pct": (
            None if approved is None
            else (scenario_total - approved)
            / approved * 100
        ),

        "capitalised_delay_m_eur": (
            capital["delay_cost_total"]
            - math.fsum(
                c for _, c in capital["expensed_delay"]
            )
        ),

        "comparison_basis": (
            "Nominal outturn; approved budget must use "
            "a comparable scope and price basis."
        ),
    }

    # Keep existing API response fields; add precise timing and breakdowns.
    # Delta is computed from unrounded values, then rounded for display.
    return {
        "engine_version": ENGINE_VERSION,
        "inputs_hash": hashlib.sha256(json.dumps(a, sort_keys=True, default=str).encode()).hexdigest(),
        **_display_metrics(actual_metrics),
        "total_capex_m_eur": round(capital["total_nominal"], 1),
        "baseline": _display_metrics(base_metrics),
        "delta_vs_baseline": {"npv_m_eur": round(actual_metrics["npv_m_eur"] - base_metrics["npv_m_eur"], 1)},
        "cash_flows_m_eur": [round(f, 2) for f in _annual_reporting(schedule)],
        "cash_flow_schedule": {"times_years": schedule["times_years"], "flows_m_eur": schedule["flows_m_eur"]},
        "valuation_perspective": capital["mode"],
                "budget_exposure": budget_report,

        # Provide baseline cash flows for frontend comparisons.
        # Both cash flow arrays use annual reporting buckets.

        "baseline_cash_flows_m_eur": [round(f, 2) for f in _annual_reporting(base)],
        "capex_breakdown": {
            "actual_capex_m_eur": capital["actual"],
            "baseline_future_nominal_capex_m_eur": base_capital["future_nominal"],
            "scenario_future_nominal_capex_m_eur": capital["future_nominal"],
            "incremental_nominal_capex_m_eur": capital["future_nominal"] - base_capital["future_nominal"],
            "delay_expenditure_m_eur": capital["delay_cost_total"],
            "expensed_delay_m_eur": math.fsum(c for _, c in capital["expensed_delay"]),
        },
        "operating_projection": {"revenue": schedule["revenue"], "opex": schedule["opex"]},
        "assumptions": {
            "discount_rate_pct": rate * 100,
            "discount_rate_source": "provided" if "discount_rate_pct" in a else "illustrative legacy default",
            "capex_price_basis": capital["price_basis"],
            "operating_price_basis": schedule["revenue"]["price_basis"],
            "timing": "fractional-year valuation; annual reporting totals",
            "delay_costs_capitalised_fraction": a.get("capitalised_delay_cost_fraction", 1),
            "capex_escalation_pct": a.get("capex_escalation_pct", 0),
            "opex_escalation_pct": a.get("opex_escalation_pct", 0),
            "revenue_escalation_pct": a.get("revenue_escalation_pct", 0),
        },
        "sensitivity": sensitivity(a),
        "exclusions": list(EXCLUSIONS),
    }


# ============================================================
# SENSITIVITY ANALYSIS — CHANGE ONE ASSUMPTION AT A TIME
# ============================================================
def sensitivity(a: dict, deltas=(-0.2, -0.1, 0.1, 0.2)) -> list[dict]:
    # Use the same timing and financial model as the central scenario.
    # Invalid scenarios are skipped rather than assigned fictional NPVs.
    rows = []
    def add(b, label):
        try:
            s = cash_flow_schedule(b)
            value = npv(_discount(b), s["flows_m_eur"], s["times_years"])
        except (ValueError, OverflowError):
            return
        rows.append({**label, "npv_m_eur": round(value, 1)})
    capex_key = "remaining_capex_m_eur" if a.get("valuation_perspective") == "forward_looking" else "capex_m_eur"
    for var in (capex_key, "annual_revenue_m_eur", "opex_m_eur_per_year", "delay_months", "delay_cost_m_eur_per_month"):
        if not a.get(var):
            continue
        for d in deltas:
            b = {**a, var: _number(a[var], var) * (1 + d)}
            add(b, {"variable": var, "change_pct": round(d * 100, 8)})
    for var in ("discount_rate_pct", "capex_escalation_pct", "opex_escalation_pct", "revenue_escalation_pct"):
        if var == "capex_escalation_pct" and a.get("capex_price_basis") != "valuation_date":
            continue
        for d in (-1.0, 1.0):
            current = _get(a, var, 7.0 if var == "discount_rate_pct" else 0)
            add({**a, var: current + d}, {"variable": var, "change_pct_points": d})
    return rows
