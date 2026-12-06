"""Events, map layers and company profiles."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from ..ai.gaps import gaps_with_proposals
from ..ai.tools import CitationRegistry, ToolContext
from ..alerts.engine import notify
from ..auth.access import Principal, record_filter
from ..auth.service import audit, get_principal
from ..core.clock import utcnow
from ..core.db import get_db
from ..core.models import (
    Asset,
    Claim,
    Company,
    CompanyRelationship,
    Contact,
    Employee,
    Event,
    EventCompany,
    EventImpact,
    InternalDocument,
    Investment,
    KnowledgeEntry,
    Meeting,
    MeetingNote,
    Opportunity,
    Project,
    ProjectCompany,
    SourceDocument,
    Watchlist,
    WatchlistItem,
)
from ..core.settings import get_settings
from ..intel import geo
from ..intel.classify import EVENT_TYPES
from .common import company_summary, doc_summary, event_summary, iso, meeting_summary

router = APIRouter(tags=["intelligence"])


def _event_or_404(db: Session, p: Principal, event_id: int) -> Event:
    e = db.get(Event, event_id)
    if not e or e.org_id != p.org_id:
        raise HTTPException(404, "Event not found")
    return e


@router.get("/events")
def list_events(
    q: str | None = None, event_type: str | None = None, status: str | None = None, priority: str | None = None, country: str | None = None,
    company_id: int | None = None, days: int = 30, origin: str | None = None, limit: int = Query(50, le=200), offset: int = 0, sort: str = "priority", noise: str = "hide",
    p: Principal = Depends(get_principal), db: Session = Depends(get_db),
):
    p.require("events:read")
    stmt = select(Event).where(Event.org_id == p.org_id, Event.first_published_at >= utcnow() - timedelta(days=days))
    if event_type:
        stmt = stmt.where(Event.event_type.in_(event_type.split(",")))
    if status:
        stmt = stmt.where(Event.status.in_(status.split(",")))
    if priority:
        stmt = stmt.where(Event.priority.in_(priority.split(",")))
    if country:
        stmt = stmt.where(Event.country.in_(country.split(",")))
    if origin:
        stmt = stmt.where(Event.data_origin.in_(origin.split(",")))
    if company_id:
        stmt = stmt.where(Event.id.in_(select(EventCompany.event_id).where(EventCompany.company_id == company_id)))
    if q:
        tsq = func.websearch_to_tsquery("english", q)
        stmt = stmt.where(or_(Event.search.op("@@")(tsq), Event.title.ilike(f"%{q}%")))
    # Noise filter (ml/noise.py): hidden by default, available on request, never deleted.
    noise_total = db.scalar(select(func.count()).select_from(stmt.where(Event.is_noise.is_(True)).subquery()))
    if noise == "hide":
        stmt = stmt.where(Event.is_noise.is_(False))
    elif noise == "only":
        stmt = stmt.where(Event.is_noise.is_(True))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    order = (desc(Event.last_updated_at), desc(Event.id)) if sort == "recent" else (Event.priority, desc(Event.first_published_at))
    rows = db.scalars(stmt.order_by(*order).limit(limit).offset(offset)).unique().all()
    saved = _saved_event_ids(db, p)
    return {"total": total, "noise_hidden": noise_total if noise == "hide" else 0, "noise_total": noise_total,
            "items": [event_summary(e) | {"saved": e.id in saved} for e in rows], "event_types": {k: v["label"] for k, v in EVENT_TYPES.items()}}


def _saved_event_ids(db: Session, p: Principal) -> set[int]:
    return {r[0] for r in db.execute(select(WatchlistItem.item_id).join(Watchlist, Watchlist.id == WatchlistItem.watchlist_id).where(Watchlist.employee_id == p.employee_id, WatchlistItem.item_type == "event"))}


@router.get("/events/{event_id}")
def get_event(event_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    e = _event_or_404(db, p, event_id)
    docs = db.scalars(select(SourceDocument).where(SourceDocument.event_id == e.id).order_by(SourceDocument.trust_tier, SourceDocument.published_at)).all()
    claims = db.scalars(select(Claim).where(Claim.event_id == e.id)).all()
    impacts = []
    for i in db.scalars(select(EventImpact).where(EventImpact.event_id == e.id)):
        pr = db.get(Project, i.project_id) if i.project_id else None
        a = db.get(Asset, i.asset_id) if i.asset_id else None
        impacts.append({"project": {"id": pr.id, "code": pr.code, "name": pr.name, "status": pr.status} if pr else None, "asset": {"id": a.id, "name": a.name} if a else None, "impact": i.impact, "basis": i.basis})
    company_ids = [ec.company_id for ec in e.companies]
    internal = []
    if company_ids and p.has("knowledge:read"):
        for k in db.scalars(select(KnowledgeEntry).where(KnowledgeEntry.company_id.in_(company_ids), record_filter(p, KnowledgeEntry)).order_by(desc(KnowledgeEntry.created_at)).limit(8)):
            author = db.get(Employee, k.author_id) if k.author_id else None
            internal.append({"id": k.id, "company_id": k.company_id, "type": k.entry_type, "content": k.content, "author": author.name if author else None, "created_at": iso(k.created_at), "sensitivity": k.sensitivity})
    related = db.scalars(
        select(Event).join(EventCompany, EventCompany.event_id == Event.id).where(EventCompany.company_id.in_(company_ids or [-1]), Event.id != e.id).order_by(desc(Event.first_published_at)).limit(5)
    ).unique().all()
    ctx = ToolContext(db, p, CitationRegistry())
    gaps = []
    main_company = next((ec.company for ec in sorted(e.companies, key=lambda ec: {"target": 0, "supplier": 1, "subject": 2}.get(ec.role, 9))), None)
    if main_company and p.has("knowledge:read"):
        gaps = gaps_with_proposals(ctx, main_company, e)
    impl = e.implications or {}
    audit(db, p, "event.view", "event", e.id)
    db.commit()
    return event_summary(e) | {
        "saved": e.id in _saved_event_ids(db, p),
        "sources": [doc_summary(d) for d in docs],
        "claims": [{"id": c.id, "text": c.text, "polarity": c.polarity, "quantity": c.quantity, "unit": c.unit, "document_id": c.document_id, "extracted_by": c.extracted_by} for c in claims],
        "impacts": impacts,
        "internal_context": internal,
        "implications": {"for_role": impl.get("by_role", {}).get(p.active_role, []), "by_role": impl.get("by_role", {}), "generated_by": impl.get("generated_by"), "label": impl.get("label")},
        "scoring": e.scoring,
        "knowledge_gaps": gaps,
        "related_events": [event_summary(r) for r in related],
    }


@router.post("/events/{event_id}/save")
def save_event(event_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    e = _event_or_404(db, p, event_id)
    wl = db.scalar(select(Watchlist).where(Watchlist.employee_id == p.employee_id, Watchlist.name == "Saved events"))
    if not wl:
        wl = Watchlist(employee_id=p.employee_id, name="Saved events")
        db.add(wl)
        db.flush()
    existing = db.scalar(select(WatchlistItem).where(WatchlistItem.watchlist_id == wl.id, WatchlistItem.item_type == "event", WatchlistItem.item_id == e.id))
    if existing:
        db.delete(existing)
        saved = False
    else:
        db.add(WatchlistItem(watchlist_id=wl.id, item_type="event", item_id=e.id, label=e.title[:200]))
        saved = True
    audit(db, p, "event.save" if saved else "event.unsave", "event", e.id)
    db.commit()
    return {"saved": saved}


class ShareIn(BaseModel):
    employee_ids: list[int] = []
    department: str | None = None
    note: str = ""


@router.post("/events/{event_id}/share")
def share_event(event_id: int, body: ShareIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    e = _event_or_404(db, p, event_id)
    targets = set(body.employee_ids)
    if body.department:
        targets |= {x.id for x in db.scalars(select(Employee).where(Employee.org_id == p.org_id, Employee.department == body.department))}
    targets.discard(p.employee_id)
    for t in targets:
        emp = db.get(Employee, t)
        if emp and emp.org_id == p.org_id:
            notify(db, org_id=p.org_id, employee_id=t, kind="share", title=f"{p.name} shared: {e.title}"[:400], body=body.note[:1000], link=f"/events/{e.id}", reason=f"shared by {p.name}")
    audit(db, p, "event.share", "event", e.id, recipients=sorted(targets))
    db.commit()
    return {"shared_with": len(targets)}


@router.get("/map/layers")
def map_layers(layers: str = "events,companies,assets,projects", days: int = 30, priority: str | None = None, status: str | None = None, event_type: str | None = None,
               p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("map:read")
    want = set(layers.split(","))
    out: dict = {}
    if "events" in want:
        # Real items only: synthetic demo events stay off the map unless SHOW_SYNTHETIC_EVENTS=true (signal-quality-v1),
        # and merged duplicates (status superseded) are shown once, through the event that kept the story.
        stmt = select(Event).where(Event.org_id == p.org_id, Event.is_noise.is_(False), Event.status != "superseded",
                                   Event.first_published_at >= utcnow() - timedelta(days=days))
        if not get_settings().show_synthetic_events:
            stmt = stmt.where(Event.data_origin != "synthetic")
        if priority:
            stmt = stmt.where(Event.priority.in_(priority.split(",")))
        if status:
            stmt = stmt.where(Event.status.in_(status.split(",")))
        if event_type:
            stmt = stmt.where(Event.event_type.in_(event_type.split(",")))
        evs = list(db.scalars(stmt.order_by(Event.first_published_at.desc())).unique())
        # One query for the lead source of every event: the earliest independent document (its publisher and link).
        lead: dict[int, SourceDocument] = {}
        if evs:
            for d in db.scalars(select(SourceDocument).where(SourceDocument.event_id.in_([e.id for e in evs]), SourceDocument.is_independent.is_(True))
                                .order_by(SourceDocument.published_at.asc().nulls_last())):
                lead.setdefault(d.event_id, d)
        feats, unlocated = [], []
        for e in evs:
            d = lead.get(e.id)
            props = {"id": e.id, "title": e.title, "priority": e.priority, "status": e.status, "event_type": e.event_type, "geo_precision": e.geo_precision,
                     "severity": e.severity, "relevance": e.relevance, "data_origin": e.data_origin, "regulatory": e.event_type == "regulatory",
                     "company_ids": [ec.company_id for ec in e.companies], "country": e.country, "place": e.region or (geo.COUNTRIES.get(e.country or "", ("",))[0] or None),
                     "published_at": iso(e.first_published_at), "sources": e.independent_source_count or e.document_count or (1 if d else 0),
                     "publisher": d.publisher if d else None, "url": d.url if d else None}
            if e.lat is None:
                unlocated.append(props)
            else:
                feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [e.lon, e.lat]}, "properties": props})
        out["events"] = {"type": "FeatureCollection", "features": feats}
        out["unlocated_events"] = unlocated
    if "companies" in want:
        feats = []
        for c in db.scalars(select(Company).where(Company.org_id == p.org_id, Company.lat.is_not(None))):
            feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [c.lon, c.lat]}, "properties": {"id": c.id, "name": c.name, "company_type": c.company_type, "relationship": c.org_relationship, "data_origin": c.data_origin}})
        out["companies"] = {"type": "FeatureCollection", "features": feats}
        rels = []
        for r in db.scalars(select(CompanyRelationship).where(CompanyRelationship.org_id == p.org_id)):
            if not p.can_read(r.sensitivity):
                continue
            a, b = db.get(Company, r.from_company_id), db.get(Company, r.to_company_id)
            if a and b and a.lat and b.lat:
                rels.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[a.lon, a.lat], [b.lon, b.lat]]}, "properties": {"relation": r.relation_type, "from": a.name, "to": b.name}})
        out["relationships"] = {"type": "FeatureCollection", "features": rels}
    if "assets" in want:
        pts, lines = [], []
        for a in db.scalars(select(Asset).where(Asset.org_id == p.org_id)):
            props = {"id": a.id, "name": a.name, "asset_type": a.asset_type, "capacity_mw": a.capacity_mw, "voltage_kv": a.voltage_kv, "status": a.status, "data_origin": a.data_origin, "bus": a.bus}
            if a.geometry and a.geometry.get("type") == "LineString":
                lines.append({"type": "Feature", "geometry": a.geometry, "properties": props})
            elif a.lat is not None:
                pts.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [a.lon, a.lat]}, "properties": props})
        out["assets"] = {"type": "FeatureCollection", "features": pts}
        out["lines"] = {"type": "FeatureCollection", "features": lines}
    if "projects" in want:
        feats = []
        for pr in db.scalars(select(Project).where(Project.org_id == p.org_id, Project.lat.is_not(None))):
            feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [pr.lon, pr.lat]}, "properties": {"id": pr.id, "name": f"{pr.code} {pr.name}", "status": pr.status, "risk_level": pr.risk_level, "capex_m_eur": pr.capex_m_eur, "data_origin": pr.data_origin}})
        out["projects"] = {"type": "FeatureCollection", "features": feats}
    return out


@router.get("/companies")
def list_companies(q: str | None = None, company_type: str | None = None, relationship: str | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("companies:read")
    stmt = select(Company).where(Company.org_id == p.org_id)
    if q:
        stmt = stmt.where(or_(Company.name.ilike(f"%{q}%"), Company.search.op("@@")(func.websearch_to_tsquery("english", q))))
    if company_type:
        stmt = stmt.where(Company.company_type.in_(company_type.split(",")))
    if relationship:
        stmt = stmt.where(Company.org_relationship.in_(relationship.split(",")))
    followed = _followed(db, p)
    counts = dict(db.execute(select(EventCompany.company_id, func.count()).join(Event, Event.id == EventCompany.event_id).where(Event.first_published_at >= utcnow() - timedelta(days=30)).group_by(EventCompany.company_id)).all())
    return [company_summary(c) | {"followed": c.id in followed, "events_30d": counts.get(c.id, 0)} for c in db.scalars(stmt.order_by(Company.name))]


def _followed(db: Session, p: Principal) -> set[int]:
    return {r[0] for r in db.execute(select(WatchlistItem.item_id).join(Watchlist, Watchlist.id == WatchlistItem.watchlist_id).where(Watchlist.employee_id == p.employee_id, WatchlistItem.item_type == "company"))}


@router.post("/companies/{company_id}/follow")
def follow_company(company_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    c = db.get(Company, company_id)
    if not c or c.org_id != p.org_id:
        raise HTTPException(404, "Company not found")
    wl = db.scalar(select(Watchlist).where(Watchlist.employee_id == p.employee_id, Watchlist.name == "Followed companies"))
    if not wl:
        wl = Watchlist(employee_id=p.employee_id, name="Followed companies")
        db.add(wl)
        db.flush()
    item = db.scalar(select(WatchlistItem).where(WatchlistItem.watchlist_id == wl.id, WatchlistItem.item_type == "company", WatchlistItem.item_id == c.id))
    if item:
        db.delete(item)
        following = False
    else:
        db.add(WatchlistItem(watchlist_id=wl.id, item_type="company", item_id=c.id, label=c.name))
        following = True
    audit(db, p, "company.follow" if following else "company.unfollow", "company", c.id)
    db.commit()
    return {"following": following}


@router.get("/companies/{company_id}")
def company_profile(company_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("companies:read")
    c = db.get(Company, company_id)
    if not c or c.org_id != p.org_id:
        raise HTTPException(404, "Company not found")
    events = db.scalars(select(Event).join(EventCompany, EventCompany.event_id == Event.id).where(EventCompany.company_id == c.id).order_by(desc(Event.first_published_at)).limit(20)).unique().all()
    rels = []
    nodes = {c.id: {"id": c.id, "name": c.name, "type": c.company_type, "relationship": c.org_relationship, "center": True}}
    edges = []
    hidden_rels = 0
    for r in db.scalars(select(CompanyRelationship).where(CompanyRelationship.org_id == p.org_id, or_(CompanyRelationship.from_company_id == c.id, CompanyRelationship.to_company_id == c.id))):
        if not p.can_read(r.sensitivity):
            hidden_rels += 1
            continue
        other = db.get(Company, r.to_company_id if r.from_company_id == c.id else r.from_company_id)
        rels.append({"relation": r.relation_type, "company": company_summary(other), "description": r.description, "evidence_status": r.evidence_status, "direction": "out" if r.from_company_id == c.id else "in"})
        nodes[other.id] = {"id": other.id, "name": other.name, "type": other.company_type, "relationship": other.org_relationship}
        edges.append({"from": r.from_company_id, "to": r.to_company_id, "relation": r.relation_type})
    for e in events:
        for ec in e.companies:
            if ec.company_id != c.id and ec.company.company_type not in ("eu_body", "regulator"):
                nodes.setdefault(ec.company_id, {"id": ec.company_id, "name": ec.company.name, "type": ec.company.company_type, "relationship": ec.company.org_relationship})
                edges.append({"from": c.id, "to": ec.company_id, "relation": f"event: {e.event_type}", "event_id": e.id})
    projects = []
    for pc, pr in db.execute(select(ProjectCompany, Project).join(Project, Project.id == ProjectCompany.project_id).where(ProjectCompany.company_id == c.id, Project.org_id == p.org_id)):
        projects.append({"project_id": pr.id, "code": pr.code, "name": pr.name, "relation": pc.relation, "scope": pc.scope, "contract_value_m_eur": pc.contract_value_m_eur,
                         "on_time_delivery_pct": pc.on_time_delivery_pct, "lead_time_weeks": pc.lead_time_weeks, "status": pr.status, "risk_level": pr.risk_level})
    investments = [{"id": i.id, "title": i.title, "type": i.investment_type, "amount_m_eur": i.amount_m_eur, "stage": i.stage} for i in db.scalars(select(Investment).where(or_(Investment.investor_company_id == c.id, Investment.target_company_id == c.id)))]
    assets = [{"id": a.id, "name": a.name, "type": a.asset_type, "capacity_mw": a.capacity_mw, "status": a.status, "data_origin": a.data_origin} for a in db.scalars(select(Asset).where(Asset.owner_company_id == c.id))]

    internal_allowed = p.has("knowledge:read")
    knowledge, docs, meetings, notes = [], [], [], []
    withheld = 0
    if internal_allowed:
        for k in db.scalars(select(KnowledgeEntry).where(KnowledgeEntry.company_id == c.id, record_filter(p, KnowledgeEntry)).order_by(desc(KnowledgeEntry.created_at))):
            author = db.get(Employee, k.author_id) if k.author_id else None
            knowledge.append({"id": k.id, "type": k.entry_type, "content": k.content, "author": author.name if author else None, "author_id": k.author_id, "created_at": iso(k.created_at),
                              "sensitivity": k.sensitivity, "source_type": k.source_type, "resolved": k.resolved, "data_origin": k.data_origin})
        total = db.scalar(select(func.count()).select_from(KnowledgeEntry).where(KnowledgeEntry.company_id == c.id)) or 0
        withheld = total - len(knowledge)
        for d in db.scalars(select(InternalDocument).where(InternalDocument.company_id == c.id, record_filter(p, InternalDocument))):
            docs.append({"id": d.id, "title": d.title, "doc_type": d.doc_type, "content": d.content, "sensitivity": d.sensitivity, "created_at": iso(d.created_at), "data_origin": d.data_origin})
        for m in db.scalars(select(Meeting).where(Meeting.company_id == c.id).order_by(desc(Meeting.starts_at))):
            part = {mp.employee_id for mp in m.participants if mp.employee_id}
            if p.can_read(m.sensitivity, m.allowed_departments, participant_ids=part):
                meetings.append(meeting_summary(db, m))
                for n in db.scalars(select(MeetingNote).where(MeetingNote.meeting_id == m.id, MeetingNote.status == "confirmed")):
                    if p.can_read(n.sensitivity, None, author_id=n.author_id, participant_ids=part):
                        notes.append({"id": n.id, "meeting_id": m.id, "meeting": m.title, "text": n.raw_text, "extracted": n.extracted, "author": db.get(Employee, n.author_id).name, "created_at": iso(n.created_at)})
            else:
                withheld += 1
    contacts = [{"id": x.id, "name": x.name, "title": x.title} for x in db.scalars(select(Contact).where(Contact.company_id == c.id)) if p.can_read(x.sensitivity)]
    opps = [{"id": o.id, "title": o.title, "type": o.opportunity_type, "score": o.score, "status": o.status, "rationale": o.rationale} for o in db.scalars(select(Opportunity).where(Opportunity.company_id == c.id))]
    ctx = ToolContext(db, p, CitationRegistry())
    gaps = gaps_with_proposals(ctx, c) if internal_allowed else []
    risks = [k for k in knowledge if k["type"] in ("risk",)] + [{"type": "event", "content": e.title, "event_id": e.id, "status": e.status} for e in events if e.event_type in ("supply_disruption", "acquisition", "grid_incident") and e.status != "superseded"]
    latest = events[0] if events else None
    actions = []
    if latest:
        actions += (latest.implications or {}).get("by_role", {}).get(p.active_role, [])[:3]
    actions += [f"Resolve: {g['question']}" for g in gaps[:2]]
    timeline = sorted(
        [{"date": iso(e.first_published_at), "kind": "event", "title": e.title, "id": e.id, "status": e.status, "priority": e.priority} for e in events]
        + [{"date": m["starts_at"], "kind": "meeting", "title": m["title"], "id": m["id"], "status": m["status"]} for m in meetings]
        + [{"date": k["created_at"], "kind": "knowledge", "title": k["content"][:140], "id": k["id"], "status": k["type"]} for k in knowledge],
        key=lambda x: x["date"] or "", reverse=True,
    )
    audit(db, p, "company.view", "company", c.id)
    db.commit()
    return company_summary(c) | {
        "ownership": c.ownership, "countries_active": c.countries_active, "website": c.website, "provenance": c.provenance, "trl_evidence": c.trl_evidence,
        "financials": {"revenue_m_eur": c.revenue_m_eur, "employees_estimate": c.employees_estimate, "source": c.financials_source},
        "followed": c.id in _followed(db, p),
        "recent_events": [event_summary(e) for e in events],
        "relationships": rels, "graph": {"nodes": list(nodes.values()), "edges": edges}, "hidden_relationships": hidden_rels,
        "projects": projects, "investments": investments, "assets": assets, "contacts": contacts,
        "internal": {"allowed": internal_allowed, "knowledge": knowledge, "documents": docs, "meetings": meetings, "notes": notes, "withheld_count": withheld},
        "open_questions": [k for k in knowledge if k["type"] == "open_question" and not k["resolved"]],
        "knowledge_gaps": gaps, "risks": risks, "opportunities": opps, "recommended_actions": actions, "timeline": timeline,
    }
