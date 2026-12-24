"""Sources, ingestion runs, demo replay controls, audit log, health and cron."""

from __future__ import annotations

import time
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, HttpUrl
from sqlalchemy import desc, func, select, text
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import audit, get_principal
from ..core.clock import utcnow
from ..core.db import get_db
from ..core.models import AuditLog, Employee, Event, IngestionRun, Organization, Source
from ..core.settings import get_settings
from ..demo.replay import MAX_STAGE, run_replay_stage
from ..ingestion.adapters import PressPageAdapter
from ..ingestion.pipeline import run_source
from .common import iso

router = APIRouter(tags=["admin"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("select 1"))
    s = get_settings()
    return {"ok": True, "env": s.app_env, "llm_provider": "anthropic" if (s.anthropic_api_key and s.llm_provider != "extractive") else "extractive", "notification_mode": s.notification_mode, "time": utcnow().isoformat()}


def _run_dict(r: IngestionRun, s: Source | None = None) -> dict:
    return {"id": r.id, "source_id": r.source_id, "source": s.name if s else None, "started_at": iso(r.started_at), "finished_at": iso(r.finished_at), "status": r.status, "fetched": r.fetched,
            "new_documents": r.new_documents, "duplicates": r.duplicates, "syndicated": r.syndicated, "events_created": r.events_created, "events_updated": r.events_updated, "alerts_created": r.alerts_created,
            "error": r.error, "log": r.log}


def _retrain_noise(db: Session, org_id: int) -> dict:
    """Retrain the organization's noise filter on the latest items and feedback (cheap: well under a second)."""
    from ..intel import quality
    from ..ml import noise

    q = quality.run(db, org_id)  # tidy titles, re-type 'general' items, merge duplicate stories
    m = noise.train(db, org_id)
    if m is None:
        noise.score(db, org_id)  # rule gates (synthetic, off-topic, section pages) still apply without a model
    db.commit()
    return {"quality": {"titles_cleaned": q["titles_cleaned"], "retyped": q["retyped"], "merged": len(q["merged"])}, "trained": m is not None, "hidden": db.scalar(select(func.count()).select_from(Event).where(Event.org_id == org_id, Event.is_noise.is_(True))) or 0}


#: The full pass reads every recent event. In between, each new item is matched, typed and scored on its own when it comes in.
RETRAIN_EVERY = timedelta(hours=12)


def _retrain_due(db: Session, org_id: int) -> bool:
    from ..core.models import MlModel
    from ..ml import noise

    last = db.scalar(select(MlModel.trained_at).where(MlModel.org_id == org_id, MlModel.key == noise.KEY))
    return last is None or utcnow() - last >= RETRAIN_EVERY


@router.get("/sources/reliability")
def sources_reliability(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Reliability grade per source (signal-quality-v1), best first, with the factor-by-factor reason."""
    from ..intel import quality

    rows = sorted(quality.source_reliability(db, p.org_id), key=lambda r: -r["score"])
    return {"version": quality.VERSION, "definition": quality.RELIABILITY_DEFINITION, "sources": rows}


@router.get("/sources")
def sources(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from ..intel import quality

    rel = {r["id"]: r for r in quality.source_reliability(db, p.org_id)}
    out = []
    for s in db.scalars(select(Source).where(Source.org_id == p.org_id).order_by(Source.adapter, Source.name)):
        r = rel.get(s.id, {})
        out.append({"reliability": {"score": r.get("score"), "grade": r.get("grade"), "parts": r.get("parts"), "definition": quality.RELIABILITY_DEFINITION}, "id": s.id, "key": s.key, "name": s.name, "publisher": s.publisher, "category": s.category, "adapter": s.adapter, "url": s.url, "trust_tier": s.trust_tier, "is_active": s.is_active,
                    "last_fetched_at": iso(s.last_fetched_at), "last_success_at": iso(s.last_success_at), "last_error": s.last_error, "consecutive_failures": s.consecutive_failures, "item_count": s.item_count,
                    "terms_note": s.terms_note, "data_origin": s.data_origin})
    return out


class SourceIn(BaseModel):
    name: str
    publisher: str
    category: str = "news"
    url: HttpUrl
    trust_tier: int = 2


@router.post("/sources")
def add_source(body: SourceIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("sources:manage")
    key = "rss-" + "".join(ch if ch.isalnum() else "-" for ch in body.name.lower())[:60]
    s = Source(org_id=p.org_id, key=key, name=body.name, publisher=body.publisher, category=body.category, adapter="rss", url=str(body.url), trust_tier=max(1, min(3, body.trust_tier)),
               terms_note="Added by an administrator; confirm the feed's terms permit automated retrieval.", data_origin="live")
    db.add(s)
    audit(db, p, "source.create", "source", None, url=str(body.url))
    db.commit()
    return {"id": s.id}


@router.post("/sources/{sid}/toggle")
def toggle_source(sid: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("sources:manage")
    s = db.get(Source, sid)
    if not s or s.org_id != p.org_id:
        raise HTTPException(404, "Source not found")
    s.is_active = not s.is_active
    db.commit()
    return {"is_active": s.is_active}


@router.post("/sources/{sid}/run")
def run_one(sid: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("ingestion:run")
    s = db.get(Source, sid)
    if not s or s.org_id != p.org_id:
        raise HTTPException(404, "Source not found")
    r = run_source(db, s, max_stage=MAX_STAGE if s.adapter == "replay" else None)
    audit(db, p, "ingestion.run", "source", s.id, status=r.status)
    db.commit()
    return _run_dict(r, s)


@router.get("/ingestion/runs")
def runs(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    rows = db.execute(select(IngestionRun, Source).join(Source, Source.id == IngestionRun.source_id).where(Source.org_id == p.org_id).order_by(desc(IngestionRun.id)).limit(50)).all()
    return [_run_dict(r, s) for r, s in rows]


@router.get("/demo/state")
def demo_state(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from ..core.models import SourceDocument

    n = db.scalar(select(func.count()).select_from(SourceDocument).where(SourceDocument.org_id == p.org_id, SourceDocument.data_origin == "synthetic")) or 0
    voltaris = db.scalar(select(Event).where(Event.org_id == p.org_id, Event.title.ilike("%Voltaris%")).limit(1))
    stage = 1 if not voltaris else (3 if voltaris.document_count >= 2 else 2)
    return {"stage": stage, "max_stage": MAX_STAGE, "synthetic_documents": n, "key_event_id": voltaris.id if voltaris else None,
            "stages": {1: "Background market activity", 2: "First unverified report: Helion in talks to acquire Voltaris", 3: "Official announcement + syndicated copy (deduplicated, status confirmed)"}}


@router.post("/demo/replay/{stage}")
def demo_replay(stage: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("ingestion:run")
    if stage < 1 or stage > MAX_STAGE:
        raise HTTPException(422, "Unknown stage")
    rs = run_replay_stage(db, p.org_id, stage)
    audit(db, p, "demo.replay", None, None, stage=stage)
    db.commit()
    return {"stage": stage, "runs": [_run_dict(r) for r in rs if r.fetched]}


@router.post("/demo/reset")
def demo_reset(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Rebuild the synthetic demo tenant (stage 1). Destroys all data in this database."""
    p.require("demo:reset")
    if get_settings().app_env == "production" and not get_settings().cron_secret:
        raise HTTPException(403, "Reset disabled in production")
    from ..seed.seed import reset, seed

    reset(db)
    seed(db, replay=True)
    return {"ok": True}


@router.get("/audit")
def audit_log(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("audit:read")
    rows = db.scalars(select(AuditLog).where(AuditLog.org_id == p.org_id).order_by(desc(AuditLog.id)).limit(200)).all()
    names = {e.id: e.name for e in db.scalars(select(Employee))}
    return [{"id": a.id, "actor": names.get(a.actor_id), "action": a.action, "target_type": a.target_type, "target_id": a.target_id, "detail": a.detail, "created_at": iso(a.created_at)} for a in rows]


@router.api_route("/internal/ingest", methods=["GET", "POST"])
def cron_ingest(authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    """Scheduled ingestion of all active live sources (Vercel Cron / external scheduler)."""
    secret = get_settings().cron_secret
    if not secret or authorization != f"Bearer {secret}":
        raise HTTPException(401, "Unauthorized")
    out = []
    for org in db.scalars(select(Organization)):
        for s in db.scalars(select(Source).where(Source.org_id == org.id, Source.adapter.in_(("rss", "gdelt", "press_page", "ted")), Source.is_active.is_(True))):
            r = run_source(db, s)
            out.append({"source": s.key, "status": r.status, "new": r.new_documents})
        _retrain_noise(db, org.id)
    from ..market.service import ingest as market_ingest

    m = market_ingest(db)
    from ..market import outages as outage_service

    o = outage_service.ingest(db) if get_settings().entsoe_api_token else None
    from ..market import feeds

    feed_runs = [{"feed": f.key, "status": feeds.run(db, f).status} for f in feeds.FEEDS if f.configured()]
    return {"runs": out, "market": {"status": m.status, "points": m.points, "error": m.error},
            "outages": {"status": o.status, "outages": o.points, "error": o.error} if o else {"status": "not_configured"}, "feeds": feed_runs}


@router.get("/internal/bootstrap")
def bootstrap():
    """First-run setup for a fresh database: apply migrations, then seed the synthetic demo tenant.

    Safe to call repeatedly: migrations are idempotent and seeding only happens when no organization
    exists yet, so it can never overwrite data. On an existing tenant it only adds missing public reference
    companies, GDELT sources and strategy-brief relationships (``sync_reference``). Resetting an existing tenant stays behind `demo:reset`.
    """
    from ..core.db import get_sessionmaker
    from ..core.migrate import upgrade_to_head
    from ..seed.seed import seed, sync_reference

    upgrade_to_head()
    with get_sessionmaker()() as db:
        if db.scalar(select(Organization.id).limit(1)) is not None:
            stats = sync_reference(db)
            db.commit()
            noise_stats = {org_id: _retrain_noise(db, org_id) for org_id in db.scalars(select(Organization.id))}
            return {"migrated": True, "seeded": False, "reference_sync": stats, "noise_filter": noise_stats, "detail": "Tenant already exists; only public reference data was synced."}
        seed(db, replay=True)
    return {"migrated": True, "seeded": True}


REFRESH_BUDGET_SECONDS = 38


def _elia_catalog(db: Session, fluvius: bool = False) -> dict:
    """Record an Opendatasoft catalog (ids, fields, licence, samples) at most once a day: Elia, or Fluvius."""
    from ..core.models import MarketIngestRun
    from ..market import elia

    source = elia.FLUVIUS_SOURCE if fluvius else elia.SOURCE
    last = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == source, MarketIngestRun.status == "success").order_by(desc(MarketIngestRun.id)).limit(1)).first()
    if last and last.started_at and utcnow() - last.started_at < timedelta(hours=24):
        return {"status": "fresh", "datasets": len(last.detail or [])}
    run = MarketIngestRun(source=source)
    try:
        run.detail = elia.fetch_catalog(12, elia.FLUVIUS_URL, elia.FLUVIUS_INTEREST) if fluvius else elia.fetch_catalog()
        run.status, run.points = "success", len(run.detail)
    except Exception as e:
        run.status, run.error, run.detail = "failed", f"{type(e).__name__}: {e}"[:300], []
    run.finished_at = utcnow()
    db.add(run)
    db.commit()
    return {"status": run.status, "datasets": run.points, "error": run.error}


@router.get("/internal/data-centres")
def refresh_data_centres(db: Session = Depends(get_db)):
    """Take the weekly OpenStreetMap data-centre snapshot on its own, with the whole function time for Overpass.

    No credentials, like /internal/refresh: it does nothing while the last snapshot is fresh.
    """
    from ..reference import data_centres

    if not data_centres.due(db):
        last = data_centres.last_run(db)
        return {"refreshed": False, "detail": "Snapshot is fresh; it refreshes weekly.", "status": last.status if last else None, "points": last.points if last else 0}
    r = data_centres.refresh(db)
    return {"refreshed": True, "status": r.status, "points": r.points, "error": r.error}


@router.get("/internal/berlin-assemblies")
def refresh_berlin_assemblies(db: Session = Depends(get_db)):
    """Snapshot the Berlin police assembly list (every 6 h; does nothing while fresh). No credentials, like /internal/refresh."""
    from ..risk import demo_forecast

    if not demo_forecast.berlin_due(db) and not demo_forecast.dresden_due(db):
        return {"refreshed": False, "detail": "Snapshots are fresh; they refresh every 6 hours."}
    out: dict = {"refreshed": True}
    if demo_forecast.berlin_due(db):
        r = demo_forecast.refresh_berlin(db)
        out |= {"status": r.status, "rows": r.points, "error": r.error}
    if demo_forecast.dresden_due(db):
        d = demo_forecast.refresh_dresden(db)
        out["dresden"] = {"status": d.status, "rows": d.points, "error": d.error}
    return out


@router.get("/internal/bot-run")
def bot_run(db: Session = Depends(get_db)):
    """Alert bot: send what is due (daily brief from 06:00 UTC, new attention items) to subscribed analysts. No credentials, like
    /internal/refresh: it only sends what is due, to people who subscribed themselves, and never twice."""
    from ..alerts import brief_bot

    return {"orgs": [brief_bot.run(db, org.id) for org in db.scalars(select(Organization))]}


@router.get("/internal/refresh")
def public_refresh(db: Session = Depends(get_db)):
    """Refresh public data (market series, live news sources) without credentials, each on its own interval (market every 25 min, feeds as often as their sources publish).

    Takes no parameters and only fetches configured public sources that are due, so the worst an
    anonymous caller can do is bring a due refresh forward. The authenticated cron does the same daily.
    """
    from ..core.models import MarketIngestRun
    from ..market.service import ingest as market_ingest

    started = time.monotonic()
    now = utcnow()
    last = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == "energy-charts").order_by(desc(MarketIngestRun.id)).limit(1)).first()
    market_due = not (last and last.started_at and now - last.started_at < timedelta(minutes=25))
    m = market_ingest(db) if market_due else None
    elia = _elia_catalog(db) if market_due and time.monotonic() - started < 15 else None
    fluvius = _elia_catalog(db, fluvius=True) if time.monotonic() - started < 15 else None
    from ..market import outages as outage_service

    # Outages every 3 hours, only with a token, and only if the market step left room in the 60 s limit.
    outage_run = outage_service.ingest(db) if outage_service.due(db) and time.monotonic() - started < 25 else None
    outage_out = {"status": outage_run.status, "outages": outage_run.points, "error": outage_run.error} if outage_run else None
    from ..market import feeds

    # Weather, congestion and gas feeds, each on its own interval, while the budget allows.
    feed_out = feeds.refresh_due(db, started + 30)
    from ..reference import data_centres

    # Data centres from OpenStreetMap: one weekly snapshot, one Overpass instance, only when the steps above left room.
    dc_run = data_centres.refresh(db, fetcher=lambda: data_centres.fetch(budget=20)) \
        if data_centres.due(db) and time.monotonic() - started < 10 else None
    if dc_run:
        feed_out = [*feed_out, {"feed": data_centres.SOURCE, "status": dc_run.status, "points": dc_run.points, "error": dc_run.error}]
    from ..risk import demo_forecast

    # Berlin police assembly list for the 7-day demonstration forecast: a snapshot every 6 hours, each one kept.
    if demo_forecast.berlin_due(db) and time.monotonic() - started < 15:
        br = demo_forecast.refresh_berlin(db)
        feed_out = [*feed_out, {"feed": demo_forecast.BERLIN_SOURCE, "status": br.status, "points": br.points, "error": br.error}]
    if demo_forecast.dresden_due(db) and time.monotonic() - started < 15:
        dr = demo_forecast.refresh_dresden(db)
        feed_out = [*feed_out, {"feed": demo_forecast.DRESDEN_SOURCE, "status": dr.status, "points": dr.points, "error": dr.error}]
    out: list[dict] = []
    noise_stats: dict = {}
    for org in db.scalars(select(Organization)):
        # Only sources due by their own interval, least recently fetched first (repeatedly failing ones last), within a
        # time budget: the function stops at 60 s, so sources that do not fit run first on the next call.
        pending = [s for s in db.scalars(select(Source).where(Source.org_id == org.id, Source.adapter.in_(("rss", "gdelt", "press_page", "ted")), Source.is_active.is_(True))
                                         .order_by(Source.consecutive_failures > 2, Source.last_fetched_at.asc().nulls_first(), Source.id))
                   if not s.last_fetched_at or now - s.last_fetched_at >= timedelta(minutes=max(55, (s.fetch_interval_minutes or 60) - 5))]
        # GDELT rate-limits shared cloud IPs: at most one GDELT query per refresh, so the queries rotate across calls.
        gdelt = [s for s in pending if s.adapter == "gdelt"]
        pending = [s for s in pending if s.adapter != "gdelt"] + gdelt[:1]
        # Slow newsrooms (longer timeout) go first, while the 60 s function limit still leaves room for them.
        def is_slow(s: Source) -> bool:
            return s.adapter == "press_page" and urlparse(s.url or "").netloc in PressPageAdapter.SLOW_PAGES

        pending.sort(key=lambda s: not is_slow(s))
        for s in pending:
            if time.monotonic() - started > (15 if is_slow(s) else REFRESH_BUDGET_SECONDS):
                out.append({"source": s.key, "status": "deferred", "detail": "Did not fit this refresh; runs first next time."})
                continue
            r = run_source(db, s)
            out.append({"source": s.key, "status": r.status, "fetched": r.fetched, "new": r.new_documents, "events_created": r.events_created, "error": r.error})
        if any(o.get("new") or o.get("events_created") for o in out) and _retrain_due(db, org.id):
            noise_stats = _retrain_noise(db, org.id)
    from ..alerts import brief_bot

    # Alert bot: daily brief and new attention items to subscribed analysts only (idempotent; sandboxed unless live).
    bot_out = [brief_bot.run(db, org.id) for org in db.scalars(select(Organization))] if time.monotonic() - started < 50 else None
    from ..market import validation

    # Cross-source, freshness, range and duplicate checks on what is now stored (cheap SQL, every refresh that changed data).
    checked = validation.run(db) if (market_due or outage_run or feed_out) else None
    if not market_due and not out and not outage_run and not feed_out:
        return {"refreshed": False, "detail": "Everything is fresh; each source refreshes on its own interval.", "last_run": {"status": last.status, "points": last.points, "started_at": iso(last.started_at)}}
    return {"refreshed": True, "validation": (checked.detail or [{}])[0].get("summary") if checked else None, "elia_catalog": elia, "fluvius_catalog": fluvius, "noise_filter": noise_stats, "bot": bot_out, "outages": outage_out, "feeds": feed_out,
            "market": {"status": m.status, "points": m.points, "detail": m.detail} if m else {"status": "fresh"}, "sources": out}
