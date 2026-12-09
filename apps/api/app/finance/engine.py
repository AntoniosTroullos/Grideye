"""Deterministic finance (finance-v1 / finance-v2 / delay-cost-v1). No LLM ever produces these numbers.

Model: unlevered, pre-tax, nominal, annual. CAPEX is spread evenly over the
construction years (years 0..n-1); operations start after construction and run for
``lifetime_years``. A delay shifts operations by ``delay_months`` (rounded up to whole
years for cash-flow timing) and adds ``delay_cost_m_eur_per_month`` to CAPEX.
Optional equipment price shocks scale the equipment share of CAPEX
(``capex_m_eur * equipment_share_pct/100 * equipment_price_shock_pct/100``).
Excluded: tax, debt, inflation (unless revenue_escalation_pct), terminal value,
regulatory true-ups. These exclusions are returned with every result.
"""

from __future__ import annotations

import hashlib
import json
import math

ENGINE_VERSION = "finance-v1"
FINANCE_V2_VERSION = "finance-v2"
DELAY_COST_VERSION = "delay-cost-v1"
EXCLUSIONS = [
    "taxes",
    "debt / financing structure",
    "terminal value",
    "regulatory true-ups and allowed-revenue mechanics",
    "inflation (except explicit revenue escalation)",
]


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


def capex_breakdown(a: dict) -> dict:
    """Explicit CAPEX decomposition: baseline + equipment price shock + delay carrying + mitigation."""
    base_capex = float(a.get("capex_m_eur", 0))
    equip_share = float(a.get("equipment_share_pct", 0)) / 100.0
    equip_shock_pct = float(a.get("equipment_price_shock_pct", 0)) / 100.0
    equip_shock = base_capex * equip_share * equip_shock_pct
    delay_carrying = float(a.get("delay_cost_m_eur_per_month", 0)) * float(a.get("delay_months", 0))
    mitigation_cost = float(a.get("mitigation_cost_m_eur", 0))
    total = base_capex + equip_shock + delay_carrying + mitigation_cost
    overrun = total - base_capex
    overrun_pct = (overrun / base_capex * 100.0) if base_capex > 0 else 0.0
    return {
        "baseline_capex_m_eur": round(base_capex, 2),
        "equipment_shock_m_eur": round(equip_shock, 2),
        "delay_carrying_m_eur": round(delay_carrying, 2),
        "mitigation_cost_m_eur": round(mitigation_cost, 2),
        "total_capex_m_eur": round(total, 2),
        "overrun_m_eur": round(overrun, 2),
        "overrun_pct": round(overrun_pct, 1),
    }


def cash_flows(a: dict) -> list[float]:
    bd = capex_breakdown(a)
    capex = bd["total_capex_m_eur"]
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
    disruption_m = float(a.get("disruption_cost_m_eur", 0))
    base_excluded = ("delay_months", "delay_cost_m_eur_per_month", "equipment_price_shock_pct", "mitigation_cost_m_eur", "disruption_cost_m_eur")
    base = {k: v for k, v in a.items() if k not in base_excluded}
    base_flows = cash_flows(base)
    r_irr, b_irr = irr(flows), irr(base_flows)
    bd = capex_breakdown(a)
    net_npv = round(npv(rate, flows) - disruption_m, 1)
    base_npv = round(npv(rate, base_flows), 1)
    uses_v2 = any(float(a.get(k, 0)) != 0 for k in ("equipment_price_shock_pct", "mitigation_cost_m_eur", "disruption_cost_m_eur"))
    res = {
        "engine_version": FINANCE_V2_VERSION if uses_v2 else ENGINE_VERSION,
        "inputs_hash": hashlib.sha256(json.dumps(a, sort_keys=True, default=str).encode()).hexdigest(),
        "npv_m_eur": net_npv,
        "irr_pct": round(r_irr * 100, 2) if r_irr is not None else None,
        "payback_years": payback_year(flows),
        "total_capex_m_eur": round(-sum(f for f in flows if f < 0), 1),
        "capex_breakdown_m_eur": bd,
        "disruption_cost_m_eur": round(disruption_m, 2),
        "baseline": {
            "npv_m_eur": base_npv,
            "irr_pct": round(b_irr * 100, 2) if b_irr is not None else None,
            "payback_years": payback_year(base_flows),
        },
        "cash_flows_m_eur": [round(f, 2) for f in flows],
        "exclusions": EXCLUSIONS,
    }
    res["delta_vs_baseline"] = {
        "npv_m_eur": round(res["npv_m_eur"] - res["baseline"]["npv_m_eur"], 1),
        "capex_overrun_m_eur": bd["overrun_m_eur"],
    }
    res["sensitivity"] = sensitivity(a)
    return res


