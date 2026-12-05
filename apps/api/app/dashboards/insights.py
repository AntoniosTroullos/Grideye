"""Department AI market intelligence (``dept-insights-v1``): the same market seen through one team's lens.

Deterministic, no LLM: events are ranked for the department (relevance, the department's focus
event types, priority, companies it works with), and the "so what" lines are the stored role
implications (``Event.implications.by_role``), which are labelled as analysis. Counts compare the
window with the one before it. Nothing here invents a number or a probability.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import Company, Event, Role
from ..intel.classify import EVENT_TYPES
from ..intel.implications import ROLE_LABELS

VERSION = "dept-insights-v1"

#: Companies each department cares about most, by the tenant's relationship tag.
RELATIONSHIPS = {
    "market_intel": ("partner", "customer", "competitor"),
    "strategy_finance": ("competitor", "watch"),
    "grid_engineering": ("supplier",),
    "regulatory": (),
    "executive": ("partner", "supplier", "competitor"),
    "innovation": ("partner", "watch"),
}

QUESTIONS = {
    "market_intel": ["Which partners had news this week?", "Which new companies could become partners?", "What are competing TSOs doing?"],
    "strategy_finance": ["Which deals and acquisitions matter for our strategy?", "What does the Helion acquisition of Voltaris mean for our projects?", "Where is capital flowing in grid technology?"],
    "grid_engineering": ["Which suppliers have risk signals?", "Which projects could be delayed by supply issues?", "Who internally knows about Voltaris Cables?"],
    "regulatory": ["Which consultations close soon?", "What changed in EU network codes this month?", "Which projects are exposed to new regulation?"],
    "executive": ["What are the most important developments this week?", "Which projects are at risk and why?", "What decisions are pending for me?"],
    "innovation": ["Which start-ups are developing grid-enhancing technologies?", "Which technologies have verified deployments?", "Which pilots should we consider?"],
}


def _label(t: str) -> str:
    return EVENT_TYPES.get(t, {}).get("label", t.replace("_", " ").title())


def build(db: Session, p: Principal, role: str, days: int) -> dict:
    now = utcnow()
    since, before = now - timedelta(days=days), now - timedelta(days=2 * days)
    base = select(Event).where(Event.org_id == p.org_id, Event.is_noise.is_(False), Event.status != "superseded")
    live = db.scalars(base.where(Event.first_published_at >= since)).unique().all()
    prev = db.scalars(base.where(Event.first_published_at < since, Event.first_published_at >= before)).unique().all()
    r = db.scalar(select(Role).where(Role.key == role))
    focus = list(r.focus_event_types if r else [])
    rel = RELATIONSHIPS.get(role, ())
    watched = {c.id: c for c in db.scalars(select(Company).where(Company.org_id == p.org_id, Company.org_relationship.in_(rel)))} if rel else {}

    def why(e: Event) -> list[str]:
        out = []
        if e.event_type in focus:
            out.append(f"{_label(e.event_type)} is a focus area for this team")
        names = [watched[ec.company_id].name for ec in e.companies if ec.company_id in watched]
        if names:
            out.append(f"involves {', '.join(sorted(set(names))[:2])} ({watched[next(ec.company_id for ec in e.companies if ec.company_id in watched)].org_relationship})")
        if e.priority in ("P0", "P1"):
            out.append(f"priority {e.priority}")
        return out

    def score(e: Event) -> float:
        s = e.relevance + (20 if e.event_type in focus else 0) + {"P0": 30, "P1": 15, "P2": 5}.get(e.priority, 0)
        return s + (15 if any(ec.company_id in watched for ec in e.companies) else 0)

    def ours(e: Event) -> bool:
        return e.event_type in focus or any(ec.company_id in watched for ec in e.companies)

    mine, prev_mine = [e for e in live if ours(e)], [e for e in prev if ours(e)]
    ranked = sorted(mine or live, key=score, reverse=True)[:4]
    insights = []
    for e in ranked:
        impl = (e.implications or {}).get("by_role", {}).get(role, [])
        insights.append({
            "event_id": e.id, "title": e.title, "type": _label(e.event_type), "priority": e.priority, "status": e.status, "data_origin": e.data_origin,
            "so_what": impl[0] if impl else None, "next_step": impl[1] if len(impl) > 1 else None, "why": why(e),
        })

    themes = []
    for t in focus:
        n, m = sum(1 for e in live if e.event_type == t), sum(1 for e in prev if e.event_type == t)
        themes.append({"type": t, "label": _label(t), "events": n, "previous": m, "trend": "up" if n > m else "down" if n < m else "flat"})

    high = sum(1 for e in mine if e.priority in ("P0", "P1"))
    unverified = sum(1 for e in mine if e.status in ("unverified", "disputed"))
    dept = ROLE_LABELS.get(role, role)
    if mine:
        top = max(themes, key=lambda t: t["events"]) if themes else None
        headline = f"{len(mine)} developments touch {dept} in the last {days} days ({len(mine) - len(prev_mine):+d} on the period before)."
        detail = [f"{high} {'is' if high == 1 else 'are'} high priority" if high else "None is high priority",
                  f"{unverified} still {'needs' if unverified == 1 else 'need'} verification" if unverified else "all are verified or corroborated"]
        if top and top["events"]:
            detail.append(f"the busiest theme is {top['label'].lower()} ({top['events']})")
        headline += " " + ", ".join(detail).capitalize() + "."
    else:
        headline = f"No developments in this team's focus areas in the last {days} days. The most relevant market news is shown instead."
    return {
        "version": VERSION, "role": role, "department": dept, "headline": headline, "insights": insights, "themes": themes,
        "questions": QUESTIONS.get(role, QUESTIONS["executive"]), "generated_by": f"{VERSION} (rule-based, no LLM)", "as_of": now.isoformat(),
        "definition": "Events ranked for this department by relevance, its focus event types, priority and the companies it works with. "
                      "'So what' and 'next step' are stored role implications (analysis, not fact). Counts compare with the previous window of the same length.",
    }
