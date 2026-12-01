"""Personalised daily brief. The same events produce different insights per role:
implications are taken from ``Event.implications.by_role[active_role]``."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import any_, desc, or_, select
from sqlalchemy.orm import Session

from ..ai.tools import CitationRegistry, ToolContext, cite_event
from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import (
    Alert,
    Company,
    Event,
    FollowUpTask,
    KnowledgeRequest,
    Meeting,
    MeetingParticipant,
    Notification,
    Opportunity,
    Role,
    Watchlist,
    WatchlistItem,
)
from ..intel.implications import ROLE_LABELS


def followed_company_ids(db: Session, employee_id: int) -> list[int]:
    return [r[0] for r in db.execute(select(WatchlistItem.item_id).join(Watchlist, Watchlist.id == WatchlistItem.watchlist_id).where(Watchlist.employee_id == employee_id, WatchlistItem.item_type == "company"))]


def build_brief(db: Session, p: Principal, cites: CitationRegistry | None = None) -> dict:
    cites = cites or CitationRegistry()
    ctx = ToolContext(db, p, cites)
    now = utcnow()
    role = db.scalar(select(Role).where(Role.key == p.active_role))
    focus = set(role.focus_event_types if role else [])
    followed = set(followed_company_ids(db, p.employee_id))
    events = db.scalars(select(Event).where(Event.org_id == p.org_id, Event.is_noise.is_(False), Event.status != "superseded", Event.first_published_at >= now - timedelta(days=7))).unique().all()

    def score(e: Event) -> float:
        s = e.relevance + (15 if e.event_type in focus else 0) + {"P0": 30, "P1": 15, "P2": 5}.get(e.priority, 0)
        if followed & {ec.company_id for ec in e.companies}:
            s += 15
        return s

    ranked = sorted(events, key=score, reverse=True)
    major = []
    for e in ranked[:6]:
        impl = (e.implications or {}).get("by_role", {}).get(p.active_role, [])
        major.append({"cite": cite_event(ctx, e), "event_id": e.id, "title": e.title, "priority": e.priority, "status": e.status, "confidence": e.confidence,
                      "relevance": e.relevance, "type": e.event_type, "data_origin": e.data_origin, "implications_for_role": impl,
                      "why_for_you": [w for w in [("in your department focus" if e.event_type in focus else None), ("involves a company you follow" if followed & {ec.company_id for ec in e.companies} else None)] if w]})
    alerts = db.scalars(select(Notification).where(Notification.employee_id == p.employee_id, Notification.kind == "alert", Notification.acknowledged_at.is_(None)).order_by(Notification.priority, desc(Notification.created_at)).limit(5)).all()
    # Show the alert's current title (evidence status may have changed since the notification was sent).
    alert_titles = {a.id: a.title for a in db.scalars(select(Alert).where(Alert.id.in_([n.alert_id for n in alerts if n.alert_id])))}
    company_updates = []
    for cid in followed:
        c = db.get(Company, cid)
        evs = [e for e in events if cid in {ec.company_id for ec in e.companies}]
        if c and evs:
            company_updates.append({"company_id": cid, "company": c.name, "events": [{"cite": cite_event(ctx, e), "event_id": e.id, "title": e.title, "status": e.status} for e in evs[:3]]})
    opps = db.scalars(select(Opportunity).where(Opportunity.org_id == p.org_id, or_(Opportunity.owner_id == p.employee_id, any_(Opportunity.departments) == p.active_role)).order_by(desc(Opportunity.score)).limit(4)).all()
    meetings = db.scalars(
        select(Meeting).join(MeetingParticipant, MeetingParticipant.meeting_id == Meeting.id).where(MeetingParticipant.employee_id == p.employee_id, Meeting.starts_at >= now, Meeting.starts_at <= now + timedelta(days=7)).order_by(Meeting.starts_at)
    ).unique().all()
    tasks = db.scalars(select(FollowUpTask).where(FollowUpTask.assignee_id == p.employee_id, FollowUpTask.status == "open").order_by(FollowUpTask.due_date)).all()
    kreqs = db.scalars(select(KnowledgeRequest).where(or_(KnowledgeRequest.recipient_id == p.employee_id, KnowledgeRequest.requester_id == p.employee_id), KnowledgeRequest.status.in_(["sent", "answered"]))).all()

    investigations = []
    from ..ai.gaps import detect_gaps

    for cu in company_updates[:3]:
        c = db.get(Company, cu["company_id"])
        for g in detect_gaps(ctx, c)[:2]:
            investigations.append({"company": c.name, "company_id": c.id, "question": g["question"], "why": g["why"]})
    # Recently confirmed knowledge that enriches today's events (e.g. a colleague's answer).
    from ..auth.access import record_filter
    from ..core.models import KnowledgeEntry

    involved = {ec.company_id for e in ranked[:6] for ec in e.companies} | set(followed_company_ids(db, p.employee_id))
    fresh_knowledge = []
    if involved:
        for k in db.scalars(select(KnowledgeEntry).where(record_filter(p, KnowledgeEntry), KnowledgeEntry.company_id.in_(involved), KnowledgeEntry.created_at >= now - timedelta(days=3)).order_by(desc(KnowledgeEntry.created_at)).limit(4)):
            kc = cites.add("knowledge", k.id, title=f"Internal {k.entry_type.replace('_', ' ')}", link=f"/companies/{k.company_id}", origin=k.data_origin, sensitivity=k.sensitivity)
            fresh_knowledge.append({"cite": kc, "company_id": k.company_id, "content": k.content, "type": k.entry_type, "source_type": k.source_type})

    return {
        "role": p.active_role,
        "role_label": ROLE_LABELS.get(p.active_role, p.active_role),
        "generated_at": now.isoformat(),
        "major_developments": major,
        "critical_alerts": [{"id": n.id, "title": (alert_titles.get(n.alert_id) or n.title), "priority": n.priority, "link": n.link, "created_at": n.created_at.isoformat()} for n in alerts],
        "company_updates": company_updates,
        "new_internal_knowledge": fresh_knowledge,
        "opportunities": [{"id": o.id, "title": o.title, "score": o.score, "type": o.opportunity_type, "company_id": o.company_id} for o in opps],
        "upcoming_meetings": [{"id": m.id, "title": m.title, "starts_at": m.starts_at.isoformat(), "company_id": m.company_id} for m in meetings],
        "follow_ups": [{"id": t.id, "title": t.title, "due": t.due_date.isoformat() if t.due_date else None} for t in tasks],
        "knowledge_requests": [{"id": k.id, "question": k.question, "status": k.status, "direction": "incoming" if k.recipient_id == p.employee_id else "outgoing"} for k in kreqs],
        "recommended_investigations": investigations,
        "citations": [c.as_dict() for c in cites.items.values()],
        "generated_by": "rules-v1",
    }
