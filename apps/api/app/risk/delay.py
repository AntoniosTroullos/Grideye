"""Project delay & equipment-cost screening model (``delay-v1`` + ``delay-cost-v1``).

Turns a tracked project's live ``risk-radar-v1`` signals (permit ladder stage and matched
multilingual risk categories) into transparent, rule-based delay ranges (months) and
equipment price-shock bounds, then passes them to the deterministic financial engine
(``apps/api/app/finance/engine.py``).

Rules:
* No LLM arithmetic and no invented probabilities.
* Illustrative CAPEX/revenue defaults are explicitly tagged ``illustrative_screening_default``
  and are NOT official Elia Group budgets; users override them with actual figures.
* Scenario weights default to user-editable assumptions (50% / 35% / 15%) and are never
  presented as calibrated probabilities.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..finance.engine import evaluate_delay_and_capex, evaluate_weighted_exposure
from ..reference import grid_projects
from . import radar, taxonomy

VERSION = "delay-v1"

#: Rule-based delay ranges (months: base, stressed, severe) per permit ladder stage.
PERMIT_STAGE_DELAY_MONTHS: dict[str, tuple[int, int, int, str]] = {
    "annulled": (18, 24, 36, "Permit annulled: full re-permitting and environmental re-assessment required"),
    "suspended": (10, 15, 24, "Permit suspended / works halted pending court or council decision"),
    "appeal_filed": (6, 10, 16, "Appeal filed at administrative council or court; review window delays works"),
    "public_inquiry": (2, 4, 8, "Public inquiry open; conditions or routing revisions may extend schedule"),
    "appeal_rejected": (0, 2, 4, "Appeal rejected; residual schedule contingency only"),
    "permit_granted": (0, 1, 3, "Permit granted; residual administrative or mobilization buffer only"),
}

#: Additive schedule slip (months: base, stressed, severe) when a risk category has active signals.
CATEGORY_DELAY_MONTHS: dict[str, tuple[int, int, int, str]] = {
    "contractor_supply": (3, 6, 10, "Contractor or HV equipment supply-chain tightness / lead-time slip"),
    "environment": (2, 5, 9, "Protected species, Natura 2000, nitrogen or archaeology mitigation studies"),
    "cost_schedule": (2, 5, 9, "Publicly reported cost escalation or schedule slip"),
    "opposition": (1, 3, 6, "Local/municipal opposition driving consultation or route adjustments"),
    "weather_climate": (1, 2, 5, "Extreme weather / flood / offshore storm construction window loss"),
    "sabotage_physical": (1, 3, 6, "Site security remediation or physical damage repair"),
    "cyber_hybrid": (0, 2, 4, "Security audit / OT hardening hold before commissioning"),
}

#: Illustrative equipment price shock % (base, stressed, severe) when supply/cost signals appear.
EQUIP_SHOCK_BY_CATEGORY: dict[str, tuple[float, float, float, str]] = {
    "contractor_supply": (8.0, 18.0, 28.0, "HV cable, transformer & switchgear supply tightness (EU TED procurement benchmark)"),
    "cost_schedule": (5.0, 12.0, 22.0, "Reported project cost pressure and contractor re-pricing"),
}

#: Illustrative screening financial defaults by project kind (NOT official Elia Group budgets).
KIND_SCREENING_DEFAULTS: dict[str, dict[str, float]] = {
    "offshore_hub": {
        "capex_m_eur": 1200.0,
        "annual_revenue_m_eur": 155.0,
        "opex_m_eur_per_year": 24.0,
        "lifetime_years": 30.0,
        "discount_rate_pct": 6.5,
        "construction_years": 4.0,
        "delay_cost_m_eur_per_month": 5.5,
        "equipment_share_pct": 50.0,
        "mitigation_cost_m_eur": 35.0,
    },
    "onshore_line": {
        "capex_m_eur": 600.0,
        "annual_revenue_m_eur": 80.0,
        "opex_m_eur_per_year": 11.0,
        "lifetime_years": 35.0,
        "discount_rate_pct": 6.5,
        "construction_years": 3.0,
        "delay_cost_m_eur_per_month": 3.2,
        "equipment_share_pct": 42.0,
        "mitigation_cost_m_eur": 18.0,
    },
    "interconnector": {
        "capex_m_eur": 1400.0,
        "annual_revenue_m_eur": 180.0,
        "opex_m_eur_per_year": 26.0,
        "lifetime_years": 30.0,
        "discount_rate_pct": 7.0,
        "construction_years": 4.0,
        "delay_cost_m_eur_per_month": 6.0,
        "equipment_share_pct": 55.0,
        "mitigation_cost_m_eur": 40.0,
    },
    "onshore_hvdc": {
        "capex_m_eur": 1800.0,
        "annual_revenue_m_eur": 225.0,
        "opex_m_eur_per_year": 32.0,
        "lifetime_years": 35.0,
        "discount_rate_pct": 6.5,
        "construction_years": 5.0,
        "delay_cost_m_eur_per_month": 7.0,
        "equipment_share_pct": 48.0,
        "mitigation_cost_m_eur": 45.0,
    },
}

DEFAULT_CASE_WEIGHTS = (0.50, 0.35, 0.15)  # Calm / Stressed / Severe (user-editable)
MAX_DELAY_MONTHS = (30, 42, 60)


def _find_project(project_key: str) -> dict:
    for pr in grid_projects.PROJECTS:
        if pr["key"] == project_key:
            return pr
    valid = ", ".join(p["key"] for p in grid_projects.PROJECTS)
    raise ValueError(f"Unknown project_key '{project_key}'. Valid keys: {valid}")


def estimate_delay_from_radar(project_radar: dict) -> dict:
    """Pure deterministic signal-to-delay estimation from a ``risk-radar-v1`` project entry."""
    drivers: list[dict] = []
    base_m = stressed_m = severe_m = 0

    stage_info = project_radar.get("permit_stage")
    stage_key = stage_info["value"] if stage_info else None
    if stage_key and stage_key in PERMIT_STAGE_DELAY_MONTHS:
        b, s, v, reason = PERMIT_STAGE_DELAY_MONTHS[stage_key]
        base_m += b
        stressed_m += s
        severe_m += v
        drivers.append(
            {
                "driver": f"permit_stage:{stage_key}",
                "label": stage_info.get("label", stage_key),
                "months": {"base": b, "stressed": s, "severe": v},
                "reason": f"{reason} (evidence: {stage_info.get('status', 'unknown')})",
            }
        )

    cat_keys = {c["key"] for c in project_radar.get("categories", []) if c.get("weight", 0) > 0}
    equip_base = equip_stressed = equip_severe = 0.0
    equip_reasons: list[str] = []

    for ck in sorted(cat_keys):
        if ck in CATEGORY_DELAY_MONTHS:
            b, s, v, reason = CATEGORY_DELAY_MONTHS[ck]
            base_m += b
            stressed_m += s
            severe_m += v
            drivers.append(
                {
                    "driver": f"category:{ck}",
                    "label": taxonomy.CATEGORIES[ck]["label"],
                    "months": {"base": b, "stressed": s, "severe": v},
                    "reason": reason,
                }
            )
        if ck in EQUIP_SHOCK_BY_CATEGORY:
            eb, es, ev, ereason = EQUIP_SHOCK_BY_CATEGORY[ck]
            equip_base = max(equip_base, eb)
            equip_stressed = max(equip_stressed, es)
            equip_severe = max(equip_severe, ev)
            equip_reasons.append(ereason)

    # Even if a project is currently quiet in the news window, offer a transparent illustrative screening range
    if not drivers:
        base_m, stressed_m, severe_m = 0, 6, 12
        equip_base, equip_stressed, equip_severe = 0.0, 10.0, 20.0
        drivers.append(
            {
                "driver": "quiet_baseline",
                "label": "No active risk signals in window",
                "months": {"base": 0, "stressed": 6, "severe": 12},
                "reason": "Project currently has no active risk-radar signals; stressed/severe values are illustrative screening stress tests.",
            }
        )
        equip_reasons.append("Illustrative HV equipment cost stress (+10% / +20%) when no active supply signals exist.")

    base_m = min(base_m, MAX_DELAY_MONTHS[0])
    stressed_m = min(max(stressed_m, base_m), MAX_DELAY_MONTHS[1])
    severe_m = min(max(severe_m, stressed_m), MAX_DELAY_MONTHS[2])

    return {
        "version": VERSION,
        "data_origin": "model",
        "delay_months": {"base": base_m, "stressed": stressed_m, "severe": severe_m},
        "equipment_price_shock_pct": {"base": equip_base, "stressed": equip_stressed, "severe": equip_severe},
        "equipment_shock_reason": "; ".join(equip_reasons) if equip_reasons else "No equipment price shock driver matched; adjust manually for what-if screening.",
        "drivers": drivers,
        "note": "Rule-based schedule-slip screening from public risk-radar signals (delay-v1). Not a forecast or probability; override any parameter with project-specific assumptions.",
    }


def evaluate_project_delay_impact(
    db: Session,
    org_id: int,
    *,
    project_key: str,
    days: int = 180,
    overrides: dict | None = None,
    case_weights: tuple[float, float, float] | None = None,
    weight_origin: str = "user_editable_default",
) -> dict:
    """Full Wave 1 pipeline: Risk Radar -> delay-v1 -> delay-cost-v1 -> explicit-weight exposure."""
    pr = _find_project(project_key)
    pr_radar = radar.project_risk(db, org_id, pr, days)
    delay_est = estimate_delay_from_radar(pr_radar)

    kind_defaults = KIND_SCREENING_DEFAULTS.get(pr["kind"], KIND_SCREENING_DEFAULTS["onshore_line"])
    ov = overrides or {}
    assumptions = {
        **kind_defaults,
        "delay_months": float(delay_est["delay_months"]["stressed"]),
        "equipment_price_shock_pct": float(delay_est["equipment_price_shock_pct"]["stressed"]),
        "mitigation_delay_reduction_pct": 50.0,
        "mitigation_equip_reduction_pct": 35.0,
        "disruption_cost_m_eur": 0.0,
        **{k: float(v) for k, v in ov.items() if v is not None},
    }

    has_user_financials = any(k in ov and ov[k] is not None for k in ("capex_m_eur", "annual_revenue_m_eur", "opex_m_eur_per_year"))
    assumptions_origin = "user_override" if has_user_financials else "illustrative_screening_default"

    fin = evaluate_delay_and_capex(assumptions)

    w_calm, w_stress, w_severe = case_weights or DEFAULT_CASE_WEIGHTS
    # Anchor the 3 exposure cases cleanly to either the user's chosen stressed delay/shock or delay-v1
    stress_delay = assumptions["delay_months"]
    stress_equip = assumptions["equipment_price_shock_pct"]
    severe_delay = max(float(delay_est["delay_months"]["severe"]), round(stress_delay * 1.5, 1))
    severe_equip = max(float(delay_est["equipment_price_shock_pct"]["severe"]), round(stress_equip * 1.5, 1))

    exposure = evaluate_weighted_exposure(
        assumptions,
        cases=[
            {"name": "calm", "weight": w_calm, "delay_months": 0.0, "equipment_price_shock_pct": 0.0, "reason": "On-schedule baseline without additional equipment shock"},
            {"name": "stressed", "weight": w_stress, "delay_months": stress_delay, "equipment_price_shock_pct": stress_equip, "reason": "Active risk-case delay and equipment cost shock"},
            {"name": "severe", "weight": w_severe, "delay_months": severe_delay, "equipment_price_shock_pct": severe_equip, "reason": "Compounded severe schedule slip and equipment escalation"},
        ],
        weight_origin=weight_origin,
    )

    return {
        "version": VERSION,
        "finance_version": fin["engine_version"],
        "data_origin": "model",
        "assumptions_origin": assumptions_origin,
        "assumptions_note": (
            "Financial figures include user overrides."
            if has_user_financials
            else "CAPEX, revenue and OPEX are illustrative screening defaults by asset class, NOT official Elia Group project budgets. Edit them to run project-specific numbers."
        ),
        "project": {
            "key": pr_radar["key"],
            "name": pr_radar["name"],
            "kind": pr_radar["kind"],
            "stage": pr_radar["stage"],
            "operator": pr_radar["operator"],
            "risk_index": pr_radar["risk_index"],
            "permit_stage": pr_radar["permit_stage"],
            "signal_count": pr_radar["signal_count"],
            "categories": pr_radar["categories"],
        },
        "delay_estimate": delay_est,
        "assumptions_used": assumptions,
        "financial_impact": fin,
        "weighted_exposure": exposure,
    }
