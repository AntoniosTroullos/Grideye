"""Case tracking for security analysts (``cases-v1``).

A case is a situation an analyst follows over days or weeks: a permit fight on a build project, a series of attacks
on grid assets, drone sightings near energy sites. Each case keeps:

* status: open, monitoring, escalated or closed (closing needs a reason);
* severity 0-3, the same scale as the daily threat brief;
* an assessment in the analyst's words;
* indicators to watch, each watching / seen / cleared;
* a timeline: every public event attached to it (with its evidence label) and every change made by a person.

New events attach on their own when they match one of the case's keywords (all words of the keyword must appear in
the headline or summary); analysts can also attach an event by hand. Matching is a text rule, shown as the reason on
each attachment, never a model guess. Public sources only; no personal data is stored about anyone involved.
"""

from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import Event, SecurityCase, SecurityCaseEvent
from .threat_brief import LABELS, SECTION_BY_KEY

VERSION = "cases-v1"
STATUSES = ("open", "monitoring", "escalated", "closed")
INDICATOR_STATES = ("watching", "seen", "cleared")
LOOKBACK_DAYS = 30

#: Starter cases for situations that were public at the start of the hackathon (9 Dec 2026). They are watch cases
#: for analysts to keep, edit or close; their assessments state only public facts.
STARTERS = [
    {"title": "Ventilus: permit disputes and local opposition", "section": "projects", "project_key": "ventilus", "severity": 2, "lat": 51.0, "lon": 3.1,
     "keywords": ["ventilus", "gezelle"],
     "assessment": "Watch case. On 30 September 2026 the Council for Permit Disputes suspended the permit for the Gezelle substation over protected "
                   "species (ruling RVVB.2627.0073). Further rulings, appeals or protests can delay the 380 kV link from the coast.",
     "indicators": ["New ruling or hearing date at the Council for Permit Disputes", "New appeals by municipalities or residents",
                    "Protest calls along the route in West Flanders"]},
    {"title": "Boucle du Hainaut: permit and opposition", "section": "projects", "project_key": "boucle-du-hainaut", "severity": 1, "lat": 50.55, "lon": 3.9,
     "keywords": ["boucle du hainaut"],
     "assessment": "Watch case. The 380 kV line across Hainaut depends on Walloon permit decisions and faces local opposition.",
     "indicators": ["Walloon permit decision", "Appeals to the Council of State", "Protest calls or petitions in the affected municipalities"]},
    {"title": "Attacks on grid assets in Germany (direct action)", "section": "far_left", "severity": 2, "lat": 52.52, "lon": 13.40,
     "keywords": ["brandanschlag strom", "brandanschlag kabel", "linksextrem strom", "vulkangruppe", "sabotage stromnetz", "arson power grid", "arson substation"],
     "assessment": "Watch case. The arson attack on grid cables in Berlin on 3 January 2026 shows the method; such attacks are usually claimed on "
                   "activist sites. Copycat risk for 50Hertz sites in Berlin and Brandenburg.",
     "indicators": ["New claim of responsibility naming energy infrastructure", "Incident at a substation or cable bridge in Berlin or Brandenburg",
                    "Police or Verfassungsschutz warning about attacks on infrastructure"]},
    {"title": "Drones and hybrid activity near Belgian energy sites", "section": "state_hybrid", "severity": 1, "lat": 51.3, "lon": 3.2,
     "keywords": ["drone doel", "drones doel", "drone tihange", "drones tihange", "drone zeebrugge", "drones zeebrugge", "drones belgium", "drones belgi",
                  "subsea cable north sea", "undersea cable north sea"],
     "assessment": "Watch case. Drone sightings over Belgian sites (including Doel in November 2025) and damage to subsea cables elsewhere in Europe "
                   "make hybrid activity near coastal and offshore assets a standing concern.",
     "indicators": ["Repeated drone sightings near Doel, Tihange, Zeebrugge or offshore sites", "Change in the national threat level (OCAM/CUTA)",
                    "Damage or suspected tampering on North Sea cables"]},
]


def _now_iso() -> str:
    return utcnow().isoformat()


def _log(c: SecurityCase, by: str, what: str) -> None:
    c.log = [*(c.log or []), {"at": _now_iso(), "by": by, "what": what}]
    c.updated_at = utcnow()


