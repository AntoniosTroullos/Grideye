"""Role-specific implications: the same event, different departmental lenses.

These are *analysis*, not facts, and are stored separately from the event summary with
``generated_by``. The rule-based generator always runs; an LLM can replace the text
when configured, but never the evidence fields.
"""

from __future__ import annotations

ROLE_LABELS = {
    "market_intel": "Market Intelligence & Partnerships",
    "strategy_finance": "Strategy, M&A & Finance",
    "grid_engineering": "Grid Planning, Engineering & Procurement",
    "regulatory": "Regulatory Affairs & Public Policy",
    "executive": "Executive & Project Management",
    "innovation": "Innovation & Technology",
}


def build(event_type: str, *, companies: list[dict], techs: list[str], countries: list[str], status: str,
          exposed_projects: list[str], supplier_of: list[str], amount_m_eur: float | None, capacity_mw: float | None,
          legal_stage: str | None) -> dict:
    names = ", ".join(c["name"] for c in companies[:3]) or "the companies involved"
    tech = ", ".join(techs[:3]) or "the technology concerned"
    geo = ", ".join(countries[:3]) or "the affected market"
    caveat = "" if status in ("confirmed", "corroborated") else " (evidence is still " + status + "; verify before acting)"
    size = []
    if amount_m_eur:
        size.append(f"≈ EUR {amount_m_eur:,.0f} m")
    if capacity_mw:
        size.append(f"{capacity_mw:,.0f} MW")
    size_s = f" ({', '.join(size)})" if size else ""
    proj = ", ".join(exposed_projects) if exposed_projects else ""

    out: dict[str, list[str]] = {k: [] for k in ROLE_LABELS}
    if event_type == "acquisition":
        out["executive"] += [f"Ownership change at {names}{size_s} may alter counterparties on strategic projects{caveat}.", "Decide whether a board-level briefing is needed."]
        out["market_intel"] += [f"Re-assess partnership status and contacts at {names}; key relationships may change.", "Check whether competing TSOs or investors gain access to the same capabilities."]
        out["strategy_finance"] += [f"Screen deal rationale and valuation signals{size_s}; compare with internal target list.", "Update competitor-strategy tracker and consider counter-moves."]
        out["grid_engineering"] += [f"Supplier exposure: {names} supplies {', '.join(supplier_of)}." if supplier_of else "Check whether the new owner affects supply, warranties or service of installed equipment.", "Confirm continuity of framework agreements and lead times."]
        out["innovation"] += [f"Technology portfolio consolidation in {tech}; review open evaluations."]
        out["regulatory"] += ["Check whether the transaction requires merger-control or FDI screening relevant to grid assets."]
    elif event_type == "supply_disruption":
        out["grid_engineering"] += [f"Potential delay or cost impact on {proj or 'projects sourcing from ' + names}{caveat}.", "Identify alternative suppliers and current lead times."]
        out["executive"] += [f"Schedule risk on {proj or 'the portfolio'}; consider mitigation decision."]
        out["strategy_finance"] += ["Quantify CAPEX and schedule variance under a delay scenario."]
        out["market_intel"] += [f"Monitor knock-on effects on partners sourcing from {names}."]
        out["regulatory"] += ["Assess whether delays affect regulated commissioning deadlines."]
        out["innovation"] += ["Look for alternative technologies or suppliers with verified deployments."]
    elif event_type == "regulatory":
        stage = {"draft_proposal": "a draft proposal", "consultation": "an open consultation", "adopted": "adopted legislation", "in_force": "a legal requirement in force"}.get(legal_stage or "", "a regulatory development")
        out["regulatory"] += [f"This is {stage}; map obligations and deadlines for {geo}.", "Prepare position or compliance action."]
        out["executive"] += [f"Regulatory change ({stage}) may affect allowed revenues or project timelines."]
        out["grid_engineering"] += ["Check technical requirements (network codes, connection rules) for planned assets."]
        out["strategy_finance"] += ["Assess impact on regulated asset base, tariffs and investment plan."]
        out["market_intel"] += ["Identify market participants that benefit or lose from the change."]
        out["innovation"] += ["Check whether new rules create room for innovative solutions or pilots."]
    elif event_type in ("investment", "capital_markets"):
        out["strategy_finance"] += [f"Capital deployment signal{size_s} in {tech} / {geo}; benchmark against internal pipeline."]
        out["market_intel"] += [f"{names} may seek grid connections or partners; potential business-development lead."]
        out["grid_engineering"] += [f"New {tech} capacity{size_s} may require connection studies; run a preliminary network scenario." if capacity_mw else "Monitor for connection requests linked to this investment."]
        out["executive"] += [f"Material capital move by {names}{caveat}."]
        out["innovation"] += [f"Investment trend in {tech}."]
        out["regulatory"] += ["Check permitting and connection-queue rules that apply."]
    elif event_type in ("partnership", "market_entry"):
        out["market_intel"] += [f"New alliance/market move by {names}; evaluate as partner candidate or competitive threat."]
        out["strategy_finance"] += ["Assess competitive positioning and potential deal implications."]
        out["innovation"] += [f"Possible access to {tech} capabilities."]
        out["executive"] += [f"Strategic landscape shift in {geo}."]
        out["grid_engineering"] += ["Check impact on supplier landscape and interoperability."]
        out["regulatory"] += ["Check competition-law or unbundling implications if a TSO is involved."]
    elif event_type == "grid_incident":
        out["grid_engineering"] += [f"Review exposure of comparable assets{(' (' + proj + ')') if proj else ''}; check lessons learned{caveat}."]
        out["executive"] += ["Assess operational and reputational exposure; GRIDEYE does not replace operational emergency systems."]
        out["regulatory"] += ["Monitor regulator reaction and potential new resilience requirements."]
        out["market_intel"] += ["Track impact on neighbouring TSOs and market flows."]
        out["strategy_finance"] += ["Estimate financial exposure if similar assets are affected."]
        out["innovation"] += ["Identify monitoring or resilience technologies relevant to the incident."]
    elif event_type in ("technology", "project_milestone", "contract_award"):
        out["innovation"] += [f"Evidence point for {tech}; update technology readiness assessment of {names}."]
        out["grid_engineering"] += [f"Check applicability of {tech} to planned projects and procurement." + (f" {names} supplies {', '.join(supplier_of)}." if supplier_of else "")]
        out["market_intel"] += [f"Potential partner signal from {names}."]
        out["strategy_finance"] += ["Track commercial traction and investment implications."]
        out["executive"] += [f"Notable development in {tech}."]
        out["regulatory"] += ["Check whether standards or approvals are needed for deployment."]
    else:
        for k in out:
            out[k].append(f"General development involving {names}; monitor.")
    return {"by_role": out, "generated_by": "rules-v1", "label": "Analysis generated from rules, not a verified fact"}
