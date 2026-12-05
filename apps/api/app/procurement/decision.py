"""Stock / lock / buy / watch decisions per project item (procure-rules-v1).

For each item and scenario, two strategies in euros:

    C_now  = P_now  * q * (1 + h * hold_now / 12)  + S * q * hold_now  + late_now  * D
    C_wait = E[P_T] * q * (1 + h * hold_wait / 12) + S * q * hold_wait + late_wait * D

``wait`` orders at the planner's order-by date (base lead time, no delay known); ``now`` orders today and stores.
Rules (thresholds are proposals awaiting team approval):
    LOCK  order-by date within 3 months or already passed -> reserve the slot (framework call-off, slot reservation)
    STOCK C_now at least 5 % below C_wait
    BUY   today's price at or below P25 of the forecast price at the order-by date
    WATCH otherwise
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from . import cost_model as cm
from . import forecast as fc
from .scenarios import HUBS, PROJECTS, SCENARIOS, STORAGE_EUR_PER_UNIT_MONTH, Project, ProjectItem, Scenario, timeline

MODEL_VERSION = "procure-rules-v1"
LOCK_WINDOW_MONTHS = 3.0
STOCK_ADVANTAGE = 0.05
DEFAULT_CARRY_RATE = 0.072
CARRY_RATE_SOURCE = "Proxy: ~7.2 % current allowed return on equity in Belgium (user market report, Dec 2026); team to confirm"
PRIORITY = {"LOCK": 0, "STOCK": 1, "BUY": 2, "WATCH": 3}

SUPPLIERS_CSV = Path(__file__).with_name("data") / "suppliers.csv"
CATEGORY = {
    "cable_220kv_cu2500_land": "cables", "cable_150kv_al1600_land": "cables", "cable_525kv_hvdc_cu2500_sub": "cables",
    "power_transformer_400mva": "transformers", "gis_bay_380kv": "switchgear", "ohl_conductor_acsr_zebra": "conductors",
    "ohl_tower_380kv_lattice": "towers",
}
CLAIM_POINTS = {"corroborated": 3, "reported": 2, "general_knowledge": 1}


def load_suppliers(path: Path = SUPPLIERS_CSV) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def suppliers_for(product_key: str, suppliers: list[dict], top: int = 3) -> list[dict]:
    """Proxy ranking: evidence level + existing Elia Group relationship + framework in place. Not the full 7-factor score."""
    cat = CATEGORY.get(product_key)
    rows = []
    for s in suppliers:
        if cat not in s.get("category", "").split(";"):
            continue
        if product_key == "cable_525kv_hvdc_cu2500_sub" and "HVDC" not in s.get("products", ""):
            continue
        link = s.get("elia_group_link", "")
        score = CLAIM_POINTS.get(s.get("claim_status", ""), 0) + (2 if link else 0) + (2 if "framework" in link.lower() else 0)
        why = [s.get("claim_status", "")] + (["Elia Group link"] if link else []) + (["framework"] if "framework" in link.lower() else [])
        rows.append({"supplier": s["name"], "score": score, "reason": ", ".join(w for w in why if w), "elia_group_link": link[:160],
                     "claim_status": s.get("claim_status"), "unverified": s.get("claim_status") != "corroborated"})
    rows.sort(key=lambda r: (-r["score"], r["supplier"]))
    return rows[:top]


def _decide(order_by: float, c_now: float, c_wait: float, p_now: float, p25_at_order: float) -> tuple[str, str]:
    if order_by <= LOCK_WINDOW_MONTHS:
        when = "has passed" if order_by < 0 else "is"
        return "LOCK", f"order-by date {when} {abs(order_by):.0f} months {'ago' if order_by < 0 else 'away'}: reserve the slot now"
    if c_now < (1 - STOCK_ADVANTAGE) * c_wait:
        return "STOCK", f"buying now and storing costs {1 - c_now / c_wait:.0%} less than waiting"
    if p_now <= p25_at_order:
        return "BUY", "today's price is at or below P25 of the forecast at the order-by date"
    gap = c_wait / c_now - 1
    cmp = f"waiting costs {gap:.1%} more than buying now" if gap > 0 else f"waiting is {-gap:.1%} cheaper than buying now"
    return "WATCH", f"{cmp} (below the {STOCK_ADVANTAGE:.0%} stock threshold); order within {order_by:.0f} months"


def evaluate_item(project: Project, item: ProjectItem, scenario: Scenario, history: dict, now: str, *,
                  carry_rate: float = DEFAULT_CARRY_RATE, delay_cost: float | None = None, seed: int = fc.DEFAULT_SEED) -> dict:
    t = timeline(project, item, scenario, now)
    lt = t["lead_time_months"]
    d = project.delay_cost_eur_per_month if delay_cost is None else delay_cost
    s_cost = STORAGE_EUR_PER_UNIT_MONTH.get(item.product_key, 0)
    q = item.quantity
    order_at = max(0, round(t["order_by_in_months"]))
    lag = 0
    if history.get("series"):
        last = fc.aligned(history["series"], [k for k in [*cm.MATERIALS, fc.FX_KEY] if k in history["series"]])[0][-1]
        lag = max(0, fc.months_between(last, now))  # history ends before today: start the paths at the last observed month
        mp = fc.material_paths(history, order_at + lag + 1, 500, seed, scenario.shocks_pct)
    else:
        mp = {"keys": [], "paths": None}
    now_px = fc.product_price_at(item.product_key, mp, lag, lead_time_months=lt, markup=scenario.tender_markup)["p50"]
    at = fc.product_price_at(item.product_key, mp, order_at + lag, lead_time_months=lt, markup=scenario.tender_markup)

    def cost(price: float, arrival: float) -> tuple[float, float, float]:
        hold, late = max(0.0, t["need_in_months"] - arrival), max(0.0, arrival - t["need_in_months"])
        return price * q * (1 + carry_rate * hold / 12) + s_cost * q * hold + late * d, hold, late

    c_now, hold_now, late_now = cost(now_px, t["arrival_if_now"])
    c_wait, hold_wait, late_wait = cost(at["mean"], t["arrival_if_wait"])
    decision, reason = _decide(t["order_by_in_months"], c_now, c_wait, now_px, at["p25"])
    return {"scenario": scenario.key, "decision": decision, "reason": reason, "timeline": t,
            "price_now_eur": now_px, "price_at_order_by_eur": at,
            "cost_now_eur": round(c_now), "cost_wait_eur": round(c_wait),
            "hold_months": {"now": hold_now, "wait": hold_wait}, "late_months": {"now": late_now, "wait": late_wait}}


def plan(history: dict, now: str, *, projects: list[str] | None = None, scenarios: list[str] | None = None,
         weights: dict[str, float] | None = None, carry_rate: float = DEFAULT_CARRY_RATE,
         delay_cost: dict[str, float] | None = None, seed: int = fc.DEFAULT_SEED) -> dict:
    """Decision table for every project item across scenarios, with stock location and suppliers."""
    sc = [SCENARIOS[k] for k in (scenarios or list(SCENARIOS))]
    suppliers = load_suppliers()
    rows = []
    for pk in projects or list(PROJECTS):
        project = PROJECTS[pk]
        for item in project.items:
            per = [evaluate_item(project, item, s, history, now, carry_rate=carry_rate,
                                 delay_cost=(delay_cost or {}).get(pk), seed=seed) for s in sc]
            votes: Counter = Counter()
            for r in per:
                votes[r["decision"]] += (weights or {}).get(r["scenario"], 1.0)
            best = max(votes.items(), key=lambda kv: (kv[1], -PRIORITY[kv[0]]))[0]
            base = next((r for r in per if r["scenario"] == "base"), per[0])
            rows.append({
                "project": project.key, "project_name": project.name, "tso": project.tso,
                "product": item.product_key, "label": cm.PRODUCTS[item.product_key].label, "quantity": item.quantity,
                "unit": cm.PRODUCTS[item.product_key].unit,
                "decision": best, "robust": len(votes) == 1,
                "reason": f"{best} in {votes[best]:g} of {sum(votes.values()):g} {'weighted ' if weights else ''}scenarios; base: {base['reason']}",
                "order_by_month": fc.add_months(now, max(0, round(base["timeline"]["order_by_in_months"]))),
                "order_by_in_months": base["timeline"]["order_by_in_months"],
                "hub": {"key": project.hub, **HUBS[project.hub]},
                "suppliers": suppliers_for(item.product_key, suppliers),
                "scenarios": per,
            })
    rows.sort(key=lambda r: (PRIORITY[r["decision"]], r["order_by_in_months"]))
    return {
        "model_version": MODEL_VERSION, "forecast": fc.MODEL_VERSION, "cost_model": cm.MODEL_VERSION, "now": now,
        "inputs": {
            "carry_rate": {"value": carry_rate, "source": CARRY_RATE_SOURCE if carry_rate == DEFAULT_CARRY_RATE else "caller"},
            "delay_cost_eur_per_month": {k: {"value": (delay_cost or {}).get(k, PROJECTS[k].delay_cost_eur_per_month),
                                             "source": "caller" if k in (delay_cost or {}) else PROJECTS[k].delay_cost_source}
                                         for k in (projects or list(PROJECTS))},
            "weights": {"value": weights, "reason": "team-set scenario weights" if weights else "equal weights; not probabilities"},
            "thresholds": {"lock_window_months": LOCK_WINDOW_MONTHS, "stock_advantage": STOCK_ADVANTAGE, "status": "proposal awaiting team approval"},
        },
        "rows": rows, "data_origin": "synthetic",
        "caveats": ["Projects, quantities, need dates, hubs, storage and delay costs are illustrative assumptions until the team supplies them.",
                    "Supplier ranking is a proxy (evidence + Elia link + framework), not the full 7-factor score.",
                    "Transport cost (transport-v1) is not yet in code; hub choice is by project region."],
    }
