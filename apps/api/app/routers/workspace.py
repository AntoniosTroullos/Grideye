"""Dashboards, research assistant (SSE), briefings, scenarios, reports, projects, search."""

from __future__ import annotations

import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import any_, desc, func, or_, select
from sqlalchemy.orm import Session

from ..ai.assistant import get_provider
from ..ai.tools import CitationRegistry
from ..auth.access import ALL_ROLE_KEYS, Principal
from ..auth.service import audit, get_principal
from ..briefings.service import build_brief
from ..core.clock import utcnow
from ..core.db import get_db, get_sessionmaker
from ..core.models import (
    Briefing,
    Company,
    Employee,
    Event,
    Project,
    ProjectCompany,
    Report,
    ResearchConversation,
    ResearchMessage,
    Scenario,
    ScenarioResult,
)
from ..dashboards.service import _project, build
from ..engineering.dcpf import run_baseline, run_injection_scenario
from ..finance.engine import evaluate_scenario_assumptions
from .common import company_summary, event_summary, iso

router = APIRouter(tags=["workspace"])


@router.get("/dashboards/{role}")
def dashboard(role: str, days: int = 30, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if role not in ALL_ROLE_KEYS:
        raise HTTPException(404, "Unknown dashboard")
    if role != p.active_role and role not in (db.get(Employee, p.employee_id).allowed_role_keys or []):
        raise HTTPException(403, "Dashboard not available for your role")
    return build(db, p, role, days)


@router.get("/search")
def global_search(q: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if len(q.strip()) < 2:
        return {"events": [], "companies": [], "projects": []}
    tsq = func.websearch_to_tsquery("english", q)
    evs = db.scalars(select(Event).where(Event.org_id == p.org_id, or_(Event.search.op("@@")(tsq), Event.title.ilike(f"%{q}%"))).order_by(desc(Event.first_published_at)).limit(6)).unique().all()
    cos = db.scalars(select(Company).where(Company.org_id == p.org_id, or_(Company.name.ilike(f"%{q}%"), Company.search.op("@@")(tsq))).limit(6)).all()
    prs = db.scalars(select(Project).where(Project.org_id == p.org_id, or_(Project.name.ilike(f"%{q}%"), Project.code.ilike(f"%{q}%"))).limit(4)).all()
    return {"events": [event_summary(e) for e in evs], "companies": [company_summary(c) for c in cos], "projects": [_project(x) for x in prs]}


@router.get("/projects")
def projects(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    out = []
    for x in db.scalars(select(Project).where(Project.org_id == p.org_id).order_by(Project.code)):
        links = db.execute(select(ProjectCompany, Company).join(Company, Company.id == ProjectCompany.company_id).where(ProjectCompany.project_id == x.id)).all()
        out.append(_project(x) | {"description": x.description, "suppliers": [{"company_id": c.id, "company": c.name, "relation": pc.relation, "scope": pc.scope, "contract_value_m_eur": pc.contract_value_m_eur,
                                                                               "on_time_delivery_pct": pc.on_time_delivery_pct, "lead_time_weeks": pc.lead_time_weeks} for pc, c in links]})
    return out


# ------------------------------------------------------------------ research


class ConvIn(BaseModel):
    title: str | None = None
    context_type: str | None = None
    context_id: int | None = None


class MsgIn(BaseModel):
    content: str = Field(min_length=2, max_length=4000)


@router.get("/research/conversations")
def conversations(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    rows = db.scalars(select(ResearchConversation).where(ResearchConversation.employee_id == p.employee_id).order_by(desc(ResearchConversation.updated_at)).limit(50)).all()
    return [{"id": c.id, "title": c.title, "context_type": c.context_type, "context_id": c.context_id, "updated_at": iso(c.updated_at)} for c in rows]


@router.post("/research/conversations")
def new_conversation(body: ConvIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("research:use")
    c = ResearchConversation(employee_id=p.employee_id, title=(body.title or "New research")[:300], context_type=body.context_type, context_id=body.context_id)
    db.add(c)
    db.commit()
    return {"id": c.id, "title": c.title, "context_type": c.context_type, "context_id": c.context_id}


@router.get("/research/memory")
def research_memory(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """What the assistant knows about the signed-in user, shown beside the chat: profile, followed companies,
    recent topics and prompts tied to the newest relevant app data. Built from the user's own records only."""
    from .intel import _followed

    emp = db.get(Employee, p.employee_id)
    followed_ids = _followed(db, p)
    followed = db.scalars(select(Company).where(Company.org_id == p.org_id, Company.id.in_(followed_ids)).order_by(Company.name).limit(12)).all() if followed_ids else []
    convs = db.scalars(select(ResearchConversation).where(ResearchConversation.employee_id == p.employee_id).order_by(desc(ResearchConversation.updated_at)).limit(6)).all()
    asked = db.scalar(select(func.count()).select_from(ResearchMessage).join(ResearchConversation, ResearchConversation.id == ResearchMessage.conversation_id)
                      .where(ResearchConversation.employee_id == p.employee_id, ResearchMessage.role == "user")) or 0
    since = utcnow() - timedelta(days=14)
    top = db.scalars(select(Event).where(Event.org_id == p.org_id, Event.is_noise.is_(False), Event.first_published_at >= since)
                     .order_by(desc(Event.relevance), desc(Event.first_published_at)).limit(3)).unique().all()
    prompts = [{"text": f"What does \"{e.title[:90]}\" mean for us?", "why": f"high-relevance event ({e.relevance}/100, {e.status})", "link": f"/events/{e.id}"} for e in top]
    prompts += [{"text": f"What changed for {c.name} in the last 30 days?", "why": "a company you follow", "link": f"/companies/{c.id}"} for c in followed[:2]]
    prompts.append({"text": "Screen a 100 MW battery connection near Antwerp", "why": "physics screening on the CWE grid model", "link": "/infrastructure?tab=scenarios"})
    return {
        "profile": {"name": emp.name if emp else p.name, "title": emp.title if emp else None, "department": emp.department if emp else None, "role": p.active_role},
        "followed": [{"id": c.id, "name": c.name, "link": f"/companies/{c.id}"} for c in followed],
        "recent_topics": [{"id": c.id, "title": c.title} for c in convs],
        "questions_asked": asked,
        "prompts": prompts,
        "note": "Built from your own profile, follows and conversations. Nothing here is shared with colleagues.",
    }


def _conv(db: Session, p: Principal, cid: int) -> ResearchConversation:
    c = db.get(ResearchConversation, cid)
    if not c or c.employee_id != p.employee_id:
        raise HTTPException(404, "Conversation not found")
    return c


@router.get("/research/conversations/{cid}")
def get_conversation(cid: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    c = _conv(db, p, cid)
    msgs = db.scalars(select(ResearchMessage).where(ResearchMessage.conversation_id == c.id).order_by(ResearchMessage.id)).all()
    return {"id": c.id, "title": c.title, "context_type": c.context_type, "context_id": c.context_id,
            "messages": [{"id": m.id, "role": m.role, "content": m.content, "citations": m.citations, "tool_calls": m.tool_calls, "suggestions": m.suggestions, "provider": m.provider, "created_at": iso(m.created_at)} for m in msgs]}


@router.post("/research/conversations/{cid}/messages")
def ask(cid: int, body: MsgIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Server-sent events stream: status/tool/delta/suggestions/done. The answer is persisted on completion."""
    p.require("research:use")
    c = _conv(db, p, cid)
    history = [{"role": m.role, "content": m.content} for m in db.scalars(select(ResearchMessage).where(ResearchMessage.conversation_id == c.id).order_by(ResearchMessage.id))]
    db.add(ResearchMessage(conversation_id=c.id, role="user", content=body.content))
    if c.title in ("New research", "") or not history:
        c.title = body.content[:120]
    c.updated_at = utcnow()
    audit(db, p, "research.ask", "conversation", c.id, question=body.content[:500])
    db.commit()
    ctx_type, ctx_id, conv_id = c.context_type, c.context_id, c.id

    def gen():
        s = get_sessionmaker()()
        try:
            provider = get_provider()
            final, sugg = None, []
            for ev in provider.run(s, p, body.content, history, ctx_type, ctx_id):
                if ev["type"] == "done":
                    final = ev
                elif ev["type"] == "suggestions":
                    sugg = ev.get("items", [])
                yield f"data: {json.dumps(ev, default=str)}\n\n"
            if final:
                s.add(ResearchMessage(conversation_id=conv_id, role="assistant", content=final["text"], citations=final["citations"], tool_calls=final.get("tool_calls", []), suggestions=sugg, provider=final.get("provider")))
                s.commit()
        except Exception as e:  # surface errors to the client instead of a broken stream
            s.rollback()
            yield f"data: {json.dumps({'type': 'error', 'text': f'{type(e).__name__}: {e}'[:500]})}\n\n"
        finally:
            s.close()

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/research/conversations/{cid}/suggestions")
def store_suggestions(cid: int, body: dict, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    c = _conv(db, p, cid)
    last = db.scalar(select(ResearchMessage).where(ResearchMessage.conversation_id == c.id, ResearchMessage.role == "assistant").order_by(desc(ResearchMessage.id)).limit(1))
    if last:
        last.suggestions = body.get("items", [])[:5]
        db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ briefings & reports


@router.get("/briefings/today")
def brief_today(regenerate: bool = False, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("briefing:read")
    today = utcnow().date()
    b = db.scalar(select(Briefing).where(Briefing.employee_id == p.employee_id, Briefing.brief_date == today, Briefing.role_key == p.active_role).order_by(desc(Briefing.id)).limit(1))
    if not b or regenerate or (utcnow() - b.generated_at) > timedelta(minutes=10):
        content = build_brief(db, p, CitationRegistry())
        b = Briefing(employee_id=p.employee_id, role_key=p.active_role, brief_date=today, content=content, generated_by=content["generated_by"])
        db.add(b)
        db.commit()
    return b.content | {"id": b.id, "generated_at": iso(b.generated_at)}


@router.post("/companies/{company_id}/brief")
def company_brief(company_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Generate a company brief (what is known externally / internally / changed / why it matters / uncertain / actions)."""
    from ..ai.gaps import gaps_with_proposals
    from ..ai.tools import ToolContext, get_company_profile, get_internal_knowledge, get_meeting_history

    p.require("reports:create")
    c = db.get(Company, company_id)
    if not c or c.org_id != p.org_id:
        raise HTTPException(404, "Company not found")
    reg = CitationRegistry()
    ctx = ToolContext(db, p, reg)
    prof = get_company_profile(ctx, c.name)
    kn = get_internal_knowledge(ctx, company=c.name) if p.has("knowledge:read") else {"knowledge": [], "documents": [], "records_withheld_by_access_control": 0}
    mh = get_meeting_history(ctx, c.name) if p.has("meetings:read") else {"meetings": []}
    since = utcnow() - timedelta(days=14)
    recent = [r for r in prof["recent_events"] if r["published"] and r["published"] >= since.date().isoformat()]
    gaps = gaps_with_proposals(ctx, c)
    from ..intel.implications import ROLE_LABELS

    L = [f"# Company brief: {c.name}", f"_Prepared for {p.name} · {ROLE_LABELS.get(p.active_role, p.active_role)} · {utcnow().date().isoformat()} · generated by rules-v1 from stored records_"]
    if c.data_origin == "synthetic":
        L.append("> **Synthetic demo company.** All information below is fictional demonstration data.")
    L.append("\n## What is known externally")
    L.append(f"- {c.description} HQ: {c.hq_city}, {c.hq_country}. Technologies: {', '.join(c.technologies or []) or '—'}. [{prof['cite']}]")
    for r in prof["recent_events"][:5]:
        L.append(f"- {r['title']} — {r['type']}, evidence **{r['evidence_status']}** [{r['cite']}]" + "".join(f" [{s['cite']}]" for s in r.get("sources", [])[:2]))
    L.append("\n## What we already know internally")
    for x in prof["org_projects"]:
        L.append(f"- {x['relation'].capitalize()} on {x['project']}: {x['scope']} [{x['cite']}]")
    for k in kn["knowledge"][:8]:
        L.append(f"- {k['type'].replace('_', ' ').capitalize()}: {k['content']} ({k['author']}, {k['date']}) [{k['cite']}]")
    for m in mh.get("meetings", [])[:4]:
        if m.get("access") != "withheld":
            L.append(f"- Meeting: {m['title']} ({m['date']}, {m['status']}) [{m['cite']}]")
    if kn.get("records_withheld_by_access_control"):
        L.append(f"- {kn['records_withheld_by_access_control']} internal record(s) are not available at your access level.")
    L.append("\n## What has changed (last 14 days)")
    L += [f"- {r['title']} ({r['published']}) [{r['cite']}]" for r in recent] or ["- No new events in the last 14 days."]
    L.append("\n## Why it matters _(analysis, not verified fact)_")
    impl = []
    for r in recent[:1]:
        ev = db.get(Event, int(reg.items[r["cite"]].link.split("/")[-1]))
        impl = (ev.implications or {}).get("by_role", {}).get(p.active_role, [])
    L += [f"- {i}" for i in impl] or ["- No role-specific implications generated."]
    L.append("\n## What remains uncertain")
    unc = [f"- Latest event evidence is **{r['evidence_status']}**: {r['title']} [{r['cite']}]" for r in recent if r["evidence_status"] in ("unverified", "disputed")]
    unc += [f"- {g['question']}" for g in gaps]
    L += unc or ["- No open uncertainties recorded."]
    L.append("\n## Recommended actions")
    acts = [f"- Ask {g['proposal']['recipient']}: {g['question']}" for g in gaps if g["proposal"].get("status") == "draft"]
    acts += [f"- {i}" for i in impl[1:3]]
    L += acts or ["- Monitor."]
    L.append("\n## Sources")
    used = reg.used("\n".join(L))
    for cit in used:
        L.append(f"- [{cit['id']}] {cit['title']}" + (f" — {cit.get('publisher')}" if cit.get("publisher") else "") + (f" ({cit.get('date')})" if cit.get("date") else "") + (f" · {cit['origin']}" if cit.get("origin") and cit["origin"] != "live" else ""))
    md = "\n".join(L)
    rep = Report(org_id=p.org_id, title=f"Company brief: {c.name}", kind="company_brief", author_id=p.employee_id, content_md=md, citations=used, subject_type="company", subject_id=c.id,
                 sensitivity="confidential" if any(x.get("sensitivity") in ("confidential", "restricted") for x in used) else "internal", generated_by="rules-v1")
    db.add(rep)
    audit(db, p, "report.company_brief", "company", c.id)
    db.commit()
    return {"id": rep.id, "title": rep.title, "content_md": md, "citations": used, "knowledge_gaps": gaps}


@router.post("/events/{event_id}/report")
def event_report(event_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from ..ai.tools import ToolContext, event_record

    e = db.get(Event, event_id)
    if not e or e.org_id != p.org_id:
        raise HTTPException(404, "Event not found")
    reg = CitationRegistry()
    r = event_record(ToolContext(db, p, reg), e)
    impl = (e.implications or {}).get("by_role", {})
    from ..intel.implications import ROLE_LABELS

    L = [f"# Event report: {e.title}", f"_Evidence: **{e.status}** · confidence {e.confidence:.2f} · {e.independent_source_count} independent source(s) · priority {e.priority} · data origin {e.data_origin}_",
         "\n## Facts", f"- {e.summary} [{r['cite']}]"]
    L += [f"- Source: {reg.items[s['cite']].publisher} — {reg.items[s['cite']].title} [{s['cite']}]" + ("" if s["independent"] else " _(syndicated copy; not counted as independent)_") for s in r["sources"]]
    L.append("\n## Departmental implications _(analysis, not verified fact)_")
    for k, v in impl.items():
        if v:
            L.append(f"**{ROLE_LABELS.get(k, k)}**")
            L += [f"- {x}" for x in v]
    L.append("\n## Scoring")
    for k, v in (e.scoring or {}).items():
        if isinstance(v, dict) and k != "version":
            L.append(f"- **{k}**: " + "; ".join(f"{kk}: {vv.get('reason') if isinstance(vv, dict) else vv}" for kk, vv in v.items()))
    md = "\n".join(L)
    rep = Report(org_id=p.org_id, title=f"Event report: {e.title}"[:300], kind="event_report", author_id=p.employee_id, content_md=md, citations=reg.used(md), subject_type="event", subject_id=e.id, generated_by="rules-v1")
    db.add(rep)
    db.commit()
    return {"id": rep.id, "title": rep.title, "content_md": md}


@router.get("/reports")
def reports(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    rows = db.scalars(select(Report).where(Report.org_id == p.org_id, or_(Report.author_id == p.employee_id, any_(Report.shared_with_employee_ids) == p.employee_id, any_(Report.shared_with_departments) == p.department)).order_by(desc(Report.created_at)).limit(100)).all()
    return [{"id": r.id, "title": r.title, "kind": r.kind, "author": db.get(Employee, r.author_id).name, "created_at": iso(r.created_at), "sensitivity": r.sensitivity, "shared": bool(r.shared_with_employee_ids or r.shared_with_departments)} for r in rows]


@router.get("/reports/{rid}")
def report(rid: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    r = db.get(Report, rid)
    if not r or r.org_id != p.org_id or not (r.author_id == p.employee_id or p.employee_id in (r.shared_with_employee_ids or []) or p.department in (r.shared_with_departments or [])):
        raise HTTPException(404, "Report not found")
    if not p.can_read(r.sensitivity, None, author_id=r.author_id):
        raise HTTPException(403, "Report above your clearance")
    return {"id": r.id, "title": r.title, "kind": r.kind, "content_md": r.content_md, "citations": r.citations, "author": db.get(Employee, r.author_id).name, "created_at": iso(r.created_at),
            "shared_with_employee_ids": r.shared_with_employee_ids, "shared_with_departments": r.shared_with_departments, "sensitivity": r.sensitivity}


class ReportShare(BaseModel):
    employee_ids: list[int] = []
    departments: list[str] = []


@router.post("/reports/{rid}/share")
def share_report(rid: int, body: ReportShare, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from ..alerts.engine import notify

    r = db.get(Report, rid)
    if not r or r.author_id != p.employee_id:
        raise HTTPException(404, "Report not found")
    r.shared_with_employee_ids = sorted(set(r.shared_with_employee_ids or []) | set(body.employee_ids))
    r.shared_with_departments = sorted(set(r.shared_with_departments or []) | {d for d in body.departments if d in ALL_ROLE_KEYS})
    for eid in body.employee_ids:
        notify(db, org_id=p.org_id, employee_id=eid, kind="share", title=f"{p.name} shared a report: {r.title}"[:400], link=f"/reports/{r.id}", reason="report shared with you")
    audit(db, p, "report.share", "report", r.id, employees=body.employee_ids, departments=body.departments)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ scenarios


class ScenarioIn(BaseModel):
    name: str
    scenario_type: str
    description: str = ""
    assumptions: dict
    evidence_event_ids: list[int] = []
    uncertainties: list[str] = []
    alternatives: list[str] = []


def _scenario_dict(db: Session, s: Scenario) -> dict:
    res = db.scalars(select(ScenarioResult).where(ScenarioResult.scenario_id == s.id).order_by(desc(ScenarioResult.id)).limit(5)).all()
    evs = [event_summary(e) for e in db.scalars(select(Event).where(Event.id.in_(s.evidence_event_ids or [-1]))).unique()]
    return {"id": s.id, "name": s.name, "scenario_type": s.scenario_type, "description": s.description, "baseline": s.baseline, "assumptions": s.assumptions, "uncertainties": s.uncertainties,
            "alternatives": s.alternatives, "evidence": evs, "created_at": iso(s.created_at), "data_origin": s.data_origin,
            "results": [{"id": r.id, "engine": r.engine, "engine_version": r.engine_version, "inputs_hash": r.inputs_hash, "results": r.results, "created_at": iso(r.created_at)} for r in res]}


@router.get("/scenarios")
def list_scenarios(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:read")
    return [_scenario_dict(db, s) for s in db.scalars(select(Scenario).where(Scenario.org_id == p.org_id).order_by(desc(Scenario.id)))]


@router.post("/scenarios")
def create_scenario(body: ScenarioIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("scenarios:create")
    s = Scenario(org_id=p.org_id, name=body.name[:300], scenario_type=body.scenario_type, description=body.description, assumptions=body.assumptions, baseline={k: v for k, v in body.assumptions.items() if not k.startswith("delay")},
                 evidence_event_ids=body.evidence_event_ids, uncertainties=body.uncertainties, alternatives=body.alternatives, created_by=p.employee_id, data_origin="user")
    db.add(s)
    db.commit()
    return _scenario_dict(db, s)


@router.post("/scenarios/{sid}/run")
def run_scenario(sid: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("finance:calculate")
    s = db.get(Scenario, sid)
    if not s or s.org_id != p.org_id:
        raise HTTPException(404, "Scenario not found")
    res = evaluate_scenario_assumptions(s.assumptions)
    db.add(ScenarioResult(scenario_id=s.id, engine="finance", engine_version=res["engine_version"], inputs_hash=res["inputs_hash"], results=res, created_by=p.employee_id))
    audit(db, p, "scenario.run", "scenario", s.id)
    db.commit()
    return _scenario_dict(db, s)



@router.post("/finance/calculate")
def finance_calc(
    body: dict,
    p: Principal = Depends(get_principal)
):
    # Preserve existing access control.
    p.require("finance:calculate")

    # ========================================================
    # FINANCE-V4 SUPPORTED ASSUMPTIONS
    # ========================================================
    # Support both original project valuations and expanded
    # forward-looking infrastructure risk assessments.

    allowed = {

        # VALUATION PERSPECTIVE
        "valuation_perspective",

        # ORIGINAL PROJECT ASSUMPTIONS
        "capex_m_eur",
        "construction_years",
        "annual_revenue_m_eur",
        "opex_m_eur_per_year",
        "lifetime_years",
        "discount_rate_pct",

        # FORWARD-LOOKING CAPITAL EXPENDITURE
        "approved_capex_m_eur",
        "actual_capex_m_eur",
        "remaining_capex_m_eur",
        "remaining_construction_years",

        # INCREMENTAL RISK EXPOSURE
        "incremental_capex_m_eur",
        "incremental_revenue_m_eur_per_year",
        "incremental_opex_m_eur_per_year",

        # CONSTRUCTION DELAYS
        "delay_months",
        "delay_cost_m_eur_per_month",
        "capitalised_delay_cost_fraction",
        "deferred_capex_fraction",

        # FINANCIAL ESCALATION
        "capex_escalation_pct",
        "opex_escalation_pct",
        "revenue_escalation_pct",

        # PRICE BASIS
        "capex_price_basis",
        "operating_price_basis",
    }

    # VALIDATION:
    # Unsupported assumptions must not be silently discarded.

    unknown = set(body) - allowed

    if unknown:
        raise HTTPException(
            status_code=422,
            detail=(
                "Unsupported financial assumptions: "
                + ", ".join(sorted(unknown))
            )
        )

    # CALCULATION:
    # Preserve numerical and categorical inputs.
    # The financial engine handles their validation.
    #
    # Invalid assumptions produce a meaningful API error
    # instead of an internal server error.

    try:
        return evaluate_scenario_assumptions(dict(body))

    except (TypeError, ValueError, OverflowError) as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc)
        ) from exc



class EngIn(BaseModel):
    bus: str = "DE-ROST"
    added_mw: float = Field(400, ge=1, le=5000)
    mode: str = "charge"
    event_id: int | None = None
    save: bool = True


@router.get("/engineering/baseline")
def eng_baseline(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return run_baseline(db, p.org_id)


@router.post("/engineering/scenario")
def eng_scenario(body: EngIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("engineering:run")
    res = run_injection_scenario(db, p.org_id, body.bus, body.added_mw, body.mode)
    if body.save:
        s = Scenario(org_id=p.org_id, name=f"Network: +{body.added_mw:.0f} MW storage at {body.bus}", scenario_type="engineering", description="Preliminary synthetic DC power-flow scenario",
                     assumptions=res["assumptions"], evidence_event_ids=[body.event_id] if body.event_id else [], uncertainties=res["limitations"][:3], created_by=p.employee_id, data_origin="user")
        db.add(s)
        db.flush()
        import hashlib

        db.add(ScenarioResult(scenario_id=s.id, engine="dc_power_flow", engine_version=res["engine"], inputs_hash=hashlib.sha256(json.dumps(res["assumptions"], sort_keys=True).encode()).hexdigest(), results=res, created_by=p.employee_id))
        audit(db, p, "engineering.run", "scenario", s.id)
        db.commit()
        res["scenario_id"] = s.id
    return res