def sensitivity(a: dict, deltas=(-0.2, -0.1, 0.1, 0.2)) -> list[dict]:
    rate = float(a.get("discount_rate_pct", 7.0)) / 100
    disruption_m = float(a.get("disruption_cost_m_eur", 0))
    rows = []
    for var in ("capex_m_eur", "annual_revenue_m_eur", "opex_m_eur_per_year"):
        if not a.get(var):
            continue
        for d in deltas:
            b = dict(a)
            b[var] = float(a[var]) * (1 + d)
            rows.append({"variable": var, "change_pct": int(d * 100), "npv_m_eur": round(npv(rate, cash_flows(b)) - disruption_m, 1)})
    for d in (-1.0, 1.0):
        b = dict(a)
        b["discount_rate_pct"] = float(a.get("discount_rate_pct", 7.0)) + d
        rows.append({"variable": "discount_rate_pct", "change_pct_points": d, "npv_m_eur": round(npv(float(b["discount_rate_pct"]) / 100, cash_flows(b)) - disruption_m, 1)})
    return rows


def evaluate_delay_and_capex(a: dict) -> dict:
    """Evaluate Baseline vs Unmitigated Risk vs Mitigated Case (``delay-cost-v1``).

    Deterministic only: computes CAPEX overrun breakdown, NPV/IRR erosion from schedule
    slip & equipment price shocks, and mitigation benefit-to-cost ratio (BCR).
    """
    base_keys = ("capex_m_eur", "annual_revenue_m_eur", "opex_m_eur_per_year", "lifetime_years", "discount_rate_pct", "construction_years", "revenue_escalation_pct", "equipment_share_pct")
    base_in = {k: float(a[k]) for k in base_keys if k in a and a[k] is not None}
    risk_in = {
        **base_in,
        "delay_months": float(a.get("delay_months", 0)),
        "delay_cost_m_eur_per_month": float(a.get("delay_cost_m_eur_per_month", 0)),
        "equipment_price_shock_pct": float(a.get("equipment_price_shock_pct", 0)),
        "disruption_cost_m_eur": float(a.get("disruption_cost_m_eur", 0)),
    }

    mit_cost = float(a.get("mitigation_cost_m_eur", 0))
    mit_delay_cut = max(0.0, min(100.0, float(a.get("mitigation_delay_reduction_pct", 50.0)))) / 100.0
    mit_equip_cut = max(0.0, min(100.0, float(a.get("mitigation_equip_reduction_pct", 35.0)))) / 100.0

    mit_in = {
        **base_in,
        "delay_months": round(risk_in["delay_months"] * (1.0 - mit_delay_cut), 1),
        "delay_cost_m_eur_per_month": risk_in["delay_cost_m_eur_per_month"],
        "equipment_price_shock_pct": (
            round(risk_in["equipment_price_shock_pct"] * (1.0 - mit_equip_cut), 2)
            if risk_in["equipment_price_shock_pct"] > 0
            else risk_in["equipment_price_shock_pct"]
        ),
        "disruption_cost_m_eur": round(risk_in["disruption_cost_m_eur"] * (1.0 - mit_delay_cut), 2),
        "mitigation_cost_m_eur": mit_cost,
    }

    base_res = evaluate_scenario_assumptions(base_in)
    risk_res = evaluate_scenario_assumptions(risk_in)
    mit_res = evaluate_scenario_assumptions(mit_in)
    mit_no_spend = evaluate_scenario_assumptions({**mit_in, "mitigation_cost_m_eur": 0.0})

    npv_loss_risk = round(base_res["npv_m_eur"] - risk_res["npv_m_eur"], 1)
    net_npv_gain = round(mit_res["npv_m_eur"] - risk_res["npv_m_eur"], 1)
    # Exact discounted PV of mitigation spend and avoided loss so BCR > 1.0 iff net_npv_gain > 0
    pv_mit_cost = round(mit_no_spend["npv_m_eur"] - mit_res["npv_m_eur"], 2)
    gross_avoided = round(mit_no_spend["npv_m_eur"] - risk_res["npv_m_eur"], 1)
    bcr = round(gross_avoided / pv_mit_cost, 2) if pv_mit_cost > 0 else None
    irr_delta = (
        round(risk_res["irr_pct"] - base_res["irr_pct"], 2)
        if risk_res["irr_pct"] is not None and base_res["irr_pct"] is not None
        else None
    )

    if mit_cost <= 0:
        mit_reason = "No mitigation spend specified; enter mitigation_cost_m_eur to test cost-benefit."
        recommended = False
    elif net_npv_gain > 0:
        mit_reason = f"Mitigation spend of EUR {mit_cost:.1f}m (PV EUR {pv_mit_cost:.1f}m) improves risk-case NPV by +{net_npv_gain:.1f} EUR m (discounted BCR {bcr:.2f}x)."
        recommended = True
    else:
        mit_reason = f"Mitigation spend of EUR {mit_cost:.1f}m (PV EUR {pv_mit_cost:.1f}m) exceeds avoided NPV loss by {abs(net_npv_gain):.1f} EUR m (discounted BCR {bcr:.2f}x)."
        recommended = False

    def _compact(r: dict, label: str, extra: dict | None = None) -> dict:
        return {
            "label": label,
            "npv_m_eur": r["npv_m_eur"],
            "irr_pct": r["irr_pct"],
            "payback_years": r["payback_years"],
            "total_capex_m_eur": r["total_capex_m_eur"],
            "capex_breakdown_m_eur": r["capex_breakdown_m_eur"],
            "cash_flows_m_eur": r["cash_flows_m_eur"],
            **(extra or {}),
        }

    return {
        "engine_version": DELAY_COST_VERSION,
        "data_origin": "model",
        "inputs_hash": hashlib.sha256(json.dumps(a, sort_keys=True, default=str).encode()).hexdigest(),
        "capex_breakdown_m_eur": risk_res["capex_breakdown_m_eur"],
        "baseline": _compact(base_res, "Baseline (on schedule)", {"delay_months": 0.0, "equipment_price_shock_pct": 0.0}),
        "risk": _compact(risk_res, "Unmitigated Risk", {"delay_months": risk_in["delay_months"], "equipment_price_shock_pct": risk_in["equipment_price_shock_pct"]}),
        "mitigated": _compact(mit_res, "Mitigated Case", {"delay_months": mit_in["delay_months"], "equipment_price_shock_pct": mit_in["equipment_price_shock_pct"]}),
        "delta_risk_vs_baseline": {
            "npv_m_eur": round(risk_res["npv_m_eur"] - base_res["npv_m_eur"], 1),
            "npv_loss_m_eur": npv_loss_risk,
            "irr_pct_points": irr_delta,
            "capex_overrun_m_eur": risk_res["capex_breakdown_m_eur"]["overrun_m_eur"],
            "overrun_pct": risk_res["capex_breakdown_m_eur"]["overrun_pct"],
            "delay_carrying_m_eur": risk_res["capex_breakdown_m_eur"]["delay_carrying_m_eur"],
            "equipment_shock_m_eur": risk_res["capex_breakdown_m_eur"]["equipment_shock_m_eur"],
        },
        "mitigation_analysis": {
            "mitigation_cost_m_eur": round(mit_cost, 2),
            "pv_mitigation_cost_m_eur": pv_mit_cost,
            "delay_reduction_pct": round(mit_delay_cut * 100, 1),
            "equip_reduction_pct": round(mit_equip_cut * 100, 1),
            "avoided_npv_loss_m_eur": gross_avoided,
            "net_npv_gain_m_eur": net_npv_gain,
            "benefit_cost_ratio": bcr,
            "recommended": recommended,
            "reason": mit_reason,
        },
        "exclusions": EXCLUSIONS,
    }


