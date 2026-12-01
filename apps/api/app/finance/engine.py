"""Deterministic finance (finance-v1). No LLM ever produces these numbers.

Model: unlevered, pre-tax, nominal, annual. CAPEX is spread evenly over the
construction years (years 0..n-1); operations start after construction and run for
``lifetime_years``. A delay shifts operations by ``delay_months`` (rounded up to whole
years for cash-flow timing) and adds ``delay_cost_m_eur_per_month`` to CAPEX.
Excluded: tax, debt, inflation (unless revenue_escalation_pct), terminal value,
regulatory true-ups. These exclusions are returned with every result.
"""

from __future__ import annotations

import hashlib
import json
import math

ENGINE_VERSION = "finance-v1"
EXCLUSIONS = ["taxes", "debt / financing structure", "terminal value", "regulatory true-ups and allowed-revenue mechanics", "inflation (except explicit revenue escalation)"]


def npv(rate: float, flows: list[float]) -> float:
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(flows))


def irr(flows: list[float], lo: float = -0.99, hi: float = 1.0, iters: int = 200) -> float | None:
    """Bisection IRR; None if the cash flows do not change sign or no root in range."""
    if not (any(f < 0 for f in flows) and any(f > 0 for f in flows)):
        return None
    f_lo, f_hi = npv(lo, flows), npv(hi, flows)
    if f_lo * f_hi > 0:
        return None
    for _ in range(iters):
        mid = (lo + hi) / 2
        f_mid = npv(mid, flows)
        if abs(f_mid) < 1e-9:
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def payback_year(flows: list[float]) -> float | None:
    cum = 0.0
    for t, cf in enumerate(flows):
        prev = cum
        cum += cf
        if cum >= 0 and t > 0 and cf > 0:
            return round(t - 1 + (-prev / cf), 2)
    return None


def cash_flows(a: dict) -> list[float]:
    capex = float(a.get("capex_m_eur", 0)) + float(a.get("delay_cost_m_eur_per_month", 0)) * float(a.get("delay_months", 0))
    build = max(1, int(a.get("construction_years", 1)))
    delay_years = math.ceil(float(a.get("delay_months", 0)) / 12) if a.get("delay_months") else 0
    life = int(a.get("lifetime_years", 25))
    rev = float(a.get("annual_revenue_m_eur", 0))
    opex = float(a.get("opex_m_eur_per_year", 0))
    esc = float(a.get("revenue_escalation_pct", 0)) / 100
    flows = [-capex / build for _ in range(build)] + [0.0] * delay_years
    for y in range(life):
        flows.append(rev * (1 + esc) ** y - opex)
    return flows


def evaluate_scenario_assumptions(a: dict) -> dict:
    rate = float(a.get("discount_rate_pct", 7.0)) / 100
    flows = cash_flows(a)
    base = {k: v for k, v in a.items() if k not in ("delay_months", "delay_cost_m_eur_per_month")}
    base_flows = cash_flows(base)
    r_irr, b_irr = irr(flows), irr(base_flows)
    res = {
        "engine_version": ENGINE_VERSION,
        "inputs_hash": hashlib.sha256(json.dumps(a, sort_keys=True, default=str).encode()).hexdigest(),
        "npv_m_eur": round(npv(rate, flows), 1),
        "irr_pct": round(r_irr * 100, 2) if r_irr is not None else None,
        "payback_years": payback_year(flows),
        "total_capex_m_eur": round(-sum(f for f in flows if f < 0), 1),
        "baseline": {"npv_m_eur": round(npv(rate, base_flows), 1), "irr_pct": round(b_irr * 100, 2) if b_irr is not None else None, "payback_years": payback_year(base_flows)},
        "cash_flows_m_eur": [round(f, 2) for f in flows],
        "exclusions": EXCLUSIONS,
    }
    res["delta_vs_baseline"] = {"npv_m_eur": round(res["npv_m_eur"] - res["baseline"]["npv_m_eur"], 1)}
    res["sensitivity"] = sensitivity(a)
    return res


def sensitivity(a: dict, deltas=(-0.2, -0.1, 0.1, 0.2)) -> list[dict]:
    rate = float(a.get("discount_rate_pct", 7.0)) / 100
    rows = []
    for var in ("capex_m_eur", "annual_revenue_m_eur", "opex_m_eur_per_year"):
        if not a.get(var):
            continue
        for d in deltas:
            b = dict(a)
            b[var] = float(a[var]) * (1 + d)
            rows.append({"variable": var, "change_pct": int(d * 100), "npv_m_eur": round(npv(rate, cash_flows(b)), 1)})
    for d in (-1.0, 1.0):
        b = dict(a)
        b["discount_rate_pct"] = float(a.get("discount_rate_pct", 7.0)) + d
        rows.append({"variable": "discount_rate_pct", "change_pct_points": d, "npv_m_eur": round(npv(float(b["discount_rate_pct"]) / 100, cash_flows(b)), 1)})
    return rows