def ensure_starters(db: Session, org_id: int) -> int:
    """Create the starter cases once per organization (even if an analyst opened a case first, e.g. from the bot)."""
    if db.scalar(select(func.count()).select_from(SecurityCase).where(SecurityCase.org_id == org_id, SecurityCase.origin == "starter")):
        return 0
    for s in STARTERS:
        c = SecurityCase(org_id=org_id, title=s["title"], section=s["section"], project_key=s.get("project_key"), severity=s["severity"],
                         assessment=s["assessment"], keywords=s["keywords"], lat=s.get("lat"), lon=s.get("lon"), origin="starter", status="open",
                         indicators=[{"text": t, "state": "watching", "updated_at": _now_iso()} for t in s["indicators"]], log=[])
        _log(c, "GridEye", "Starter case opened from public reporting; an analyst should confirm, edit or close it.")
        db.add(c)
    db.flush()
    return len(STARTERS)


def _matches(text: str, keyword: str) -> bool:
    low = text.lower()
    return all(re.search(r"\b" + re.escape(w), low) for w in keyword.lower().split())


def match_new_events(db: Session, c: SecurityCase) -> int:
    """Attach events published since the last match (or in the last 30 days) that match a keyword."""
    if c.status == "closed" or not c.keywords:
        return 0
    now = utcnow()
    since = max(c.last_matched_at or (now - timedelta(days=LOOKBACK_DAYS)), now - timedelta(days=LOOKBACK_DAYS))
    have = set(db.scalars(select(SecurityCaseEvent.event_id).where(SecurityCaseEvent.case_id == c.id)))
    n = 0
    for e in db.scalars(select(Event).where(Event.org_id == c.org_id, Event.status != "superseded", Event.data_origin != "synthetic",
                                            Event.first_detected_at >= since).limit(3000)).unique():
        if e.id in have:
            continue
        text = f"{e.title}. {e.summary or ''}"
        kw = next((k for k in c.keywords if _matches(text, k)), None)
        if kw:
            db.add(SecurityCaseEvent(case_id=c.id, event_id=e.id, added_by="auto", reason=f"matched keyword '{kw}'"))
            have.add(e.id)
            n += 1
    c.last_matched_at = now
    if n:
        c.updated_at = now
    db.flush()
    return n


def _event_row(e: Event, link: SecurityCaseEvent) -> dict:
    return {"kind": "event", "at": (e.first_published_at or e.first_detected_at).isoformat() if (e.first_published_at or e.first_detected_at) else None,
            "event_id": e.id, "title": e.title, "label": LABELS.get(e.status, "unconfirmed"), "status": e.status,
            "independent_sources": e.independent_source_count, "added_by": link.added_by, "reason": link.reason,
            "added_at": link.added_at.isoformat() if link.added_at else None}


def as_dict(db: Session, c: SecurityCase, full: bool = False) -> dict:
    links = db.execute(select(SecurityCaseEvent, Event).join(Event, Event.id == SecurityCaseEvent.event_id)
                       .where(SecurityCaseEvent.case_id == c.id)).all()
    events = sorted((_event_row(e, link) for link, e in links), key=lambda r: r["at"] or "", reverse=True)
    since = utcnow() - timedelta(days=1)
    out = {
        "id": c.id, "title": c.title, "section": c.section, "section_title": SECTION_BY_KEY.get(c.section, {}).get("title", {}).get("en", c.section),
        "status": c.status, "severity": c.severity, "assessment": c.assessment, "indicators": c.indicators or [], "keywords": c.keywords or [],
        "project_key": c.project_key, "lat": c.lat, "lon": c.lon, "origin": c.origin,
        "created_at": c.created_at.isoformat() if c.created_at else None, "updated_at": c.updated_at.isoformat() if c.updated_at else None,
        "closed_at": c.closed_at.isoformat() if c.closed_at else None,
        "event_count": len(events), "new_events_24h": sum(1 for r in events if r["added_at"] and r["added_at"] >= since.isoformat()),
        "latest_event": events[0] if events else None,
        "indicators_seen": sum(1 for i in (c.indicators or []) if i.get("state") == "seen"),
    }
    if full:
        changes = [{"kind": "change", "at": x["at"], "by": x["by"], "what": x["what"]} for x in (c.log or [])]
        out["timeline"] = sorted(events + changes, key=lambda r: r["at"] or "", reverse=True)
    return out