def evaluate_weighted_exposure(base_assumptions: dict, cases: list[dict], weight_origin: str = "user_assumption") -> dict:
    """Explicit-weight expected financial exposure across scenarios (no LLM-invented probabilities).

    Each item in ``cases`` must specify ``name``, ``weight`` (>=0, summing to 1.0), and case overrides
    (e.g. ``delay_months``, ``equipment_price_shock_pct``, ``disruption_cost_m_eur``).
    """
    if not cases:
        raise ValueError("At least one scenario case is required.")
    weights = [float(c.get("weight", 0)) for c in cases]
    if any(w < 0 for w in weights):
        raise ValueError("Scenario weights must be non-negative.")
    w_sum = sum(weights)
    if abs(w_sum - 1.0) > 1e-4:
        raise ValueError(f"Scenario weights must sum to 1.0 (got {w_sum:.4f}).")

    base_clean = {
        k: v
        for k, v in base_assumptions.items()
        if k not in ("delay_months", "delay_cost_m_eur_per_month", "equipment_price_shock_pct", "mitigation_cost_m_eur", "mitigation_delay_reduction_pct", "mitigation_equip_reduction_pct", "disruption_cost_m_eur")
    }
    # Strip mitigation spend from default case base so unmitigated exposure cases never inherit mitigation cost unless explicitly set on a case
    case_base = {
        k: v
        for k, v in base_assumptions.items()
        if k not in ("mitigation_cost_m_eur", "mitigation_delay_reduction_pct", "mitigation_equip_reduction_pct")
    }
    base_res = evaluate_scenario_assumptions(base_clean)

    evaluated = []
    exp_npv = 0.0
    exp_delta_npv = 0.0
    exp_overrun = 0.0
    for c, w in zip(cases, weights):
        merged = {**case_base, **{k: v for k, v in c.items() if k not in ("name", "weight", "reason")}}
        r = evaluate_scenario_assumptions(merged)
        delta_npv = round(r["npv_m_eur"] - base_res["npv_m_eur"], 1)
        overrun = r["capex_breakdown_m_eur"]["overrun_m_eur"]
        exp_npv += w * r["npv_m_eur"]
        exp_delta_npv += w * delta_npv
        exp_overrun += w * overrun
        evaluated.append(
            {
                "name": str(c.get("name", "case")),
                "weight": round(w, 4),
                "delay_months": float(merged.get("delay_months", 0)),
                "equipment_price_shock_pct": float(merged.get("equipment_price_shock_pct", 0)),
                "npv_m_eur": r["npv_m_eur"],
                "delta_npv_m_eur": delta_npv,
                "capex_overrun_m_eur": overrun,
                "reason": c.get("reason", ""),
            }
        )

    worst = min(evaluated, key=lambda x: x["delta_npv_m_eur"])
    return {
        "engine_version": DELAY_COST_VERSION,
        "data_origin": "model",
        "weight_origin": weight_origin,
        "weight_note": "Scenario weights are explicit user or empirical assumptions, never calibrated probabilities or LLM estimates.",
        "baseline_npv_m_eur": base_res["npv_m_eur"],
        "expected_npv_m_eur": round(exp_npv, 1),
        "expected_delta_npv_m_eur": round(exp_delta_npv, 1),
        "expected_capex_overrun_m_eur": round(exp_overrun, 1),
        "worst_case": {"name": worst["name"], "delta_npv_m_eur": worst["delta_npv_m_eur"], "capex_overrun_m_eur": worst["capex_overrun_m_eur"]},
        "cases": evaluated,
        "exclusions": EXCLUSIONS,
    }


