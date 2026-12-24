"""Documented, explainable scores. Every function returns (value, explanation).

The criteria below are copied verbatim into docs/DATA_MODEL.md#scoring; change both
together. Scores are separate on purpose:

* severity   (1-5)   how consequential the event is if true
* confidence (0-1)   how well the evidence supports that it is true
* relevance  (0-100) how much it matters to a European grid operator (scoring-v4: every operator and country the same)
* urgency            how soon someone should look
* priority   P0-P3   routing class derived from the three above
"""

from __future__ import annotations

from dataclasses import dataclass

SEVERITY_BASE = {
    "grid_incident": 4, "supply_disruption": 2, "acquisition": 3, "regulatory": 3, "capital_markets": 2,
    "investment": 2, "contract_award": 2, "partnership": 2, "project_milestone": 2, "technology": 2,
    "market_entry": 2, "leadership": 1, "general": 1,
    # scoring-v3: risk types for the security risk radar; reports and studies are background.
    "security_threat": 4, "extreme_weather": 3, "permit_decision": 3, "publication": 1,
}

TYPE_RELEVANCE = {
    "regulatory": 15, "grid_incident": 15, "supply_disruption": 15, "acquisition": 12, "investment": 10,
    "capital_markets": 8, "technology": 8, "contract_award": 8, "partnership": 8, "project_milestone": 8,
    "market_entry": 8, "leadership": 3, "general": 2,
    "security_threat": 15, "extreme_weather": 12, "permit_decision": 15, "publication": 5,
}

RELATIONSHIP_POINTS = {"partner": 30, "supplier": 30, "competitor": 25, "target": 25, "watch": 20, "peer": 15}
PRIORITY_TECHNOLOGIES = {"HVDC", "offshore wind", "battery storage", "grid-enhancing technologies", "cables", "transformers", "interconnector", "substations"}

TIER_CONFIDENCE = {1: 0.75, 2: 0.5, 3: 0.3}
OFFICIAL_CATEGORIES = {"official_company", "tso", "regulator", "eu_institution"}


def severity(event_type: str, amount_m_eur: float | None, capacity_mw: float | None, affects_org_asset: bool, legal_stage: str | None) -> tuple[int, dict]:
    base = SEVERITY_BASE.get(event_type, 1)
    expl = {"base": {"value": base, "reason": f"base severity for {event_type}"}}
    if event_type == "regulatory" and legal_stage == "in_force":
        base += 1
        expl["legal_stage"] = {"value": 1, "reason": "legal requirement in force"}
    big = (amount_m_eur or 0) >= 500 or (capacity_mw or 0) >= 1000
    if big:
        base += 1
        expl["magnitude"] = {"value": 1, "reason": "amount >= EUR 500 m or capacity >= 1,000 MW"}
    if affects_org_asset:
        base += 1
        expl["exposure"] = {"value": 1, "reason": "affects an organization asset or project"}
    return min(base, 5), expl


@dataclass
class EvidenceDoc:
    publisher: str
    trust_tier: int
    category: str
    is_independent: bool
    publisher_is_subject: bool