def listing(db: Session, org_id: int, include_closed: bool = False) -> dict:
    ensure_starters(db, org_id)
    q = select(SecurityCase).where(SecurityCase.org_id == org_id)
    if not include_closed:
        q = q.where(SecurityCase.status != "closed")
    cases = list(db.scalars(q.order_by(SecurityCase.severity.desc(), SecurityCase.updated_at.desc())))
    for c in cases:
        match_new_events(db, c)
    db.commit()
    rows = [as_dict(db, c) for c in cases]
    return {"version": VERSION, "cases": rows, "counts": {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES},
            "definition": "A case follows one situation over time. New public events attach automatically when they match a case keyword "
                          "(all words present); the reason is shown on each. Severity uses the threat brief's 0-3 scale.",
            "statuses": list(STATUSES), "indicator_states": list(INDICATOR_STATES)}


def create(db: Session, p: Principal, title: str, section: str, severity: int = 1, assessment: str = "", keywords: list[str] | None = None,
           indicators: list[str] | None = None, event_id: int | None = None) -> SecurityCase:
    if section not in SECTION_BY_KEY:
        raise ValueError(f"section must be one of {', '.join(SECTION_BY_KEY)}")
    c = SecurityCase(org_id=p.org_id, title=title.strip()[:300], section=section, severity=max(0, min(3, severity)), assessment=assessment.strip(),
                     keywords=[k.strip().lower() for k in (keywords or []) if k.strip()][:20], origin="analyst", created_by_id=p.employee_id, status="open",
                     indicators=[{"text": t.strip(), "state": "watching", "updated_at": _now_iso()} for t in (indicators or []) if t.strip()], log=[])
    _log(c, p.name, "Case opened.")
    db.add(c)
    db.flush()
    if event_id is not None:
        attach(db, p, c, event_id, "opened from this event")
    match_new_events(db, c)
    db.commit()
    return c


def attach(db: Session, p: Principal, c: SecurityCase, event_id: int, note: str = "") -> None:
    e = db.get(Event, event_id)
    if e is None or e.org_id != c.org_id:
        raise LookupError("event not found")
    if c.lat is None and e.lat is not None and e.geo_precision in ("point", "city"):
        c.lat, c.lon = e.lat, e.lon
    if not db.scalar(select(SecurityCaseEvent.id).where(SecurityCaseEvent.case_id == c.id, SecurityCaseEvent.event_id == event_id)):
        db.add(SecurityCaseEvent(case_id=c.id, event_id=event_id, added_by="analyst", reason=note or "attached by an analyst"))
        _log(c, p.name, f"Attached event: {e.title[:160]}")


def update(db: Session, p: Principal, c: SecurityCase, *, status: str | None = None, severity: int | None = None, assessment: str | None = None,
           indicator: dict | None = None, add_indicator: str | None = None, keywords: list[str] | None = None, close_reason: str | None = None) -> SecurityCase:
    if status is not None and status != c.status:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        if status == "closed" and not (close_reason or "").strip():
            raise ValueError("closing a case needs a reason")
        _log(c, p.name, f"Status {c.status} -> {status}" + (f": {close_reason.strip()}" if status == "closed" else ""))
        c.status = status
        c.closed_at = utcnow() if status == "closed" else None
    if severity is not None and severity != c.severity:
        _log(c, p.name, f"Severity {c.severity} -> {max(0, min(3, severity))}")
        c.severity = max(0, min(3, severity))
    if assessment is not None and assessment.strip() != (c.assessment or ""):
        c.assessment = assessment.strip()
        _log(c, p.name, "Assessment updated.")
    if indicator is not None:
        i, state = int(indicator.get("index", -1)), indicator.get("state")
        inds = list(c.indicators or [])
        if not 0 <= i < len(inds) or state not in INDICATOR_STATES:
            raise ValueError("indicator needs a valid index and a state (watching, seen, cleared)")
        inds[i] = {**inds[i], "state": state, "updated_at": _now_iso()}
        c.indicators = inds
        _log(c, p.name, f"Indicator '{inds[i]['text'][:120]}' -> {state}")
    if add_indicator and add_indicator.strip():
        c.indicators = [*(c.indicators or []), {"text": add_indicator.strip(), "state": "watching", "updated_at": _now_iso()}]
        _log(c, p.name, f"Indicator added: {add_indicator.strip()[:120]}")
    if keywords is not None:
        c.keywords = [k.strip().lower() for k in keywords if k.strip()][:20]
        c.last_matched_at = None
        _log(c, p.name, "Keywords changed: " + ", ".join(c.keywords))
        match_new_events(db, c)
    db.commit()
    return c
