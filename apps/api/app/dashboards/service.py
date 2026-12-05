"""Role dashboards. Every metric is computed from stored data at request time and
returned with a unit, a definition and an ``as_of`` timestamp."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import (
    Alert,
    Company,
    Event,
    EventCompany,
    FollowUpTask,
    Investment,
    KnowledgeRequest,
    Meeting,
    MeetingParticipant,
    Opportunity,
    Project,
    ProjectCompany,
    Scenario,
    Source,
)
from ..finance.engine import evaluate_scenario_assumptions
from ..routers.common import event_summary, iso, meeting_summary

# The IPO / capital-markets activity index is configurable. Definition (v1): count of
# capital_markets events in the window, weighted by evidence status
# (confirmed 1.0, corroborated 0.8, unverified 0.4, disputed 0.2). Documented in docs/DATA_MODEL.md.
IPO_INDEX_WEIGHTS = {"confirmed": 1.0, "corroborated": 0.8, "unverified": 0.4, "disputed": 0.2, "superseded": 0.0}


def kpi(key, label, value, unit, definition, *, delta=None, tone=None, link=None):
    return {"key": key, "label": label, "value": value, "unit": unit, "definition": definition, "delta": delta, "tone": tone, "link": link}


def _events(db: Session, p: Principal, days: int):
    return db.scalars(select(Event).where(Event.org_id == p.org_id, Event.is_noise.is_(False), Event.first_published_at >= utcnow() - timedelta(days=days))).unique().all()


def build(db: Session, p: Principal, role: str, days: int = 30) -> dict:
    now = utcnow()
    evs = _events(db, p, days)
    live = [e for e in evs if e.status != "superseded"]
    prev = db.scalars(select(Event).where(Event.org_id == p.org_id, Event.is_noise.is_(False), Event.first_published_at < now - timedelta(days=days), Event.first_published_at >= now - timedelta(days=2 * days))).unique().all()
    projects = db.scalars(select(Project).where(Project.org_id == p.org_id)).all()
    win = f"last {days} days"
    common = {
        "feed": [event_summary(e) for e in sorted(live, key=lambda e: (e.priority, -(e.first_published_at.timestamp() if e.first_published_at else 0)))[:12]],
        "freshness": _freshness(db, p),
        "as_of": now.isoformat(),
        "window_days": days,
    }
    by_type: dict[str, int] = {}
    for e in live:
        by_type[e.event_type] = by_type.get(e.event_type, 0) + 1
    common["by_type"] = [{"type": k, "count": v} for k, v in sorted(by_type.items(), key=lambda kv: -kv[1])]
    daily: dict[str, int] = {}
    for e in live:
        d = e.first_published_at.date().isoformat()
        daily[d] = daily.get(d, 0) + 1
    common["timeline"] = [{"date": (now - timedelta(days=i)).date().isoformat(), "events": daily.get((now - timedelta(days=i)).date().isoformat(), 0)} for i in range(min(days, 30) - 1, -1, -1)]
    my_meetings = db.scalars(select(Meeting).join(MeetingParticipant, MeetingParticipant.meeting_id == Meeting.id).where(MeetingParticipant.employee_id == p.employee_id, Meeting.starts_at >= now, Meeting.starts_at <= now + timedelta(days=14)).order_by(Meeting.starts_at)).unique().all()
    common["meetings"] = [meeting_summary(db, m) for m in my_meetings]
    opps = db.scalars(select(Opportunity).where(Opportunity.org_id == p.org_id).order_by(desc(Opportunity.score))).all()

    if role == "market_intel":
        partners = db.scalars(select(Company).where(Company.org_id == p.org_id, Company.org_relationship.in_(["partner", "supplier"]))).all()
        partner_ids = {c.id for c in partners}
        partner_updates = [e for e in live if partner_ids & {ec.company_id for ec in e.companies}]
        candidates = [o for o in opps if o.opportunity_type in ("partnership", "technology_pilot", "supplier")]
        kpis = [
            kpi("opportunities", "Top market opportunities", len([o for o in opps if o.score >= 60]), "opportunities", "Open opportunities with score >= 60 (scored 0-100)", link="/companies"),
            kpi("unique_events", "Unique market events", len(live), "events", f"Distinct events (articles deduplicated) detected, {win}", delta=len(live) - len(prev), link="/market"),
            kpi("relevant", "Events relevant to Elia", len([e for e in live if e.relevance >= 50]), "events", "Relevance score >= 50/100 (documented criteria)"),
            kpi("high_priority", "High-priority events", len([e for e in live if e.priority in ("P0", "P1")]), "events", "Priority P0 or P1", tone="warn"),
            kpi("verified", "Verified events", len([e for e in live if e.status in ("confirmed", "corroborated")]), "events", "Evidence status confirmed or corroborated"),
            kpi("partner_updates", "Partner updates", len(partner_updates), "events", "Events involving current partners or suppliers"),
            kpi("partner_candidates", "New partner candidates", len(candidates), "companies", "Partnership / supplier / pilot opportunities identified"),
            kpi("followups", "Pending follow-ups", db.scalar(select(func.count()).select_from(FollowUpTask).where(FollowUpTask.assignee_id == p.employee_id, FollowUpTask.status == "open")) or 0, "tasks", "Your open follow-up tasks"),
        ]
        panels = {"opportunities": [_opp(db, o) for o in opps[:6]], "partner_updates": [event_summary(e) for e in partner_updates[:6]]}
    elif role == "strategy_finance":
        inv_events = [e for e in live if e.event_type in ("investment", "acquisition", "capital_markets")]
        capital = sum(e.amount_m_eur or 0 for e in inv_events if e.status != "disputed")
        competitors = {c.id for c in db.scalars(select(Company).where(Company.org_id == p.org_id, Company.org_relationship == "competitor"))}
        comp_moves = [e for e in live if competitors & {ec.company_id for ec in e.companies}]
        portfolio = db.scalars(select(Investment).where(Investment.org_id == p.org_id, Investment.is_org_portfolio.is_(True))).all()
        pipeline = sum(i.amount_m_eur or 0 for i in portfolio if i.stage in ("pipeline", "screening"))
        weighted_irr = _weighted_irr(projects)
        sc = db.scalar(select(Scenario).where(Scenario.org_id == p.org_id).order_by(Scenario.id))
        sc_res = evaluate_scenario_assumptions(sc.assumptions) if sc else None
        ipo_idx = round(sum(IPO_INDEX_WEIGHTS.get(e.status, 0) for e in live if e.event_type == "capital_markets"), 1)
        kpis = [
            kpi("signals", "Investment opportunities & signals", len(inv_events), "events", f"Investment, M&A and capital-market events, {win}"),
            kpi("capital", "Announced capital", round(capital, 1), "EUR m", "Sum of amounts in investment/M&A/IPO events (excl. disputed); not deduplicated across deal stages"),
            kpi("competitor_moves", "Competitor strategic moves", len(comp_moves), "events", "Events involving companies tagged competitor"),
            kpi("targets", "Strategic targets", len([o for o in opps if o.opportunity_type in ("acquisition", "partnership")]), "companies", "Acquisition/partnership opportunities"),
            kpi("portfolio_value", "Investment portfolio value", round(sum(pr.capex_m_eur or 0 for pr in projects), 0), "EUR m", "Sum of approved project CAPEX (book value proxy, synthetic)"),
            kpi("capex_pipeline", "CAPEX pipeline", round(pipeline, 0), "EUR m", "Portfolio investments in pipeline or screening stage"),
            kpi("portfolio_irr", "Portfolio IRR (expected)", weighted_irr, "%", "CAPEX-weighted expected project IRR from project records (synthetic inputs)"),
            kpi("scenario_npv", "Scenario NPV", sc_res["npv_m_eur"] if sc_res else None, "EUR m", f"Deterministic finance-v1 NPV of scenario '{sc.name}'" if sc else "No scenario", link="/scenarios"),
            kpi("ipo_index", "IPO & capital-market activity index", ipo_idx, "index pts", "Capital-market events weighted by evidence (confirmed 1.0, corroborated 0.8, unverified 0.4, disputed 0.2)"),
        ]
        by_tech: dict[str, float] = {}
        for e in inv_events:
            for t in e.technologies or ["other"]:
                by_tech[t] = by_tech.get(t, 0) + (e.amount_m_eur or 0)
        panels = {"deals": [event_summary(e) for e in inv_events[:8]], "competitor_moves": [event_summary(e) for e in comp_moves[:6]], "by_technology": [{"technology": k, "amount_m_eur": round(v, 1)} for k, v in by_tech.items()],
                  "targets": [_opp(db, o) for o in opps if o.opportunity_type in ("acquisition", "partnership")][:6], "scenario": {"name": sc.name, "id": sc.id, "results": sc_res} if sc else None}
    elif role == "grid_engineering":
        pcs = db.execute(select(ProjectCompany, Project, Company).join(Project, Project.id == ProjectCompany.project_id).join(Company, Company.id == ProjectCompany.company_id).where(Project.org_id == p.org_id, ProjectCompany.relation == "supplier")).all()
        otd = [pc.on_time_delivery_pct for pc, _, _ in pcs if pc.on_time_delivery_pct is not None]
        spend = sum(pc.contract_value_m_eur or 0 for pc, _, _ in pcs)
        supplier_ids = {c.id for _, _, c in pcs}
        risk_events = [e for e in live if supplier_ids & {ec.company_id for ec in e.companies} and e.event_type in ("supply_disruption", "acquisition", "capital_markets", "grid_incident")]
        affected = {pr.code for pc, pr, c in pcs if c.id in {ec.company_id for e in risk_events for ec in e.companies}}
        from ..engineering.dcpf import run_baseline

        base = run_baseline(db, p.org_id)
        kpis = [
            kpi("load", "Peak electrical load (modelled)", base["kpis"]["peak_load_mw"], "MW", "Synthetic BE+DE model, representative day, 15-min resolution — NOT operational data"),
            kpi("generation", "Generation output (modelled)", base["kpis"]["energy_generated_mwh"], "MWh/day", "Synthetic model energy over one representative day"),
            kpi("atc", "Avg. line headroom (ATC proxy)", base["kpis"]["avg_line_headroom_mw"], "MW", "Average unused thermal capacity per line, synthetic DC model"),
            kpi("losses", "Network losses (indicative)", base["kpis"]["losses_mwh"], "MWh/day", "Indicative quadratic loss estimate on synthetic model"),
            kpi("curtailment", "Renewable curtailment (modelled)", base["kpis"]["curtailment_mwh"], "MWh/day", "Renewable output above evacuation limit in synthetic model"),
            kpi("projects_at_risk", "Projects at risk", len([pr for pr in projects if pr.risk_level in ("high", "critical")]), "projects", "Projects with risk level high or critical"),
            kpi("otd", "On-time delivery", round(sum(otd) / len(otd), 1) if otd else None, "%", "Mean supplier on-time delivery across active supply contracts (synthetic records)"),
            kpi("spend", "Procurement spend (contracted)", round(spend, 1), "EUR m", "Sum of supplier contract values on active projects"),
            kpi("supplier_signals", "Supplier risk signals", len(risk_events), "events", f"Disruption/M&A/incident events involving our suppliers, {win}", tone="warn"),
            kpi("affected_projects", "Potentially affected projects", len(affected), "projects", "Projects sourcing from a supplier with a risk signal"),
        ]
        panels = {
            "suppliers": [{"company_id": c.id, "company": c.name, "project": pr.code, "scope": pc.scope, "contract_value_m_eur": pc.contract_value_m_eur, "on_time_delivery_pct": pc.on_time_delivery_pct,
                           "lead_time_weeks": pc.lead_time_weeks, "risk_signal": c.id in {ec.company_id for e in risk_events for ec in e.companies}} for pc, pr, c in pcs],
            "supplier_events": [event_summary(e) for e in risk_events[:6]], "network": base, "affected_projects": sorted(affected),
        }
    elif role == "regulatory":
        reg = [e for e in live if e.event_type == "regulatory"]
        deadlines = sorted([e for e in reg if e.deadline and e.deadline >= now.date()], key=lambda e: e.deadline)
        impacted = {pr.code for pr in projects if pr.country in {e.country for e in reg}}
        by_stage: dict[str, int] = {}
        for e in reg:
            by_stage[e.legal_stage or "unclassified"] = by_stage.get(e.legal_stage or "unclassified", 0) + 1
        kpis = [
            kpi("publications", "New regulatory publications", len(reg), "publications", f"Regulatory events, {win}"),
            kpi("high_impact", "High-impact developments", len([e for e in reg if e.severity >= 4 or e.relevance >= 60]), "events", "Severity >= 4 or relevance >= 60"),
            kpi("consultations", "Open consultations", len([e for e in reg if e.legal_stage == "consultation" and (not e.deadline or e.deadline >= now.date())]), "consultations", "Legal stage = consultation with future or no deadline"),
            kpi("affected_projects", "Potentially affected projects", len(impacted), "projects", "Projects in countries with new regulatory events (coarse screen)"),
            kpi("deadlines", "Upcoming deadlines", len(deadlines), "deadlines", "Regulatory deadlines in the future"),
            kpi("traceability", "Source traceability", f"{round(100 * sum(1 for e in reg if e.document_count > 0) / len(reg)) if reg else 100}", "%", "Share of regulatory events with at least one stored source document"),
        ]
        panels = {"developments": [event_summary(e) for e in reg], "deadlines": [event_summary(e) for e in deadlines], "by_stage": [{"stage": k, "count": v} for k, v in by_stage.items()],
                  "stage_legend": {"draft_proposal": "Draft proposal (not law)", "consultation": "Open consultation", "adopted": "Adopted (may not yet apply)", "in_force": "Legal requirement in force"}}
    elif role == "executive":
        crit = db.scalars(select(Alert).where(Alert.org_id == p.org_id, Alert.priority == "P0", Alert.status.in_(["open", "escalated"]))).all()
        at_risk = [pr for pr in projects if pr.risk_level in ("high", "critical") or pr.schedule_variance_days > 30]
        decisions = db.scalars(select(Meeting).where(Meeting.org_id == p.org_id, Meeting.starts_at >= now, Meeting.title.ilike("%committee%"))).all()
        kpis = [
            kpi("critical", "Critical alerts", len(crit), "alerts", "Open or escalated P0 alerts", tone="critical" if crit else None, link="/alerts"),
            kpi("strategic", "Strategic developments", len([e for e in live if e.priority in ("P0", "P1")]), "events", f"P0/P1 events, {win}"),
            kpi("active_projects", "Active projects", len([pr for pr in projects if pr.status != "operational"]), "projects", "Projects not yet operational"),
            kpi("at_risk", "Projects at risk", len(at_risk), "projects", "Risk high/critical or schedule slip > 30 days", tone="warn"),
            kpi("portfolio", "Portfolio value", round(sum(pr.capex_m_eur or 0 for pr in projects), 0), "EUR m", "Approved CAPEX of active portfolio (synthetic)"),
            kpi("decisions", "Decisions pending", len(decisions) + db.scalar(select(func.count()).select_from(Alert).where(Alert.org_id == p.org_id, Alert.status == "open")), "items", "Upcoming committee meetings + unacknowledged alerts"),
            kpi("milestones", "Milestone completion", round(sum(pr.milestone_completion_pct for pr in projects) / len(projects), 1) if projects else None, "%", "Average milestone completion across projects"),
            kpi("variance", "Schedule / budget variance", f"{round(sum(pr.schedule_variance_days for pr in projects) / max(1, len(projects)))} d / {round(sum(pr.budget_variance_pct for pr in projects) / max(1, len(projects)), 1)} %", "", "Average schedule slip (days) and budget variance (%) across projects"),
        ]
        panels = {"projects": [_project(pr) for pr in projects], "risks": [_project(pr) for pr in at_risk], "alerts": [{"id": a.id, "title": a.title, "status": a.status, "event_id": a.event_id} for a in crit]}
    elif role == "innovation":
        tech_events = [e for e in live if e.event_type in ("technology", "investment", "partnership", "project_milestone") or e.technologies]
        startups = db.scalars(select(Company).where(Company.org_id == p.org_id, Company.company_type == "startup")).all()
        radar: dict[str, dict] = {}
        for e in live:
            for t in e.technologies or []:
                r = radar.setdefault(t, {"technology": t, "events": 0, "verified": 0, "capital_m_eur": 0.0})
                r["events"] += 1
                r["verified"] += 1 if e.status in ("confirmed", "corroborated") else 0
                r["capital_m_eur"] += e.amount_m_eur or 0
        kpis = [
            kpi("emerging", "Emerging technologies identified", len(radar), "technologies", f"Distinct technologies in events, {win}"),
            kpi("startups", "Start-ups discovered", len(startups), "companies", "Companies of type start-up in the database"),
            kpi("investigate", "Companies requiring investigation", len([c for c in startups if (c.technology_readiness or 0) < 8]), "companies", "Start-ups with TRL < 8 or unverified claims"),
            kpi("matching", "Technologies matching internal challenges", len(set(radar) & {"grid-enhancing technologies", "battery storage", "HVDC", "transformers", "digital & AI"}), "technologies", "Overlap with internal challenge list"),
            kpi("breakthroughs", "Significant breakthroughs", len([e for e in live if e.event_type == "technology" and e.severity >= 3]), "events", "Technology events with severity >= 3"),
            kpi("deployments", "Verified commercial deployments", len([e for e in live if e.event_type == "project_milestone" and e.status in ("confirmed", "corroborated")]), "events", "Confirmed/corroborated commissioning events"),
            kpi("evaluations", "Active technology evaluations", len([pr for pr in projects if pr.project_type == "innovation"]), "evaluations", "Innovation projects in progress"),
            kpi("pilots", "Potential pilot opportunities", len([o for o in opps if o.opportunity_type == "technology_pilot"]), "opportunities", "Technology pilot opportunities"),
        ]
        panels = {"radar": sorted(radar.values(), key=lambda r: -r["events"]), "startups": [{"id": c.id, "name": c.name, "technologies": c.technologies, "trl": c.technology_readiness, "trl_evidence": c.trl_evidence, "hq_country": c.hq_country, "data_origin": c.data_origin} for c in startups],
                  "tech_events": [event_summary(e) for e in tech_events[:8]], "pilots": [_opp(db, o) for o in opps if o.opportunity_type == "technology_pilot"]}
    else:
        kpis, panels = [], {}
    from .insights import build as build_insights
    from .insights import signals

    return {"role": role, "kpis": kpis, "panels": panels, "ai": build_insights(db, p, role, days) | {"signals": signals(db, p, role)}, **common}


def _weighted_irr(projects):
    w = [(pr.capex_m_eur or 0, pr.expected_irr_pct) for pr in projects if pr.expected_irr_pct is not None]
    tot = sum(c for c, _ in w)
    return round(sum(c * i for c, i in w) / tot, 2) if tot else None


def _opp(db: Session, o: Opportunity) -> dict:
    c = db.get(Company, o.company_id) if o.company_id else None
    return {"id": o.id, "title": o.title, "type": o.opportunity_type, "score": o.score, "status": o.status, "company_id": o.company_id, "company": c.name if c else None, "rationale": o.rationale, "technology": o.technology}


def _project(pr: Project) -> dict:
    return {"id": pr.id, "code": pr.code, "name": pr.name, "status": pr.status, "risk_level": pr.risk_level, "capex_m_eur": pr.capex_m_eur, "spent_m_eur": pr.spent_m_eur,
            "budget_variance_pct": pr.budget_variance_pct, "schedule_variance_days": pr.schedule_variance_days, "milestone_completion_pct": pr.milestone_completion_pct,
            "target_date": pr.target_date.isoformat() if pr.target_date else None, "country": pr.country, "lat": pr.lat, "lon": pr.lon, "data_origin": pr.data_origin, "project_type": pr.project_type}


def _freshness(db: Session, p: Principal) -> list[dict]:
    return [{"id": s.id, "name": s.name, "adapter": s.adapter, "last_success_at": iso(s.last_success_at), "last_fetched_at": iso(s.last_fetched_at), "last_error": s.last_error, "items": s.item_count, "data_origin": s.data_origin, "is_active": s.is_active}
            for s in db.scalars(select(Source).where(Source.org_id == p.org_id).order_by(Source.adapter, Source.name))]


_ = (or_, EventCompany, KnowledgeRequest)