def evidence(docs: list[EvidenceDoc], polarities: list[str], superseded: bool = False) -> tuple[str, float, int, dict]:
    """Return (status, confidence, independent_source_count, explanation).

    Status rules, first match wins:
      superseded   a newer event replaces this one
      disputed     at least one claim asserts and another denies
      confirmed    an independent primary source (tier 1, official category, or the subject
                   company itself) reports it
      corroborated two or more independent publishers report it
      unverified   otherwise
    Social posts (category ``social``) never count as independent publishers (scoring-v2).
    Syndicated/near-duplicate copies (is_independent=False) never count as corroboration,
    and multiple documents from the same publisher count once.
    """
    # Social posts (category "social") show what communities say; they never count as corroboration or confirmation.
    independent = {d.publisher.lower(): d for d in docs if d.is_independent and d.category != "social"}
    n_ind = len(independent)
    best_tier = min((d.trust_tier for d in independent.values()), default=3)
    conf = TIER_CONFIDENCE.get(best_tier, 0.3)
    expl = {"best_source_tier": {"value": best_tier, "reason": f"base confidence {conf} for best independent source tier {best_tier}"}}
    extra = min(0.2, 0.1 * max(0, n_ind - 1))
    if extra:
        conf += extra
        expl["corroboration"] = {"value": extra, "reason": f"{n_ind} independent publishers (+0.1 each beyond the first, max +0.2)"}
    social = {d.publisher.lower() for d in docs if d.category == "social"}
    if social:
        expl["social"] = {"value": 0, "reason": f"{len(social)} social communities discuss it; social posts never corroborate"}
    syndicated = sum(1 for d in docs if not d.is_independent)
    if syndicated:
        expl["syndication"] = {"value": 0, "reason": f"{syndicated} syndicated/duplicate copies ignored for corroboration"}
    asserts = polarities.count("assert")
    denies = polarities.count("deny")
    uncertain = polarities.count("uncertain")
    disputed = denies > 0 and (asserts > 0 or uncertain > 0)
    if disputed:
        conf -= 0.25
        expl["dispute"] = {"value": -0.25, "reason": f"{denies} denying claim(s) against {asserts + uncertain} supporting"}
    elif uncertain and uncertain >= asserts:
        conf -= 0.15
        expl["hedged_language"] = {"value": -0.15, "reason": "most claims use hedged language (reportedly, in talks, could)"}
    conf = round(max(0.05, min(0.98, conf)), 2)

    primary = any(d.trust_tier == 1 and (d.category in OFFICIAL_CATEGORIES or d.publisher_is_subject) or d.publisher_is_subject for d in independent.values())
    if superseded:
        status = "superseded"
    elif disputed:
        status = "disputed"
    elif primary:
        status = "confirmed"
    elif n_ind >= 2:
        status = "corroborated"
    else:
        status = "unverified"
    expl["status_rule"] = {"value": status, "reason": {
        "superseded": "replaced by a newer event",
        "disputed": "contradictory claims present",
        "confirmed": "reported by an independent primary/official source",
        "corroborated": f"{n_ind} independent publishers",
        "unverified": "single independent publisher, no primary source",
    }[status]}
    return status, conf, n_ind, expl


def relevance(
    *,
    event_type: str,
    countries: list[str],
    region: str | None,
    company_relationships: list[str],
    has_internal_knowledge: bool,
    affects_org_asset: bool,
    techs: list[str],
    home: set[str],
    neighbours: set[str],
) -> tuple[int, dict]:
    expl: dict = {}
    rel_pts = max((RELATIONSHIP_POINTS.get(r, 0) for r in company_relationships), default=0)
    if has_internal_knowledge:
        rel_pts += 10
    rel_pts = min(rel_pts, 35)
    if rel_pts:
        expl["companies"] = {"value": rel_pts, "reason": f"involves companies with relationship {sorted(set(company_relationships)) or ['—']}" + ("; internal knowledge exists" if has_internal_knowledge else "")}
    geo = 0
    if any(c in home for c in countries):
        geo, why = 25, "European market"
    elif any(c in neighbours for c in countries):
        geo, why = 15, "neighbouring / interconnected market"
    elif region and region.lower() in ("north sea", "baltic sea"):
        geo, why = 15, "North/Baltic Sea offshore region"
    elif countries:
        geo, why = 5, "other market"
    if geo:
        expl["geography"] = {"value": geo, "reason": why}
    t = TYPE_RELEVANCE.get(event_type, 2)
    expl["event_type"] = {"value": t, "reason": f"importance of {event_type} to a TSO"}
    exp = 25 if affects_org_asset else 0
    if exp:
        expl["exposure"] = {"value": exp, "reason": "linked to an organization asset or project"}
    tech = 5 if PRIORITY_TECHNOLOGIES & set(techs) else 0
    if tech:
        expl["technology"] = {"value": tech, "reason": "priority grid technology"}
    return min(100, rel_pts + geo + t + exp + tech), expl


def urgency(event_type: str, severity_value: int, affects_org_asset: bool, days_to_deadline: int | None) -> str:
    if event_type in ("grid_incident", "supply_disruption") and affects_org_asset:
        return "immediate"
    if severity_value >= 4 or (days_to_deadline is not None and 0 <= days_to_deadline <= 14):
        return "high"
    if event_type in ("leadership", "general"):
        return "low"
    return "normal"


def priority(severity_value: int, relevance_value: int, urgency_value: str) -> tuple[str, str]:
    if severity_value >= 4 and relevance_value >= 70 and urgency_value in ("immediate", "high"):
        return "P0", "severity >= 4, relevance >= 70 and urgent"
    if (severity_value >= 3 and relevance_value >= 55) or relevance_value >= 80:
        return "P1", "severity >= 3 with relevance >= 55, or relevance >= 80"
    if relevance_value >= 35:
        return "P2", "relevance >= 35"
    return "P3", "general information"
