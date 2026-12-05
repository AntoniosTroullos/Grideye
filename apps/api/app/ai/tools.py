"""AI tool layer. Every tool:

* checks the caller's permission (tools are filtered per role before the model sees them),
* reads only data the caller may see (``record_filter`` / ``can_read``),
* registers each record it returns in a ``CitationRegistry`` so answers cite ``[S3]``-style ids,
* returns plain data; retrieved external/uploaded text is marked untrusted.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Callable

from sqlalchemy import any_, desc, func, or_, select
from sqlalchemy.orm import Session

from ..auth.access import Principal, record_filter
from ..core.clock import utcnow
from ..core.models import (
    Asset,
    Company,
    CompanyRelationship,
    Employee,
    Event,
    EventCompany,
    EventImpact,
    InternalDocument,
    KnowledgeEntry,
    Meeting,
    MeetingNote,
    MeetingParticipant,
    Project,
    ProjectCompany,
    Scenario,
    SourceDocument,
)
from ..intel.classify import EVENT_TYPES


@dataclass
class Citation:
    id: str
    kind: str  # source, event, internal_document, knowledge, meeting_note, meeting, company, project, calculation
    title: str
    link: str | None = None
    url: str | None = None
    publisher: str | None = None
    date: str | None = None
    origin: str | None = None  # live, replay, synthetic, public_reference
    sensitivity: str | None = None
    status: str | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class CitationRegistry:
    items: dict[str, Citation] = field(default_factory=dict)
    _keys: dict[tuple, str] = field(default_factory=dict)

    def add(self, kind: str, key: Any, **kw) -> str:
        k = (kind, key)
        if k in self._keys:
            return self._keys[k]
        prefix = {"source": "S", "event": "E", "internal_document": "D", "knowledge": "K", "meeting_note": "N", "meeting": "M", "company": "C", "project": "P", "calculation": "X"}.get(kind, "R")
        n = sum(1 for c in self.items.values() if c.id.startswith(prefix)) + 1
        cid = f"{prefix}{n}"
        self.items[cid] = Citation(id=cid, kind=kind, **kw)
        self._keys[k] = cid
        return cid

    def used(self, text: str) -> list[dict]:
        return [c.as_dict() for cid, c in self.items.items() if f"[{cid}]" in text]


@dataclass
class ToolContext:
    db: Session
    principal: Principal
    cites: CitationRegistry


def _d(dt) -> str | None:
    return dt.date().isoformat() if dt else None


def _find_company(ctx: ToolContext, name_or_id: Any) -> Company | None:
    db, p = ctx.db, ctx.principal
    if isinstance(name_or_id, int) or (isinstance(name_or_id, str) and name_or_id.isdigit()):
        c = db.get(Company, int(name_or_id))
        return c if c and c.org_id == p.org_id else None
    q = str(name_or_id or "").strip()
    if not q:
        return None
    c = db.scalar(select(Company).where(Company.org_id == p.org_id, or_(func.lower(Company.name) == q.lower(), any_(Company.aliases) == q)))
    if c:
        return c
    return db.scalar(select(Company).where(Company.org_id == p.org_id, Company.name.ilike(f"%{q}%")).limit(1))


def cite_event(ctx: ToolContext, ev: Event) -> str:
    return ctx.cites.add("event", ev.id, title=ev.title, link=f"/events/{ev.id}", date=_d(ev.first_published_at), origin=ev.data_origin, status=ev.status)


def cite_doc(ctx: ToolContext, d: SourceDocument) -> str:
    return ctx.cites.add("source", d.id, title=d.title, url=d.url, publisher=d.publisher, date=_d(d.published_at), origin=d.data_origin)


def event_record(ctx: ToolContext, ev: Event, with_sources: bool = True) -> dict:
    rec = {
        "cite": cite_event(ctx, ev),
        "title": ev.title,
        "summary_untrusted": ev.summary,
        "type": EVENT_TYPES.get(ev.event_type, {}).get("label", ev.event_type),
        "evidence_status": ev.status,
        "confidence": ev.confidence,
        "priority": ev.priority,
        "severity": ev.severity,
        "relevance": ev.relevance,
        "published": _d(ev.first_published_at),
        "country": ev.country,
        "geo_precision": ev.geo_precision,
        "amount_m_eur": ev.amount_m_eur,
        "capacity_mw": ev.capacity_mw,
        "legal_stage": ev.legal_stage,
        "data_origin": ev.data_origin,
        "companies": [{"name": ec.company.name, "role": ec.role} for ec in ev.companies],
    }
    if with_sources:
        docs = ctx.db.scalars(select(SourceDocument).where(SourceDocument.event_id == ev.id).order_by(SourceDocument.trust_tier, SourceDocument.published_at)).all()
        rec["sources"] = [{"cite": cite_doc(ctx, d), "publisher": d.publisher, "independent": d.is_independent, "tier": d.trust_tier} for d in docs]
    return rec


# ---------------------------------------------------------------------------- tools


def search_events(ctx: ToolContext, query: str = "", event_type: str | None = None, days: int = 30, company: str | None = None, limit: int = 8) -> dict:
    db, p = ctx.db, ctx.principal
    stmt = select(Event).where(Event.org_id == p.org_id, Event.is_noise.is_(False), Event.status != "superseded", Event.first_published_at >= utcnow() - timedelta(days=days))
    if event_type:
        stmt = stmt.where(Event.event_type == event_type)
    if company:
        c = _find_company(ctx, company)
        if c:
            stmt = stmt.where(Event.id.in_(select(EventCompany.event_id).where(EventCompany.company_id == c.id)))
    if query:
        tsq = func.websearch_to_tsquery("english", query)
        rank = func.ts_rank(Event.search, tsq)
        stmt = stmt.where(or_(Event.search.op("@@")(tsq), Event.title.ilike(f"%{query}%"))).order_by(desc(rank), desc(Event.relevance))
    else:
        stmt = stmt.order_by(Event.priority, desc(Event.relevance), desc(Event.first_published_at))
    events = db.scalars(stmt.limit(limit)).unique().all()
    return {"events": [event_record(ctx, e) for e in events]}


def search_companies(ctx: ToolContext, query: str = "", company_type: str | None = None, technology: str | None = None, limit: int = 10) -> dict:
    db, p = ctx.db, ctx.principal
    stmt = select(Company).where(Company.org_id == p.org_id)
    if company_type:
        stmt = stmt.where(Company.company_type == company_type)
    if technology:
        stmt = stmt.where(any_(Company.technologies) == technology)
    if query:
        tsq = func.websearch_to_tsquery("english", query)
        stmt = stmt.where(or_(Company.search.op("@@")(tsq), Company.name.ilike(f"%{query}%")))
    out = []
    for c in db.scalars(stmt.limit(limit)):
        cid = ctx.cites.add("company", c.id, title=f"Company profile: {c.name}", link=f"/companies/{c.id}", origin=c.data_origin)
        out.append({"cite": cid, "name": c.name, "type": c.company_type, "hq": f"{c.hq_city or ''}, {c.hq_country or ''}", "technologies": c.technologies, "relationship_to_org": c.org_relationship,
                    "trl": c.technology_readiness, "trl_evidence": c.trl_evidence, "data_origin": c.data_origin})
    return {"companies": out}


def get_internal_knowledge(ctx: ToolContext, company: str | None = None, query: str | None = None, limit: int = 12) -> dict:
    db, p = ctx.db, ctx.principal
    stmt = select(KnowledgeEntry).where(record_filter(p, KnowledgeEntry))
    c = _find_company(ctx, company) if company else None
    if c:
        stmt = stmt.where(KnowledgeEntry.company_id == c.id)
    if query:
        tsq = func.websearch_to_tsquery("english", query)
        stmt = stmt.where(or_(KnowledgeEntry.search.op("@@")(tsq), KnowledgeEntry.content.ilike(f"%{query}%")))
    entries = db.scalars(stmt.order_by(desc(KnowledgeEntry.created_at)).limit(limit)).all()
    out = []
    for k in entries:
        author = db.get(Employee, k.author_id) if k.author_id else None
        cid = ctx.cites.add("knowledge", k.id, title=f"Internal {k.entry_type.replace('_', ' ')}" + (f" by {author.name}" if author else ""), link=f"/companies/{k.company_id}" if k.company_id else None,
                            date=_d(k.created_at), origin=k.data_origin, sensitivity=k.sensitivity)
        out.append({"cite": cid, "type": k.entry_type, "content": k.content, "author": author.name if author else None, "date": _d(k.created_at), "sensitivity": k.sensitivity, "resolved": k.resolved})
    docs_stmt = select(InternalDocument).where(record_filter(p, InternalDocument))
    if c:
        docs_stmt = docs_stmt.where(InternalDocument.company_id == c.id)
    if query and not c:
        tsq = func.websearch_to_tsquery("english", query)
        docs_stmt = docs_stmt.where(InternalDocument.search.op("@@")(tsq))
    docs = []
    for d in db.scalars(docs_stmt.limit(5)):
        cid = ctx.cites.add("internal_document", d.id, title=d.title, date=_d(d.created_at), origin=d.data_origin, sensitivity=d.sensitivity)
        docs.append({"cite": cid, "title": d.title, "excerpt_untrusted": d.content[:900], "sensitivity": d.sensitivity})
    withheld = 0
    if c:
        total = db.scalar(select(func.count()).select_from(KnowledgeEntry).where(KnowledgeEntry.company_id == c.id)) or 0
        withheld = max(0, total - db.scalar(select(func.count()).select_from(KnowledgeEntry).where(KnowledgeEntry.company_id == c.id, record_filter(p, KnowledgeEntry))))
    return {"knowledge": out, "documents": docs, "records_withheld_by_access_control": withheld}


def get_meeting_history(ctx: ToolContext, company: str) -> dict:
    db, p = ctx.db, ctx.principal
    c = _find_company(ctx, company)
    if not c:
        return {"error": f"Unknown company {company}"}
    out = []
    for m in db.scalars(select(Meeting).where(Meeting.org_id == p.org_id, Meeting.company_id == c.id).order_by(desc(Meeting.starts_at))):
        participants = {mp.employee_id for mp in m.participants if mp.employee_id}
        names = [db.get(Employee, i).name for i in participants]
        if not p.can_read(m.sensitivity, m.allowed_departments, participant_ids=participants):
            out.append({"title": "(restricted meeting)", "date": _d(m.starts_at), "participants": names, "access": "withheld"})
            continue
        cid = ctx.cites.add("meeting", m.id, title=m.title, link=f"/meetings/{m.id}", date=_d(m.starts_at), origin=m.data_origin, sensitivity=m.sensitivity)
        notes = []
        for n in db.scalars(select(MeetingNote).where(MeetingNote.meeting_id == m.id, MeetingNote.status == "confirmed")):
            if p.can_read(n.sensitivity, None, author_id=n.author_id, participant_ids=participants):
                ncid = ctx.cites.add("meeting_note", n.id, title=f"Meeting note: {m.title}", link=f"/meetings/{m.id}", date=_d(n.created_at), origin=n.data_origin, sensitivity=n.sensitivity)
                notes.append({"cite": ncid, "text": n.raw_text})
        out.append({"cite": cid, "title": m.title, "date": _d(m.starts_at), "status": m.status, "participants": names, "agenda": m.agenda, "notes": notes})
    return {"company": c.name, "meetings": out}


def get_employee_expertise(ctx: ToolContext, topic: str = "", company: str | None = None) -> dict:
    """Directory search: who knows about a topic or has worked with a company. Returns names, not restricted content."""
    db, p = ctx.db, ctx.principal
    scores: dict[int, dict] = {}

    def bump(emp: Employee, pts: int, why: str):
        if emp.id == p.employee_id:
            return
        s = scores.setdefault(emp.id, {"name": emp.name, "title": emp.title, "department": emp.department, "score": 0, "evidence": []})
        s["score"] += pts
        if why not in s["evidence"]:
            s["evidence"].append(why)

    for e in db.scalars(select(Employee).where(Employee.org_id == p.org_id)):
        for x in e.expertise or []:
            if topic and (topic.lower() in x.lower() or x.lower() in topic.lower()):
                bump(e, 3, f"listed expertise: {x}")
    c = _find_company(ctx, company) if company else None
    if c:
        for mp, m in db.execute(select(MeetingParticipant, Meeting).join(Meeting, Meeting.id == MeetingParticipant.meeting_id).where(Meeting.company_id == c.id, MeetingParticipant.employee_id.is_not(None))):
            bump(db.get(Employee, mp.employee_id), 2, f"attended '{m.title}' ({_d(m.starts_at)})")
        for k in db.scalars(select(KnowledgeEntry).where(KnowledgeEntry.company_id == c.id, KnowledgeEntry.author_id.is_not(None))):
            bump(db.get(Employee, k.author_id), 1, f"recorded internal {k.entry_type.replace('_', ' ')} on {c.name}")
        for d in db.scalars(select(InternalDocument).where(InternalDocument.company_id == c.id, InternalDocument.author_id.is_not(None))):
            bump(db.get(Employee, d.author_id), 2, f"authored '{d.title}'")
    ranked = sorted(scores.items(), key=lambda kv: -kv[1]["score"])[:5]
    return {"experts": [{"employee_id": k, **v} for k, v in ranked]}


def get_company_profile(ctx: ToolContext, company: str) -> dict:
    db, p = ctx.db, ctx.principal
    c = _find_company(ctx, company)
    if not c:
        return {"error": f"Unknown company {company}"}
    cid = ctx.cites.add("company", c.id, title=f"Company profile: {c.name}", link=f"/companies/{c.id}", origin=c.data_origin)
    rels = []
    for r in db.scalars(select(CompanyRelationship).where(CompanyRelationship.org_id == p.org_id, or_(CompanyRelationship.from_company_id == c.id, CompanyRelationship.to_company_id == c.id))):
        if not p.can_read(r.sensitivity):
            continue
        other = db.get(Company, r.to_company_id if r.from_company_id == c.id else r.from_company_id)
        rels.append({"relation": r.relation_type, "with": other.name, "description": r.description, "evidence": r.evidence_status})
    projects = []
    for pc, pr in db.execute(select(ProjectCompany, Project).join(Project, Project.id == ProjectCompany.project_id).where(ProjectCompany.company_id == c.id, Project.org_id == p.org_id)):
        pcid = ctx.cites.add("project", pr.id, title=f"Project {pr.code} {pr.name}", link="/projects", origin=pr.data_origin)
        projects.append({"cite": pcid, "project": f"{pr.code} {pr.name}", "relation": pc.relation, "scope": pc.scope, "contract_value_m_eur": pc.contract_value_m_eur,
                         "on_time_delivery_pct": pc.on_time_delivery_pct, "lead_time_weeks": pc.lead_time_weeks, "project_status": pr.status, "risk": pr.risk_level})
    events = db.scalars(select(Event).join(EventCompany, EventCompany.event_id == Event.id).where(EventCompany.company_id == c.id, Event.org_id == p.org_id).order_by(desc(Event.first_published_at)).limit(6)).unique().all()
    return {
        "cite": cid,
        "name": c.name, "type": c.company_type, "hq": f"{c.hq_city}, {c.hq_country}", "description": c.description, "ownership": c.ownership,
        "technologies": c.technologies, "countries_active": c.countries_active, "relationship_to_org": c.org_relationship,
        "financials": {"revenue_m_eur": c.revenue_m_eur, "employees": c.employees_estimate, "source": c.financials_source},
        "trl": c.technology_readiness, "trl_evidence": c.trl_evidence, "data_origin": c.data_origin,
        "relationships": rels, "org_projects": projects, "recent_events": [event_record(ctx, e) for e in events],
    }


def get_related_assets(ctx: ToolContext, company: str | None = None, event_id: int | None = None) -> dict:
    db, p = ctx.db, ctx.principal
    out = {"assets": [], "projects": []}
    if event_id:
        for i in db.scalars(select(EventImpact).where(EventImpact.event_id == event_id)):
            if i.project_id:
                pr = db.get(Project, i.project_id)
                out["projects"].append({"cite": ctx.cites.add("project", pr.id, title=f"Project {pr.code} {pr.name}", link="/projects", origin=pr.data_origin), "project": f"{pr.code} {pr.name}", "impact": i.impact, "basis": i.basis})
    c = _find_company(ctx, company) if company else None
    if c:
        for a in db.scalars(select(Asset).where(Asset.org_id == p.org_id, Asset.owner_company_id == c.id).limit(10)):
            out["assets"].append({"name": a.name, "type": a.asset_type, "capacity_mw": a.capacity_mw, "status": a.status, "data_origin": a.data_origin})
    return out


def compare_companies(ctx: ToolContext, companies: list[str]) -> dict:
    rows = []
    for name in companies[:5]:
        prof = get_company_profile(ctx, name)
        if "error" in prof:
            continue
        rows.append({k: prof[k] for k in ("cite", "name", "type", "hq", "technologies", "relationship_to_org", "trl", "financials", "data_origin")} | {"recent_event_count": len(prof["recent_events"])})
    return {"comparison": rows}


def discover_partners(ctx: ToolContext, technology: str | None = None, country: str | None = None, company_type: str | None = None, like_company: str | None = None) -> dict:
    """Candidates by technology overlap; for 'replace X' queries, competitors of X with the same technologies."""
    db, p = ctx.db, ctx.principal
    base = _find_company(ctx, like_company) if like_company else None
    techs = set(base.technologies or []) if base else ({technology} if technology else set())
    stmt = select(Company).where(Company.org_id == p.org_id, Company.company_type.not_in(["tso", "regulator", "eu_body"]))
    if company_type:
        stmt = stmt.where(Company.company_type == company_type)
    out = []
    for c in db.scalars(stmt):
        if base and c.id == base.id:
            continue
        overlap = techs & set(c.technologies or []) if techs else set(c.technologies or [])
        if techs and not overlap:
            continue
        if country and country not in (c.countries_active or []) and c.hq_country != country:
            continue
        if base and base.company_type == "supplier" and c.company_type != "supplier":
            continue
        cid = ctx.cites.add("company", c.id, title=f"Company profile: {c.name}", link=f"/companies/{c.id}", origin=c.data_origin)
        lead = db.scalar(select(func.avg(ProjectCompany.lead_time_weeks)).where(ProjectCompany.company_id == c.id))
        out.append({"cite": cid, "name": c.name, "type": c.company_type, "hq_country": c.hq_country, "technology_overlap": sorted(overlap), "trl": c.technology_readiness,
                    "trl_evidence": c.trl_evidence, "relationship_to_org": c.org_relationship, "known_lead_time_weeks": lead, "data_origin": c.data_origin})
    out.sort(key=lambda x: (-(len(x["technology_overlap"])), -(x["trl"] or 0)))
    note = "Ranking uses technology overlap and recorded TRL only; prices and capacity must be confirmed with suppliers." if out else "No candidates in the intelligence database."
    return {"candidates": out[:8], "basis": note}


def analyze_market(ctx: ToolContext, technology: str | None = None, country: str | None = None, days: int = 90) -> dict:
    db, p = ctx.db, ctx.principal
    stmt = select(Event).where(Event.org_id == p.org_id, Event.is_noise.is_(False), Event.first_published_at >= utcnow() - timedelta(days=days), Event.status != "superseded")
    if technology:
        stmt = stmt.where(any_(Event.technologies) == technology)
    if country:
        stmt = stmt.where(Event.country == country)
    evs = db.scalars(stmt).unique().all()
    by_type: dict[str, int] = {}
    capital = 0.0
    for e in evs:
        by_type[e.event_type] = by_type.get(e.event_type, 0) + 1
        if e.event_type in ("investment", "acquisition", "capital_markets") and e.amount_m_eur:
            capital += e.amount_m_eur
    return {"window_days": days, "unique_events": len(evs), "by_type": by_type, "announced_capital_m_eur": round(capital, 1),
            "top": [event_record(ctx, e, with_sources=False) for e in sorted(evs, key=lambda e: -e.relevance)[:5]]}


def get_data_validation(ctx: ToolContext) -> dict:
    """Which grid and market figures are cross-checked, fresh and plausible (validation-v1). Use before quoting live figures."""
    from ..market import validation

    v = validation.latest(ctx.db) or {}
    return {"version": validation.VERSION, "as_of": v.get("as_of"), "summary": v.get("summary"), "definition": validation.DEFINITION,
            "cross_source": [{k: c.get(k) for k in ("label", "status", "relative_diff_pct", "hours", "sources", "reason")} for c in v.get("cross_source", [])],
            "stale": [f for f in v.get("freshness", []) if f["status"] != "fresh"],
            "out_of_range": [r for r in v.get("ranges", []) if r["status"] != "ok"]}


def evaluate_strategic_scenario(ctx: ToolContext, scenario_id: int) -> dict:
    from ..finance.engine import evaluate_scenario_assumptions

    s = ctx.db.get(Scenario, scenario_id)
    if not s or s.org_id != ctx.principal.org_id:
        return {"error": "Unknown scenario"}
    res = evaluate_scenario_assumptions(s.assumptions)
    cid = ctx.cites.add("calculation", f"scenario-{s.id}", title=f"Deterministic calculation: {s.name}", link=f"/scenarios?id={s.id}", origin="calculated")
    return {"cite": cid, "scenario": s.name, "assumptions": s.assumptions, "results": res, "uncertainties": s.uncertainties, "alternatives": s.alternatives}


def calculate_financial_metrics(ctx: ToolContext, capex_m_eur: float, annual_revenue_m_eur: float, opex_m_eur_per_year: float = 0.0, lifetime_years: int = 25, discount_rate_pct: float = 7.0, construction_years: int = 2) -> dict:
    from ..finance.engine import evaluate_scenario_assumptions

    inputs = dict(capex_m_eur=capex_m_eur, annual_revenue_m_eur=annual_revenue_m_eur, opex_m_eur_per_year=opex_m_eur_per_year, lifetime_years=lifetime_years, discount_rate_pct=discount_rate_pct, construction_years=construction_years)
    res = evaluate_scenario_assumptions(inputs)
    cid = ctx.cites.add("calculation", json.dumps(inputs, sort_keys=True), title="Deterministic financial calculation (finance-v1)", origin="calculated")
    return {"cite": cid, "inputs": inputs, "results": res}


def run_engineering_scenario(ctx: ToolContext, bus: str = "DE-ROST", added_mw: float = 400.0, mode: str = "discharge") -> dict:
    from ..engineering.dcpf import run_injection_scenario

    res = run_injection_scenario(ctx.db, ctx.principal.org_id, bus=bus, added_mw=added_mw, mode=mode)
    cid = ctx.cites.add("calculation", f"dcpf-{bus}-{added_mw}-{mode}", title=f"Synthetic DC power flow: +{added_mw:.0f} MW at {bus}", link="/infrastructure", origin="synthetic")
    return {"cite": cid, **res}


def prepare_knowledge_request(ctx: ToolContext, company: str, question: str) -> dict:
    from .gaps import propose_request

    c = _find_company(ctx, company)
    if not c:
        return {"error": f"Unknown company {company}"}
    return {"proposal": propose_request(ctx, c, question)}


def generate_company_brief(ctx: ToolContext, company: str) -> dict:
    prof = get_company_profile(ctx, company)
    if "error" in prof:
        return prof
    return {"profile": prof, "internal": get_internal_knowledge(ctx, company=company), "meetings": get_meeting_history(ctx, company)}


def generate_daily_brief(ctx: ToolContext) -> dict:
    from ..briefings.service import build_brief

    return build_brief(ctx.db, ctx.principal, ctx.cites)


def create_report(ctx: ToolContext, title: str, content_md: str) -> dict:
    from ..core.models import Report

    r = Report(org_id=ctx.principal.org_id, title=title[:300], kind="research", author_id=ctx.principal.employee_id, content_md=content_md, generated_by="ai-tool")
    ctx.db.add(r)
    ctx.db.flush()
    return {"report_id": r.id, "link": f"/reports/{r.id}"}


def find_grid_assets(ctx: ToolContext, query: str = "", country: str | None = None) -> dict:
    from ..infra.ai_tools import find_grid_assets as f

    return f(ctx, query, country)


def whats_near(ctx: ToolContext, place: str = "", lat: float | None = None, lon: float | None = None, radius_km: float = 25.0) -> dict:
    from ..infra.ai_tools import whats_near as f

    return f(ctx, place, lat, lon, radius_km)


def screen_grid_connection(ctx: ToolContext, mw: float, place: str = "", substation_id: int | None = None, kind: str = "load", free_headroom_pct: float = 30.0) -> dict:
    from ..infra.ai_tools import screen_grid_connection as f

    return f(ctx, mw, place, substation_id, kind, free_headroom_pct)


def rank_hosting_capacity(ctx: ToolContext, country: str = "BE", free_headroom_pct: float = 30.0) -> dict:
    from ..infra.ai_tools import rank_hosting_capacity as f

    return f(ctx, country, free_headroom_pct)


def grid_country_facts(ctx: ToolContext, country: str = "BE") -> dict:
    from ..infra.ai_tools import grid_country_facts as f

    return f(ctx, country)


@dataclass
class ToolSpec:
    name: str
    description: str
    schema: dict
    fn: Callable
    permission: str = "research:use"


def _s(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


STR, INT, NUM = {"type": "string"}, {"type": "integer"}, {"type": "number"}

TOOLS: list[ToolSpec] = [
    ToolSpec("search_events", "Search stored intelligence events (validated, deduplicated) with their sources.", _s({"query": STR, "event_type": {"type": "string", "enum": list(EVENT_TYPES)}, "days": INT, "company": STR}), search_events),
    ToolSpec("search_companies", "Search companies in the intelligence database.", _s({"query": STR, "company_type": STR, "technology": STR}), search_companies),
    ToolSpec("get_company_profile", "Company profile: overview, relationships, organization projects, recent events.", _s({"company": STR}, ["company"]), get_company_profile),
    ToolSpec("get_related_assets", "Assets and organization projects related to a company or an event.", _s({"company": STR, "event_id": INT}), get_related_assets),
    ToolSpec("get_internal_knowledge", "Internal knowledge entries and documents the user may access.", _s({"company": STR, "query": STR}), get_internal_knowledge, "knowledge:read"),
    ToolSpec("get_meeting_history", "Meetings and confirmed meeting notes with a company (access-controlled).", _s({"company": STR}, ["company"]), get_meeting_history, "meetings:read"),
    ToolSpec("get_employee_expertise", "Find colleagues with expertise on a topic or past contact with a company.", _s({"topic": STR, "company": STR}), get_employee_expertise),
    ToolSpec("compare_companies", "Compare several companies side by side.", _s({"companies": {"type": "array", "items": STR}}, ["companies"]), compare_companies),
    ToolSpec("discover_partners", "Find partner or alternative supplier candidates by technology overlap.", _s({"technology": STR, "country": STR, "company_type": STR, "like_company": STR}), discover_partners, "partners:discover"),
    ToolSpec("analyze_market", "Aggregate market activity by technology/country over a window.", _s({"technology": STR, "country": STR, "days": INT}), analyze_market),
    ToolSpec("get_data_validation", "Validation status of live grid and market data: which figures two sources confirm, which disagree, which are stale.", _s({}), get_data_validation),
    ToolSpec("generate_company_brief", "Collect external and internal material for a company brief.", _s({"company": STR}, ["company"]), generate_company_brief),
    ToolSpec("generate_daily_brief", "Personalized daily intelligence brief for the current user and role.", _s({}), generate_daily_brief, "briefing:read"),
    ToolSpec("evaluate_strategic_scenario", "Evaluate a stored scenario with deterministic finance functions.", _s({"scenario_id": INT}, ["scenario_id"]), evaluate_strategic_scenario, "scenarios:read"),
    ToolSpec("calculate_financial_metrics", "Deterministic NPV/IRR/payback from explicit assumptions. Never estimate these yourself.",
             _s({"capex_m_eur": NUM, "annual_revenue_m_eur": NUM, "opex_m_eur_per_year": NUM, "lifetime_years": INT, "discount_rate_pct": NUM, "construction_years": INT}, ["capex_m_eur", "annual_revenue_m_eur"]),
             calculate_financial_metrics, "finance:calculate"),
    ToolSpec("run_engineering_scenario", "Run a synthetic DC power-flow scenario adding an injection at a network bus.", _s({"bus": STR, "added_mw": NUM, "mode": {"type": "string", "enum": ["discharge", "charge"]}}), run_engineering_scenario, "engineering:run"),
    ToolSpec("find_grid_assets", "Find real 220-380 kV substations on the European transmission map (ENTSO-E map extract) by name and country.", _s({"query": STR, "country": STR}), find_grid_assets, "events:read"),
    ToolSpec("whats_near", "Substations, power plants, tracked grid projects and located events around a place (city or substation name) or coordinates.",
             _s({"place": STR, "lat": NUM, "lon": NUM, "radius_km": NUM}), whats_near, "events:read"),
    ToolSpec("screen_grid_connection", "Physics-informed screening (DC load flow, PTDF, N-1) of a new load or generation of N MW at a substation or place on the real 220-380 kV grid: incremental line flows and hosting capacity. Never estimate these yourself.",
             _s({"mw": NUM, "place": STR, "substation_id": INT, "kind": {"type": "string", "enum": ["load", "generation"]}, "free_headroom_pct": NUM}, ["mw"]), screen_grid_connection, "scenarios:create"),
    ToolSpec("rank_hosting_capacity", "Rank a country's substations by screening hosting capacity for new load (model output).", _s({"country": STR, "free_headroom_pct": NUM}), rank_hosting_capacity, "events:read"),
    ToolSpec("grid_country_facts", "Grid facts for a country: circuit-km by voltage, substations, cross-border lines, plant capacity by fuel.", _s({"country": STR}), grid_country_facts, "events:read"),
    ToolSpec("prepare_knowledge_request", "Draft a question to a colleague who may know the answer (user must confirm before sending).", _s({"company": STR, "question": STR}, ["company", "question"]), prepare_knowledge_request, "knowledge:contribute"),
    ToolSpec("create_report", "Save a markdown intelligence report.", _s({"title": STR, "content_md": STR}, ["title", "content_md"]), create_report, "reports:create"),
]


def tools_for(principal: Principal) -> list[ToolSpec]:
    return [t for t in TOOLS if principal.has(t.permission)]


def run_tool(ctx: ToolContext, name: str, args: dict) -> dict:
    spec = next((t for t in TOOLS if t.name == name), None)
    if not spec:
        return {"error": f"Unknown tool {name}"}
    if not ctx.principal.has(spec.permission):
        return {"error": f"Permission denied for {name} (requires {spec.permission})"}
    allowed = set(spec.schema["properties"])
    clean = {k: v for k, v in (args or {}).items() if k in allowed}
    try:
        return spec.fn(ctx, **clean)
    except TypeError as e:
        return {"error": f"Invalid arguments: {e}"}
