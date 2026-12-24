"""Ingestion workflow: fetch -> normalise -> dedupe -> link -> classify -> extract claims ->
cluster into events -> score evidence/relevance -> store -> evaluate alerts.

Documents (articles) and events (what happened) are separate: many documents can
support one event, and syndicated copies never count as independent evidence.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import httpx
from sqlalchemy import BigInteger, String, bindparam, case, column, func, literal, select, values
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session, load_only

from ..alerts.engine import evaluate_event_alerts
from ..core.clock import utcnow
from ..core.models import (
    Claim,
    Event,
    EventCompany,
    EventImpact,
    IngestionRun,
    KnowledgeEntry,
    Meeting,
    Project,
    ProjectCompany,
    Source,
    SourceDocument,
)
from ..core.settings import get_settings
from ..intel import classify as C
from ..intel import geo, implications, scoring
from ..intel.entities import EntityLinker
from ..intel.text import canonical_url, content_hash, minhash, token_jaccard, words
from .adapters import FetchError, GdeltAdapter, NotConnectedAdapter, PressPageAdapter, RawItem, RedditAdapter, ReplayAdapter, RssAdapter, TedAdapter, XAdapter

SYNDICATION_THRESHOLD = 0.55  # MinHash similarity above which a document is a copy/rewrite
EVENT_MATCH_THRESHOLD = 0.55
MIN_HEADLINE_OVERLAP = 0.2
EVENT_WINDOW_DAYS = 10
# Regulators and EU bodies appear in many unrelated stories; sharing them is not evidence of the same event.
GENERIC_COMPANY_TYPES = {"regulator", "eu_body"}


#: Consecutive timeouts after which a press-page source is switched off.
AUTO_OFF_AFTER = 4


def adapter_for(source: Source, max_stage: int | None = None):
    if source.adapter == "rss":
        return RssAdapter(source.url or "")
    if source.adapter == "gdelt":
        return GdeltAdapter(source.url or "")
    if source.adapter == "press_page":
        return PressPageAdapter(source.url or "")
    if source.adapter == "ted":
        return TedAdapter(source.url or "")
    if source.adapter == "reddit":
        return RedditAdapter(source.url or "")
    if source.adapter == "x_api":
        return XAdapter(source.url or "")
    if source.adapter == "not_connected":
        return NotConnectedAdapter(source.terms_note or "licence needed")
    if source.adapter == "replay":
        return ReplayAdapter(source.url or "", max_stage=max_stage, source_key=source.key)
    raise ValueError(f"Unknown adapter {source.adapter}")


def run_source(db: Session, source: Source, *, max_stage: int | None = None, items: list[RawItem] | None = None) -> IngestionRun:
    run = IngestionRun(source_id=source.id, log=[])
    db.add(run)
    db.flush()
    source.last_fetched_at = utcnow()
    log: list = []
    try:
        fetched = items if items is not None else adapter_for(source, max_stage).fetch(log)
    except (FetchError, OSError, ValueError, httpx.HTTPError) as e:  # a source failing must never fail the whole refresh
        run.status = "failed"
        run.error = str(e)[:2000]
        run.finished_at = utcnow()
        run.log = log
        source.last_error = run.error
        source.consecutive_failures += 1
        # A newsroom page that keeps timing out is switched off (and says why) rather than retried every hour.
        if source.adapter == "press_page" and source.consecutive_failures >= AUTO_OFF_AFTER and any(w in run.error.lower() for w in ("timeout", "timed out")):
            source.is_active = False
            source.terms_note = (source.terms_note or "") + f" Switched off automatically after {source.consecutive_failures} timeouts in a row; re-enable to retry."
        db.commit()
        return run
    run.fetched = len(fetched)
    touched: dict[int, Event] = {}
    for item in fetched:
        try:
            with db.begin_nested():
                outcome, ev = ingest_item(db, source, item)
        except Exception as e:  # one bad item must not sink the run
            log.append({"item": item.url, "error": f"{type(e).__name__}: {e}"[:300]})
            continue
        if outcome == "duplicate":
            run.duplicates += 1
            continue
        run.new_documents += 1
        if outcome == "syndicated":
            run.syndicated += 1
        if ev is not None:
            if outcome == "created":
                run.events_created += 1
            else:
                run.events_updated += 1
            touched[ev.id] = ev
    if touched:
        from ..ml import noise

        noise.score(db, source.org_id, list(touched.values()))
    for ev in touched.values():
        run.alerts_created += evaluate_event_alerts(db, ev)
    run.status = "success" if not any("error" in entry for entry in log) else "partial"
    run.finished_at = utcnow()
    run.log = log
    source.last_success_at = utcnow()
    source.last_error = None
    source.consecutive_failures = 0
    source.item_count = db.scalar(select(func.count()).select_from(SourceDocument).where(SourceDocument.source_id == source.id)) or 0
    db.commit()
    return run


def ingest_item(db: Session, source: Source, item: RawItem) -> tuple[str, Event | None]:
    org_id = source.org_id
    body = item.content or item.summary
    h = content_hash(item.title, body)
    canon = canonical_url(item.url)
    exists = db.scalar(select(SourceDocument.id).where(SourceDocument.org_id == org_id, (SourceDocument.content_hash == h) | (SourceDocument.canonical_url == canon)))
    if exists:
        return "duplicate", None

    sig = minhash(f"{item.title} {body}")
    publisher = item.publisher or source.publisher
    published = item.published_at or utcnow()
    origin = _nearest_document(db, org_id, sig, published)
    best_sim = origin.similarity if origin else 0.0
    syndicated = origin is not None and best_sim >= SYNDICATION_THRESHOLD

    text = f"{item.title}. {item.summary} {body}"
    event_type, _hits = C.classify(f"{item.title}. {item.summary} {body[:3000]}")
    linker = EntityLinker(db, org_id)
    linked = linker.link(text, event_type)
    techs = C.technologies(text)
    loc = geo.locate(f"{item.title}. {body[:3000]}", fallback_country=next((lc.company.hq_country for lc in linked if lc.role in ("subject", "acquirer", "target")), None))

    doc = SourceDocument(
        org_id=org_id,
        source_id=source.id,
        url=item.url,
        canonical_url=canon,
        title=item.title[:600],
        summary=item.summary[:4000],
        content=body[:50000],
        publisher=publisher,
        author=item.author,
        language=item.language,
        published_at=published,
        detected_at=utcnow(),
        retrieved_at=utcnow(),
        content_hash=h,
        shingles=sig,
        origin_document_id=origin.id if syndicated else None,
        similarity_to_origin=round(best_sim, 3) if syndicated else None,
        is_independent=not syndicated,
        trust_tier=source.trust_tier,
        category=source.category,
        data_origin=item.data_origin,
    )
    db.add(doc)
    db.flush()
    if syndicated:
        orig = db.get(SourceDocument, origin.id)
        # The more authoritative (or earlier) copy is the origin; flip if the newcomer is it.
        if orig and (source.trust_tier < orig.trust_tier or (source.trust_tier == orig.trust_tier and published < (orig.published_at or published))):
            orig.is_independent, orig.origin_document_id, orig.similarity_to_origin = False, doc.id, round(best_sim, 3)
            doc.is_independent, doc.origin_document_id, doc.similarity_to_origin = True, None, None

    event = db.get(Event, origin.event_id) if syndicated and origin.event_id else None
    if event is None:
        event = _match_event(db, org_id, event_type, [lc.company.id for lc in linked if lc.role != "mentioned"] or [lc.company.id for lc in linked[:2]], item.title, published, loc.get("country"))
    created = event is None
    if created:
        event = Event(
            org_id=org_id,
            title=item.title[:400],
            summary=(item.summary or body)[:700],
            event_type=event_type,
            country=loc["country"],
            region=loc["region"],
            lat=loc["lat"],
            lon=loc["lon"],
            geo_precision=loc["geo_precision"],
            technologies=techs,
            topics=[event_type, *techs],
            occurred_at=published,
            first_published_at=published,
            first_detected_at=utcnow(),
            data_origin=item.data_origin,
        )
        db.add(event)
        db.flush()
    else:
        # Prefer the more precise location and the most authoritative headline.
        rank = {"point": 4, "city": 3, "country": 2, "region": 1, "none": 0}
        if rank.get(loc["geo_precision"], 0) > rank.get(event.geo_precision, 0):
            event.country, event.region, event.lat, event.lon, event.geo_precision = loc["country"], loc["region"], loc["lat"], loc["lon"], loc["geo_precision"]
        event.technologies = sorted(set(event.technologies or []) | set(techs))
        if source.trust_tier == 1 and not syndicated:
            event.title = item.title[:400]
            event.summary = (item.summary or body)[:700]
        if event.first_published_at is None or published < event.first_published_at:
            event.first_published_at = published
    doc.event_id = event.id

    existing = {ec.company_id: ec for ec in db.scalars(select(EventCompany).where(EventCompany.event_id == event.id))}
    for lc in linked:
        if lc.company.id in existing:
            if existing[lc.company.id].role == "mentioned" and lc.role != "mentioned":
                existing[lc.company.id].role = lc.role
        else:
            db.add(EventCompany(event_id=event.id, company_id=lc.company.id, role=lc.role))
    names_to_ids = {}
    for lc in linked:
        names_to_ids[lc.company.name] = lc.company.id
        for a in lc.company.aliases or []:
            names_to_ids[a] = lc.company.id
    for cl in C.extract_claims(text, event.event_type, list(names_to_ids)):
        db.add(Claim(event_id=event.id, document_id=doc.id, text=cl.text, claim_type=cl.claim_type, polarity=cl.polarity,
                     subject_company_id=names_to_ids.get(cl.company_names[0]) if cl.company_names else None, quantity=cl.quantity, unit=cl.unit))
    amt, cap = C.amount_m_eur(text), C.capacity_mw(text)
    if amt and (event.amount_m_eur is None or (source.trust_tier == 1 and not syndicated)):
        event.amount_m_eur = amt
    if cap and (event.capacity_mw is None or (source.trust_tier == 1 and not syndicated)):
        event.capacity_mw = cap
    if event.event_type == "regulatory":
        event.legal_stage = C.legal_stage(text) or event.legal_stage
        dl = C.deadline_text(text)
        if dl:
            try:
                event.deadline = datetime.strptime(dl, "%d %B %Y").date()
            except ValueError:
                pass
    db.flush()
    recompute_event(db, event)
    return ("syndicated" if syndicated else ("created" if created else "updated")), event


def _nearest_document(db: Session, org_id: int, sig: list[int], published: datetime):
    """The recent document with the most similar MinHash signature (as intel/text.py::minhash_similarity), or None.

    The database compares the signatures: sending them all here for every new item used most of its monthly transfer."""
    recent = (select(SourceDocument.id, SourceDocument.event_id, SourceDocument.published_at, SourceDocument.shingles)
              .where(SourceDocument.org_id == org_id, SourceDocument.published_at >= published - timedelta(days=30))
              .order_by(SourceDocument.published_at, SourceDocument.id).limit(1000).subquery())
    pair = func.unnest(recent.c.shingles, bindparam("sig", sig, ARRAY(BigInteger))).table_valued(column("a", BigInteger), column("b", BigInteger)).render_derived()
    equal = select(func.count()).select_from(pair).where(pair.c.a == pair.c.b).scalar_subquery()
    similarity = case((func.cardinality(recent.c.shingles) == len(sig), equal * 1.0 / len(sig)), else_=0.0)
    best = select(recent.c.id, recent.c.event_id, recent.c.published_at, similarity.label("similarity")).subquery()
    row = db.execute(select(best).where(best.c.similarity > 0).order_by(best.c.similarity.desc(), best.c.published_at, best.c.id).limit(1)).first()
    return row and SimpleNamespace(id=row.id, event_id=row.event_id, similarity=float(row.similarity))


def _match_event(db: Session, org_id: int, event_type: str, company_ids: list[int], title: str, published: datetime, country: str | None) -> Event | None:
    # The database drops the headlines that share too few words (less than MIN_HEADLINE_OVERLAP is never a match), and only
    # then sends the rest, with the columns that the score needs.
    title_words = sorted(words(title))
    if not title_words:
        return None
    word = values(column("word", String), name="title_words").data([(w,) for w in title_words])
    shared_words = select(func.count()).select_from(word).where(func.strpos(func.lower(Event.title), word.c.word) > 0).correlate(Event).scalar_subquery()
    candidates = db.scalars(
        select(Event).options(load_only(Event.title, Event.event_type, Event.country)).where(
            Event.org_id == org_id,
            shared_words >= literal(MIN_HEADLINE_OVERLAP * len(title_words) - 1e-9),
            Event.status != "superseded",
            Event.first_published_at >= published - timedelta(days=EVENT_WINDOW_DAYS),
            Event.first_published_at <= published + timedelta(days=EVENT_WINDOW_DAYS),
        ).order_by(Event.id)
    ).all()
    best, best_score = None, 0.0
    for ev in candidates:
        jac = token_jaccard(ev.title, title)
        if jac < MIN_HEADLINE_OVERLAP:
            continue  # different headlines about the same company are usually different events
        ev_companies = {ec.company_id for ec in ev.companies if ec.role != "mentioned" and ec.company.company_type not in GENERIC_COMPANY_TYPES} or {
            ec.company_id for ec in ev.companies if ec.company.company_type not in GENERIC_COMPANY_TYPES}
        shared = bool(ev_companies & set(company_ids))
        score = 0.0
        score += 0.3 if ev.event_type == event_type else 0.0
        score += 0.35 if shared else 0.0
        score += 0.5 * jac
        score += 0.05 if country and ev.country == country else 0.0
        if score > best_score:
            best, best_score = ev, score
    return best if best_score >= EVENT_MATCH_THRESHOLD else None


def recompute_event(db: Session, event: Event) -> None:
    """Re-derive evidence status and all scores from the stored documents and claims."""
    s = get_settings()
    docs = db.scalars(select(SourceDocument).where(SourceDocument.event_id == event.id).options(
        load_only(SourceDocument.publisher, SourceDocument.trust_tier, SourceDocument.category, SourceDocument.is_independent))).all()
    ecs = db.scalars(select(EventCompany).where(EventCompany.event_id == event.id)).all()
    company_names = {ec.company.name.lower() for ec in ecs} | {a.lower() for ec in ecs for a in (ec.company.aliases or [])}
    ev_docs = [
        scoring.EvidenceDoc(
            publisher=d.publisher,
            trust_tier=d.trust_tier,
            category=d.category,
            is_independent=d.is_independent,
            publisher_is_subject=any(n and n in d.publisher.lower() for n in company_names),
        )
        for d in docs
    ]
    pols = [c.polarity for c in db.scalars(select(Claim).where(Claim.event_id == event.id))]
    status, conf, n_ind, ev_expl = scoring.evidence(ev_docs, pols, superseded=event.superseded_by_id is not None)
    event.status, event.confidence, event.independent_source_count = status, conf, n_ind
    event.document_count = len(docs)

    # Exposure: suppliers/partners on organization projects, or explicit impacts.
    company_ids = [ec.company_id for ec in ecs]
    pcs = db.execute(
        select(ProjectCompany, Project).join(Project, Project.id == ProjectCompany.project_id).where(ProjectCompany.company_id.in_(company_ids or [-1]), Project.org_id == event.org_id)
    ).all()
    existing_impacts = {(i.project_id, i.asset_id) for i in db.scalars(select(EventImpact).where(EventImpact.event_id == event.id))}
    exposed_projects, supplier_of = [], []
    for pc, proj in pcs:
        exposed_projects.append(f"{proj.code} {proj.name}")
        if pc.relation == "supplier":
            supplier_of.append(f"{proj.code} ({pc.scope or 'equipment'})")
        if (proj.id, None) not in existing_impacts and event.event_type in ("supply_disruption", "acquisition", "grid_incident", "capital_markets", "contract_award", "partnership"):
            db.add(EventImpact(event_id=event.id, project_id=proj.id, impact=f"{pc.relation} on {proj.code}: {pc.scope}", basis=f"{pc.relation} relationship recorded for {proj.code}"))
            existing_impacts.add((proj.id, None))
    affects = bool(existing_impacts) and event.event_type not in ("leadership", "general", "technology", "project_milestone")

    sev, sev_expl = scoring.severity(event.event_type, event.amount_m_eur, event.capacity_mw, affects, event.legal_stage)
    has_internal = bool(company_ids) and bool(
        db.scalar(select(func.count()).select_from(KnowledgeEntry).where(KnowledgeEntry.company_id.in_(company_ids))) or
        db.scalar(select(func.count()).select_from(Meeting).where(Meeting.company_id.in_(company_ids)))
    )
    # Every grid operator is a peer (scoring-v4): news about one operator does not weigh more than news about another.
    rels = [ec.company.org_relationship for ec in ecs if ec.company.company_type != "tso" and ec.company.org_relationship and ec.company.org_relationship != "none"]
    if any(ec.company.company_type == "tso" for ec in ecs):
        rels.append("peer")
    loc_countries = [event.country] if event.country else []
    rel, rel_expl = scoring.relevance(
        event_type=event.event_type, countries=loc_countries, region=event.region, company_relationships=rels,
        has_internal_knowledge=has_internal, affects_org_asset=affects, techs=event.technologies or [],
        home=s.home_country_set, neighbours=s.neighbour_country_set,
    )
    days = (event.deadline - utcnow().date()).days if isinstance(event.deadline, date) else None
    urg = scoring.urgency(event.event_type, sev, affects, days)
    prio, prio_reason = scoring.priority(sev, rel, urg)
    event.severity, event.relevance, event.urgency, event.priority = sev, rel, urg, prio
    event.scoring = {
        "version": "scoring-v4",
        "severity": sev_expl,
        "evidence": ev_expl,
        "relevance": rel_expl,
        "urgency": {"value": urg, "reason": f"days_to_deadline={days}, exposure={affects}"},
        "priority": {"value": prio, "reason": prio_reason},
    }
    companies_payload = [{"id": ec.company_id, "name": ec.company.name, "role": ec.role} for ec in ecs]
    event.implications = implications.build(
        event.event_type, companies=companies_payload, techs=event.technologies or [], countries=loc_countries, status=status,
        exposed_projects=exposed_projects, supplier_of=supplier_of, amount_m_eur=event.amount_m_eur, capacity_mw=event.capacity_mw, legal_stage=event.legal_stage,
    )
    event.last_updated_at = utcnow()
    db.flush()
