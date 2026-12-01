"""Event-driven alerting: route P0/P1 events to responsible employees.

Routing considers department focus, followed companies (watchlists), owned projects
with exposure, upcoming meetings with an involved company, and each employee's
notification preferences. External channels run in sandbox mode unless configured;
sandbox deliveries are recorded as ``simulated`` and never contact third parties.
GRIDEYE is not a replacement for operational emergency systems.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import (
    Alert,
    Employee,
    Event,
    EventCompany,
    EventImpact,
    Meeting,
    MeetingParticipant,
    Notification,
    NotificationDelivery,
    Project,
    SourceDocument,
    UserPreference,
    Watchlist,
    WatchlistItem,
)
from ..core.settings import get_settings
from ..intel.classify import EVENT_TYPES

PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

DEPARTMENT_FOR_TYPE = {
    "grid_incident": "grid_engineering",
    "supply_disruption": "grid_engineering",
    "acquisition": "strategy_finance",
    "capital_markets": "strategy_finance",
    "investment": "strategy_finance",
    "regulatory": "regulatory",
    "partnership": "market_intel",
    "market_entry": "market_intel",
    "contract_award": "grid_engineering",
    "technology": "innovation",
    "project_milestone": "executive",
    "leadership": "market_intel",
    "general": "market_intel",
}

DEFAULT_CHANNELS = {"P0": ["in_app", "web_push", "email", "sms"], "P1": ["in_app", "email"], "P2": ["in_app"], "P3": []}


def explain(db: Session, event: Event) -> dict:
    docs = db.scalars(select(SourceDocument).where(SourceDocument.event_id == event.id).order_by(SourceDocument.trust_tier, SourceDocument.published_at)).all()
    impacts = db.scalars(select(EventImpact).where(EventImpact.event_id == event.id)).all()
    exposure = []
    for i in impacts:
        if i.project_id:
            p = db.get(Project, i.project_id)
            exposure.append(f"{p.code} {p.name}: {i.impact}" if p else i.impact)
    implications = (event.implications or {}).get("by_role", {})
    dept = DEPARTMENT_FOR_TYPE.get(event.event_type, "market_intel")
    return {
        "what": event.summary or event.title,
        "when": {"published": event.first_published_at.isoformat() if event.first_published_at else None, "detected": event.first_detected_at.isoformat() if event.first_detected_at else None},
        "evidence": {
            "status": event.status,
            "confidence": event.confidence,
            "independent_sources": event.independent_source_count,
            "sources": [{"publisher": d.publisher, "url": d.url, "title": d.title, "independent": d.is_independent} for d in docs[:5]],
            "unverified_warning": event.status in ("unverified", "disputed"),
        },
        "why_it_matters": (event.scoring or {}).get("relevance", {}),
        "exposure": exposure,
        "responsible_department": dept,
        "recommended_next": (implications.get(dept) or ["Review the event and its sources."])[0],
        "event_type_label": EVENT_TYPES.get(event.event_type, {}).get("label", event.event_type),
        "disclaimer": "GRIDEYE is not a replacement for operational emergency systems.",
    }


def _recipients(db: Session, event: Event) -> dict[int, list[str]]:
    reasons: dict[int, list[str]] = {}

    def add(emp_id: int, why: str):
        reasons.setdefault(emp_id, [])
        if why not in reasons[emp_id]:
            reasons[emp_id].append(why)

    dept = DEPARTMENT_FOR_TYPE.get(event.event_type, "market_intel")
    employees = db.scalars(select(Employee).where(Employee.org_id == event.org_id)).all()
    for e in employees:
        if e.department == dept:
            add(e.id, f"responsible department ({dept})")
        if event.priority == "P0" and e.department == "executive":
            add(e.id, "P0 events notify executive management")
    company_ids = [ec.company_id for ec in db.scalars(select(EventCompany).where(EventCompany.event_id == event.id))]
    if company_ids:
        rows = db.execute(
            select(Watchlist.employee_id).join(WatchlistItem, WatchlistItem.watchlist_id == Watchlist.id).where(WatchlistItem.item_type == "company", WatchlistItem.item_id.in_(company_ids))
        ).all()
        for (emp_id,) in rows:
            add(emp_id, "follows an involved company")
        soon = utcnow() + timedelta(days=14)
        mrows = db.execute(
            select(MeetingParticipant.employee_id, Meeting.title).join(Meeting, Meeting.id == MeetingParticipant.meeting_id).where(
                Meeting.company_id.in_(company_ids), Meeting.starts_at <= soon, MeetingParticipant.employee_id.is_not(None)
            )
        ).all()
        for emp_id, title in mrows:
            add(emp_id, f"recent/upcoming meeting: {title}")
    for i in db.scalars(select(EventImpact).where(EventImpact.event_id == event.id)):
        if i.project_id:
            p = db.get(Project, i.project_id)
            if p and p.owner_employee_id:
                add(p.owner_employee_id, f"owns exposed project {p.code}")
    return reasons


def deliver(db: Session, notification: Notification, channels: list[str], employee: Employee) -> None:
    s = get_settings()
    for ch in channels:
        if ch == "in_app":
            db.add(NotificationDelivery(notification_id=notification.id, channel="in_app", status="delivered", mode="live", detail="stored in notification center"))
            continue
        configured = {"email": bool(s.smtp_url), "sms": bool(s.sms_provider_url), "web_push": bool(s.vapid_private_key)}.get(ch, False)
        if s.notification_mode != "live" or not configured:
            target = {"email": employee.email, "sms": employee.phone or "(no phone on file)", "web_push": "browser subscription"}.get(ch, "")
            db.add(NotificationDelivery(notification_id=notification.id, channel=ch, status="simulated", mode="sandbox", detail=f"SANDBOX: would send to {target}; no external message sent"))
        else:  # pragma: no cover - live adapters require credentials
            db.add(NotificationDelivery(notification_id=notification.id, channel=ch, status="skipped", mode="live", detail="live adapter not enabled in this build"))


def evaluate_event_alerts(db: Session, event: Event) -> int:
    """Create (or upgrade) an alert for P0/P1 events and notify recipients. Idempotent."""
    if event.priority not in ("P0", "P1") or event.status == "superseded":
        return 0
    existing = db.scalars(select(Alert).where(Alert.event_id == event.id)).all()
    if any(PRIORITY_RANK[a.priority] <= PRIORITY_RANK[event.priority] for a in existing):
        _update_existing(db, event, existing)
        return 0
    expl = explain(db, event)
    label = "UNVERIFIED · " if event.status in ("unverified", "disputed") else ""
    alert = Alert(
        org_id=event.org_id,
        event_id=event.id,
        priority=event.priority,
        title=f"{event.priority} · {label}{event.title}"[:400],
        explanation=expl,
        responsible_department=expl["responsible_department"],
        escalate_after_minutes=30 if event.priority == "P0" else 240,
    )
    db.add(alert)
    db.flush()
    for emp_id, why in _recipients(db, event).items():
        emp = db.get(Employee, emp_id)
        pref = db.get(UserPreference, emp_id)
        channels = (pref.channels if pref and pref.channels else DEFAULT_CHANNELS).get(event.priority, ["in_app"])
        if "in_app" not in channels:
            channels = ["in_app", *channels]
        n = Notification(
            org_id=event.org_id,
            employee_id=emp_id,
            alert_id=alert.id,
            kind="alert",
            priority=event.priority,
            title=alert.title,
            body=f"{expl['what'][:280]} — Evidence: {event.status} ({event.independent_source_count} independent source(s)). Next: {expl['recommended_next']}",
            link=f"/events/{event.id}",
            routing_reason="; ".join(why),
        )
        db.add(n)
        db.flush()
        deliver(db, n, channels, emp)
    return 1


def _update_existing(db: Session, event: Event, alerts: list[Alert]) -> None:
    """When evidence status changes (e.g. unverified -> confirmed) refresh the alert and tell recipients."""
    for alert in alerts:
        old = (alert.explanation or {}).get("evidence", {}).get("status")
        # Always keep the explanation current (confidence, sources); only a status change notifies people.
        alert.explanation = explain(db, event)
        label = "UNVERIFIED · " if event.status in ("unverified", "disputed") else ""
        alert.title = f"{alert.priority} · {label}{event.title}"[:400]
        if old == event.status:
            continue
        recipients = {n.employee_id for n in db.scalars(select(Notification).where(Notification.alert_id == alert.id))}
        for emp_id in recipients:
            notify(db, org_id=event.org_id, employee_id=emp_id, kind="alert_update", priority=alert.priority,
                   title=f"Evidence update: {old} → {event.status} · {event.title}"[:400],
                   body=f"Now supported by {event.independent_source_count} independent source(s); confidence {event.confidence:.2f}.",
                   link=f"/events/{event.id}", reason="recipient of the original alert")


def notify(db: Session, *, org_id: int, employee_id: int, kind: str, title: str, body: str = "", link: str | None = None, priority: str | None = None, reason: str = "") -> Notification:
    n = Notification(org_id=org_id, employee_id=employee_id, kind=kind, title=title, body=body, link=link, priority=priority, routing_reason=reason)
    db.add(n)
    db.flush()
    db.add(NotificationDelivery(notification_id=n.id, channel="in_app", status="delivered", mode="live", detail="stored in notification center"))
    return n
