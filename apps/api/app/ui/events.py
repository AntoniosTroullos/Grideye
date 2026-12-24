"""Events and source items for the web app: the event list, the map pins, the fetched items, and the top bar.

The action level comes from the rule-based priority (scoring-v4), not from a language model:
P0 and P1 are level 3 (act now), P2 is level 2 (prepare), P3 is level 1 (no action). An item that the noise filter hides
(ml/noise.py, intel/quality.py) is never "to act on"; it stays visible under "All signals" with the reason.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import Integer, and_, case, desc, func, or_, select
from sqlalchemy.orm import Session, defer, load_only

from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import Alert, EngineRun, Event, IngestionRun, Source, SourceDocument
from ..intel.geo import EUROPE
from ..risk import taxonomy
from .ids import decode, encode
from .shared import fingerprint, shared

#: The list and the map show the events of this window, as the event feed (/v1/events) does.
WINDOW_DAYS = 30
MAX_SOURCES = 5
MAX_SCENARIOS = 3
MAP_LIMIT = 300
#: No successful fetch for this long: the top bar says that the data is old.
STALE_AFTER_MINUTES = 180

KIND_OF_TYPE = {
    "grid_incident": "incident",
    "security_threat": "threat", "extreme_weather": "threat",
    "permit_decision": "decision", "regulatory": "decision",
    "project_milestone": "project_update", "contract_award": "project_update", "investment": "project_update",
    "supply_disruption": "market_supply", "acquisition": "market_supply", "capital_markets": "market_supply",
    "partnership": "market_supply", "market_entry": "market_supply",
}  # every other type is "background"
KIND_ORDER = ["incident", "threat", "decision", "project_update", "market_supply", "background"]
PRECISION = {"point": "exact", "city": "city", "region": "region", "country": "country"}
SOURCE_KIND = {"rss": "rss", "gdelt": "gdelt", "press_page": "html"}  # every other adapter is an API

LEVEL = case((Event.priority.in_(("P0", "P1")), 3), (Event.priority == "P2", 2), else_=1)
SEEN = func.coalesce(Event.first_published_at, Event.first_detected_at)
IS_ACTIVE = and_(Event.is_noise.is_(False), Event.priority.in_(("P0", "P1", "P2")))

#: The map also shows the European incidents of a low priority (europe-v1) as context (grey), for example those that were rated
#: before all countries counted the same (scoring-v4). They are not active events anywhere else.
EUROPE_CONTEXT = and_(Event.is_noise.is_(False), Event.priority == "P3", Event.country.in_(sorted(EUROPE)),
                      Event.event_type.in_(("grid_incident", "security_threat", "extreme_weather")))


def origin(value: str | None) -> str:
    """The data origin as the web app labels it. Replayed demo items are synthetic; an unknown value is never "live"."""
    return {"live": "live", "public_reference": "reference", "model": "model"}.get(value or "", "synthetic")


def web_url(url: str | None) -> str | None:
    """A link that a page may open: http(s) only, because the address comes from an external feed."""
    u = (url or "").strip()
    return u if u.lower().startswith(("http://", "https://")) else None


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def scope(p: Principal, now: datetime | None = None):
    """The events of the organization in the window. A merged event has no story of its own."""
    return and_(Event.org_id == p.org_id, Event.status != "superseded", Event.superseded_by_id.is_(None),
                SEEN >= (now or utcnow()) - timedelta(days=WINDOW_DAYS))


def get_event(db: Session, p: Principal, event_id: str | None) -> Event | None:
    n = decode("event", event_id)
    e = db.get(Event, n) if n else None
    return e if e and e.org_id == p.org_id and e.status != "superseded" else None


def _status(e: Event) -> tuple[str, str]:
    if e.is_noise or e.priority not in ("P0", "P1", "P2"):
        return "dismissed", "low_significance"
    return "active", "prepare" if e.priority == "P2" else "act_now"


def _reason(e: Event, p: Principal) -> str | None:
    """Why the event matters (rules-v1 implications for the role of the person), or why it is hidden."""
    if e.is_noise:
        why = str((e.noise_explanation or {}).get("decision") or "")
        return f"The noise filter: {why.removeprefix('hidden: ')}." if why else None
    by_role = (e.implications or {}).get("by_role", {})
    lines = by_role.get(p.active_role) or by_role.get("executive") or next((v for v in by_role.values() if v), [])
    return lines[0] if lines else None


def categories(e: Event) -> list[str]:
    return list(taxonomy.tag(f"{e.title}. {e.summary or ''}"))


def _sources(db: Session, ids: list[int]) -> dict[int, list[dict]]:
    if not ids:
        return {}
    out: dict[int, list[dict]] = defaultdict(list)
    rows = db.execute(select(SourceDocument, Source.name, Source.adapter).join(Source, Source.id == SourceDocument.source_id)
                      .options(load_only(SourceDocument.event_id, SourceDocument.title, SourceDocument.url, SourceDocument.publisher, SourceDocument.language,
                                         SourceDocument.published_at, SourceDocument.trust_tier, SourceDocument.is_independent))
                      .where(SourceDocument.event_id.in_(ids))
                      .order_by(desc(SourceDocument.is_independent), SourceDocument.trust_tier, desc(SourceDocument.published_at), SourceDocument.id))
    for d, name, adapter in rows:
        url = web_url(d.url)
        items = out[d.event_id]
        if url is None or len(items) >= MAX_SOURCES:
            continue
        items.append({"articleId": encode("document", d.id), "title": d.title, "url": url, "outlet": d.publisher or None, "language": d.language or None,
                      "publishedAt": iso(d.published_at), "sourceTier": min(3, max(1, d.trust_tier or 3)), "sourceName": name, "viaGdelt": adapter == "gdelt",
                      "isSyndicatedCopy": not d.is_independent, "isRepresentative": not items})
    return out


def _scenarios(db: Session, p: Principal, ids: list[int]) -> dict[int, list[dict]]:
    if not ids:
        return {}
    out: dict[int, list[dict]] = defaultdict(list)
    for run_id, event_id, title, at in db.execute(
        select(EngineRun.id, EngineRun.event_id, EngineRun.outputs["title"].astext, EngineRun.created_at)
        .where(EngineRun.author_id == p.employee_id, EngineRun.org_id == p.org_id, EngineRun.kind == "scenario_run", EngineRun.status == "succeeded",
               EngineRun.event_id.in_(ids)).order_by(desc(EngineRun.created_at))):
        out[event_id].append({"runId": run_id, "title": title or "Scenario", "finishedAt": iso(at)})
    return out


def _items(db: Session, p: Principal, events: list[Event]) -> list[dict]:
    """The events for the shared copy: of ``p``, only the organization and the role may change the result."""
    sources = _sources(db, [e.id for e in events])
    out = []
    for e in events:
        status, reason = _status(e)
        text = f"{e.title}. {e.summary or ''}"
        cats = categories(e)
        seen = e.first_published_at or e.first_detected_at
        out.append({
            "id": encode("event", e.id), "title": e.title, "headline": None, "summary": e.summary or None,
            "kind": KIND_OF_TYPE.get(e.event_type, "background"), "status": status, "statusReason": reason,
            "evidenceStatus": e.status if e.status in ("confirmed", "corroborated", "disputed") else "unverified",
            "confidence": min(1.0, max(0.0, e.confidence)) if e.confidence is not None else None,
            "categories": cats, "categoriesOrigin": "rules", "classifyVersion": taxonomy.VERSION,
            "relevance": 3 if e.priority in ("P0", "P1") else 2 if e.priority == "P2" else 1, "relevanceReason": _reason(e, p),
            "permitStage": taxonomy.permit_stage(text) if "permit_legal" in cats else None,
            "placeName": e.region or None, "country": e.country if e.country and len(e.country) == 2 and e.country.isalpha() else None,
            "firstSeenAt": iso(seen), "lastSeenAt": iso(seen), "articleCount": e.document_count or 0, "sourceCount": e.independent_source_count or 0,
            "dataOrigin": origin(e.data_origin), "sources": sources.get(e.id, []),
        })
    return out


def _with_scenarios(db: Session, p: Principal, items: list[dict]) -> list[dict]:
    """New items with the scenarios of the person. The items of the shared copy stay as they are."""
    runs = _scenarios(db, p, [decode("event", item["id"]) for item in items])
    own = [runs.get(decode("event", item["id"]), []) for item in items]
    return [item | {"scenarios": r[:MAX_SCENARIOS], "scenarioCount": len(r)} for item, r in zip(items, own, strict=True)]


def last_ingest(db: Session, p: Principal) -> datetime | None:
    return db.scalar(select(func.max(IngestionRun.finished_at)).join(Source, Source.id == IngestionRun.source_id)
                     .where(Source.org_id == p.org_id, Source.data_origin == "live", IngestionRun.status.in_(("success", "partial"))))


def _cursor(value: str) -> tuple[int, datetime, int]:
    level, seen, event_id = value.split("|")
    n = decode("event", event_id)
    if n is None:
        raise ValueError("The cursor is not valid.")
    at = datetime.fromisoformat(seen)
    if at.tzinfo is None:
        raise ValueError("The cursor is not valid.")
    return int(level), at, n


def list_events(db: Session, p: Principal, *, limit: int, cursor: str | None, category: str | None, evidence: str | None, kind: str | None,
                country: str | None, min_confidence: int | None, view: str) -> dict:
    after = _cursor(cursor) if cursor else None
    key = ("list", p.org_id, p.active_role, limit, cursor, category, evidence, kind, country, min_confidence, view)
    copy = shared(key, fingerprint(db, p.org_id, scope(p)), lambda: _read_list(
        db, p, limit=limit, after=after, category=category, evidence=evidence, kind=kind, country=country, min_confidence=min_confidence, view=view))
    return copy | {"items": _with_scenarios(db, p, copy["items"]), "totals": copy["totals"] | {"lastIngestAt": iso(last_ingest(db, p))}}


def _read_list(db: Session, p: Principal, *, limit: int, after: tuple[int, datetime, int] | None, category: str | None, evidence: str | None, kind: str | None,
               country: str | None, min_confidence: int | None, view: str) -> dict:
    base = scope(p)
    in_view = base if view == "all" else and_(base, IS_ACTIVE)
    where = [in_view]
    if evidence:
        where.append(Event.status == evidence)
    if kind == "background":
        where.append(Event.event_type.not_in(KIND_OF_TYPE))
    elif kind:
        where.append(Event.event_type.in_([t for t, k in KIND_OF_TYPE.items() if k == kind]))
    if country:
        where.append(Event.country == country)
    if min_confidence:
        where.append(Event.confidence >= min_confidence / 100 - 1e-9)
    found: list[Event] = []
    # The categories are rules on the text, not a column: read on until the page is full.
    while len(found) <= limit:
        stmt = select(Event).where(*where)
        if after:
            lv, at, n = after
            stmt = stmt.where(or_(LEVEL < lv, and_(LEVEL == lv, SEEN < at), and_(LEVEL == lv, SEEN == at, Event.id < n)))
        size = limit + 1 if not category else 200
        rows = list(db.scalars(stmt.order_by(desc(LEVEL), desc(SEEN), desc(Event.id)).limit(size)).unique())
        found += [e for e in rows if not category or category in categories(e)]
        if len(rows) < size:
            break
        last = rows[-1]
        after = (3 if last.priority in ("P0", "P1") else 2 if last.priority == "P2" else 1, last.first_published_at or last.first_detected_at, last.id)
    page = _items(db, p, found[:limit])
    tail = page[-1] if len(found) > limit else None

    total, active = db.execute(select(func.count(), func.coalesce(func.sum(case((IS_ACTIVE, 1), else_=0)), 0).cast(Integer)).where(base)).one()
    docs, skipped = db.execute(select(func.count(), func.coalesce(func.sum(case((Event.is_noise.is_(True), 1), else_=0)), 0).cast(Integer))
                               .select_from(SourceDocument).join(Event, Event.id == SourceDocument.event_id, isouter=True)
                               .where(SourceDocument.org_id == p.org_id)).one()
    types = set(db.scalars(select(Event.event_type).where(in_view).distinct()))
    kinds = {KIND_OF_TYPE.get(t, "background") for t in types}
    return {
        "items": page,
        "nextCursor": f"{tail['relevance']}|{tail['lastSeenAt']}|{tail['id']}" if tail else None,
        "totals": {
            "events": total if view == "all" else active, "activeEvents": active, "dismissedEvents": total - active, "candidateEvents": 0,
            "mergedEvents": db.scalar(select(func.count()).select_from(Event).where(Event.org_id == p.org_id, Event.status == "superseded")) or 0,
            "articles": docs, "skippedArticles": skipped,
            "sources": db.scalar(select(func.count()).select_from(Source).where(Source.org_id == p.org_id, Source.is_active.is_(True))) or 0,
            "unclassifiedEvents": 0,
        },
        "options": {"kinds": [k for k in KIND_ORDER if k in kinds],
                    "countries": sorted(c for c in db.scalars(select(Event.country).where(in_view, Event.country.is_not(None)).distinct()) if len(c) == 2 and c.isalpha())},
    }


def map_events(db: Session, p: Principal) -> dict:
    copy = shared(("map", p.org_id, p.active_role), fingerprint(db, p.org_id, scope(p)), lambda: _read_map(db, p))
    return copy | {"items": _with_scenarios(db, p, copy["items"])}


def _read_map(db: Session, p: Principal) -> dict:
    active = and_(scope(p), or_(IS_ACTIVE, EUROPE_CONTEXT))
    placed = and_(Event.lat.is_not(None), Event.lon.is_not(None), Event.geo_precision.in_(PRECISION))
    rows = list(db.scalars(select(Event).where(active, placed).order_by(desc(LEVEL), desc(SEEN), desc(Event.id)).limit(MAP_LIMIT)).unique())
    total = db.scalar(select(func.count()).select_from(Event).where(active)) or 0
    out = [item | {"point": {"latitude": e.lat, "longitude": e.lon, "precision": PRECISION[e.geo_precision], "name": e.region, "basis": None}}
           for item, e in zip(_items(db, p, rows), rows, strict=True)]
    return {"items": out, "unplacedEvents": total - len(out)}


def status(db: Session, p: Principal) -> dict:
    act_now = db.scalar(select(func.count()).select_from(Event).where(scope(p), IS_ACTIVE, LEVEL == 3)) or 0
    return {"actNowEvents": act_now, "lastIngestAt": iso(last_ingest(db, p)), "pipelinePaused": False, "staleAfterMinutes": STALE_AFTER_MINUTES}


def emergency_alerts(db: Session, p: Principal) -> dict:
    """The P0 alerts of the last 24 hours, for the toast of the live map."""
    rows = db.execute(select(Alert, Event).join(Event, Event.id == Alert.event_id)
                      .where(Alert.org_id == p.org_id, Alert.priority == "P0", Alert.created_at >= utcnow() - timedelta(hours=24), scope(p), IS_ACTIVE)
                      .order_by(desc(Alert.created_at)).limit(10)).unique().all()
    return {"items": [{"alertId": encode("alert", a.id), "createdAt": iso(a.created_at), "eventId": encode("event", e.id), "headline": e.title,
                       "placeName": e.region, "country": e.country, "dataOrigin": origin(e.data_origin)} for a, e in rows]}


# ------------------------------------------------------------------------------------------------ fetched items

_NE = Event.noise_explanation
_RULE = _NE["rule"].astext
_DECISION = _NE["decision"].astext
#: The filter rule that kept or hid the item, as a key (the reasons of intel/quality.py and ml/noise.py).
RULE = case(
    (Event.id.is_(None), None),
    (_RULE.like("synthetic%"), "synthetic_item"), (_RULE.like("off-topic%"), "off_topic"), (_RULE.like("section%"), "section_page"),
    (_DECISION == "noise (marked by a user)", "marked_noise"), (_DECISION == "noise", "model_noise"),
    (_DECISION.like("kept: marked%"), "marked_relevant"), (_DECISION.like("kept: P0%"), "high_priority"), (_DECISION.like("kept: names%"), "tracked_company"),
    (_DECISION == "relevant", "model_relevant"),
    else_=None,
)


def list_articles(db: Session, p: Principal, *, page: int, page_size: int, result: str | None, rule: str | None, language: str | None,
                  source_id: str | None, tier: int | None) -> dict:
    org = SourceDocument.org_id == p.org_id
    where = [org]
    if result == "passed":
        where.append(Event.is_noise.is_(False))
    elif result == "skipped":
        where.append(Event.is_noise.is_(True))
    if rule:
        where.append(RULE == rule)
    if language:
        where.append(func.lower(SourceDocument.language) == language)
    if source_id:
        where.append(SourceDocument.source_id == (decode("source", source_id) or 0))
    if tier:
        where.append(SourceDocument.trust_tier >= 3 if tier == 3 else SourceDocument.trust_tier == tier)
    # The list shows no article text, so the text stays in the database.
    joined = select(SourceDocument, Source, Event.is_noise, RULE.label("rule")).options(defer(SourceDocument.content), defer(SourceDocument.summary)) \
        .join(Source, Source.id == SourceDocument.source_id) \
        .join(Event, Event.id == SourceDocument.event_id, isouter=True).where(*where)
    rows = db.execute(joined.order_by(desc(func.coalesce(SourceDocument.published_at, SourceDocument.retrieved_at)), desc(SourceDocument.id))
                      .limit(page_size).offset((page - 1) * page_size)).unique().all()
    total = db.scalar(select(func.count()).select_from(SourceDocument).join(Event, Event.id == SourceDocument.event_id, isouter=True).where(*where)) or 0
    count_all, live = db.execute(select(func.count(), func.coalesce(func.sum(case((SourceDocument.data_origin == "live", 1), else_=0)), 0).cast(Integer))
                                 .where(org)).one()
    sources = db.execute(select(Source.id, Source.name, Source.trust_tier).where(Source.org_id == p.org_id, Source.id.in_(select(SourceDocument.source_id).where(org)))
                         .order_by(Source.trust_tier, Source.name)).all()
    languages = sorted({v.lower() for v in db.scalars(select(SourceDocument.language).where(org).distinct()) if v and v.isalpha() and len(v) in (2, 3)})
    return {
        "items": [{"id": encode("document", d.id), "title": d.title, "url": web_url(d.url) or "about:blank", "outlet": d.publisher or None, "language": d.language or None,
                   "publishedAt": iso(d.published_at), "fetchedAt": iso(d.retrieved_at), "sourceName": s.name, "sourceKind": SOURCE_KIND.get(s.adapter, "api"),
                   "sourceTier": min(3, max(1, d.trust_tier or 3)), "stage": "pending" if noise is None else "skipped" if noise else "clustered",
                   "prefilterRule": why, "dataOrigin": origin(d.data_origin)} for d, s, noise, why in rows],
        "page": page, "pageSize": page_size, "total": total, "all": count_all, "live": live,
        "options": {"sources": [{"id": encode("source", i), "name": n, "tier": min(3, max(1, t or 3))} for i, n, t in sources], "languages": languages},
    }