def compare_scenarios(items: list[dict]) -> dict:
    """Side-by-side deterministic evaluation of 2-5 named scenarios (``finance-v2``)."""
    if len(items) < 2 or len(items) > 5:
        raise ValueError("Provide between 2 and 5 scenarios to compare.")
    results = []
    for item in items:
        r = evaluate_scenario_assumptions(item["assumptions"])
        results.append({"name": item["name"], "assumptions": item["assumptions"], "result": r})
    ref = results[0]["result"]
    for row in results:
        r = row["result"]
        row["delta_vs_first"] = {
            "npv_m_eur": round(r["npv_m_eur"] - ref["npv_m_eur"], 1),
            "total_capex_m_eur": round(r["total_capex_m_eur"] - ref["total_capex_m_eur"], 1),
            "irr_pct_points": round(r["irr_pct"] - ref["irr_pct"], 2) if r["irr_pct"] is not None and ref["irr_pct"] is not None else None,
        }
    return {
        "engine_version": FINANCE_V2_VERSION,
        "data_origin": "model",
        "inputs_hash": hashlib.sha256(json.dumps(items, sort_keys=True, default=str).encode()).hexdigest(),
        "baseline_name": results[0]["name"],
        "scenarios": results,
        "exclusions": EXCLUSIONS,
    }
