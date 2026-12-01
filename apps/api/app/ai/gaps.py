"""Knowledge-gap detection: what we should know about a company after an event, but don't.

A gap is (a) an unresolved internal open question, or (b) a standard question for the
event type whose keywords appear in no accessible internal record. For each gap we
propose the most relevant colleague (meetings attended, records authored, expertise).
"""

from __future__ import annotations

from sqlalchemy import select

from ..auth.access import record_filter
from ..core.models import Company, Employee, Event, EventCompany, KnowledgeEntry, ProjectCompany
from .tools import ToolContext, get_employee_expertise

STANDARD_QUESTIONS = {
    "acquisition": [
        ("Does our framework agreement with {c} include a change-of-control clause, and what rights does it give us?", ["change of control", "change-of-control"]),
        ("Has {c} confirmed that delivery commitments for our projects stay in place under the new owner?", ["new owner", "new ownership", "under new ownership"]),
    ],
    "supply_disruption": [
        ("What revised delivery dates has {c} given for our orders?", ["revised delivery", "new delivery date"]),
    ],
    "capital_markets": [("Does the transaction change {c}'s ownership or credit risk for our contracts?", ["credit risk", "ownership change"])],
    "partnership": [("Does this partnership affect any exclusivity or confidentiality terms we have with {c}?", ["exclusivity"])],
}


def detect_gaps(ctx: ToolContext, company: Company, event: Event | None = None) -> list[dict]:
    db, p = ctx.db, ctx.principal
    accessible = db.scalars(select(KnowledgeEntry).where(KnowledgeEntry.company_id == company.id, record_filter(p, KnowledgeEntry))).all()
    text = " ".join(k.content.lower() for k in accessible)
    gaps: list[dict] = []
    for k in accessible:
        if k.entry_type == "open_question" and not k.resolved:
            gaps.append({"question": k.content, "why": "Unresolved open question in internal records", "kind": "open_question"})
    # Supplier/partner relationships make the standard questions material.
    is_counterparty = company.org_relationship in ("supplier", "partner") or bool(db.scalar(select(ProjectCompany.id).where(ProjectCompany.company_id == company.id).limit(1)))
    etype = event.event_type if event else None
    if event is None:
        latest = db.scalar(select(Event).join(EventCompany, EventCompany.event_id == Event.id).where(EventCompany.company_id == company.id).order_by(Event.first_published_at.desc()).limit(1))
        etype = latest.event_type if latest else None
    standard: list[dict] = []
    if is_counterparty and etype in STANDARD_QUESTIONS:
        for q, kws in STANDARD_QUESTIONS[etype]:
            if not any(kw in text for kw in kws):
                standard.append({"question": q.format(c=company.name), "why": f"No accessible internal record covers this after the {etype.replace('_', ' ')} event", "kind": "standard"})
    # Event-driven questions are the most time-critical, so they come first.
    return standard + gaps


def propose_request(ctx: ToolContext, company: Company, question: str) -> dict:
    experts = get_employee_expertise(ctx, topic=company.name, company=company.name)["experts"]
    if not experts:
        return {"status": "no_expert_found", "question": question, "company_id": company.id}
    top = experts[0]
    return {
        "status": "draft",
        "company_id": company.id,
        "company": company.name,
        "recipient_id": top["employee_id"],
        "recipient": top["name"],
        "recipient_title": top["title"],
        "rationale": "; ".join(top["evidence"][:3]),
        "question": question,
        "note": "Draft only. The requesting employee must confirm before it is sent.",
    }


def gaps_with_proposals(ctx: ToolContext, company: Company, event: Event | None = None) -> list[dict]:
    out = []
    for g in detect_gaps(ctx, company, event)[:3]:
        prop = propose_request(ctx, company, g["question"])
        out.append(g | {"proposal": prop})
    return out


def employee_name(ctx: ToolContext, emp_id: int) -> str:
    e = ctx.db.get(Employee, emp_id)
    return e.name if e else "colleague"
