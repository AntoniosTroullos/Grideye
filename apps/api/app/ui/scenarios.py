"""Scenario Builder of the web app: drafts, runs, line flows, market model and PDF reports of the vendored engine.

The engine (``engine/``) is stateless. This module gives it the GRIDEYE data (the event, the stored load, the tracked
projects) and stores each answer in ``engine_runs``, private to its author. Every number comes from the engine: model
output, never a measurement. The drafts are rules (``scenario-drafter-v1``), not a language model.
"""

from __future__ import annotations

import base64
import re
from datetime import timedelta
from functools import lru_cache
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import and_, cast, desc, func, or_, select
from sqlalchemy.dialects.postgresql import JSONPATH
from sqlalchemy.orm import Session, defer

from engine.grid.network import network
from engine.grid.places import resolve_place
from engine.report import api as report_api
from engine.scenario import api as scenario_api
from engine.scenario import flows, run, zonal
from engine.scenario.context import EventContext, GridContext, TrackedProject
from engine.version import ENGINE_VERSION

from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import EngineRun, Event, MarketObservation
from ..intel import geo
from ..reference.grid_projects import PROJECTS
from .events import KIND_OF_TYPE, PRECISION, _sources, categories, get_event, iso
from .ids import encode

RUN, ZONAL, FLOWS, REPORT = "scenario_run", "grid_zonal", "scenario_flows", "report"
DRAFT_LIMIT = 3
MAP_RUN_LIMIT = 60
LOAD_MAX_AGE_HOURS = 24
NO_MARKET_MODEL = ("The market model (PyPSA) is not installed on this server, so a price or policy shock has no result here. "
                   "The other scenario types work.")


class Rejected(ValueError):
    """The engine did not accept the scenario. The message is for the person."""


def _text(e: Exception) -> str:
    if isinstance(e, ValidationError):
        parts = []
        for err in e.errors()[:3]:
            field = ".".join(str(x) for x in err["loc"])
            parts.append(f"{field}: {err['msg']}" if field else err["msg"])
        return "; ".join(parts)
    return str(e)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ImportError as e:
        if (e.name or "").split(".")[0] in ("pypsa", "pandas", "highspy", "xarray", "linopy"):
            raise Rejected(NO_MARKET_MODEL) from e
        raise
    except ValueError as e:  # a ValidationError is a ValueError too
        raise Rejected(_text(e)) from e


# ----------------------------------------------------------------------------------------------- inputs


def projects() -> list[TrackedProject]:
    return [TrackedProject(key=x["key"], name=x["name"], kind=x["kind"], terms=x["terms"], lat=x["lat"], lon=x["lon"]) for x in PROJECTS]


def event_context(e: Event) -> tuple[EventContext, dict]:
    """The event as the engine needs it, and the note for the page. Only a point at the place itself is sent."""
    has_point = e.lat is not None and e.lon is not None and e.geo_precision in PRECISION
    precise = has_point and e.geo_precision in ("point", "city")
    context = EventContext(
        id=encode("event", e.id), title=e.title[:300], summary=(e.summary or "")[:2000], kind=KIND_OF_TYPE.get(e.event_type, "background"),
        categories=categories(e), evidence_status=e.status if e.status in ("confirmed", "corroborated", "disputed") else "unverified",
        legal_stage=e.legal_stage if e.legal_stage in ("draft_proposal", "consultation", "adopted", "in_force") else None,
        lat=e.lat if precise else None, lon=e.lon if precise else None, location_precision=PRECISION.get(e.geo_precision, "unknown"))
    return context, {"id": encode("event", e.id), "heading": e.title, "point": "sent" if precise else "not_precise" if has_point else "none"}


def grid_context(db: Session) -> tuple[GridContext, list[str], str | None]:
    """The newest stored load of each country (at most 24 h old) and the average Belgian load."""
    live: dict[str, float] = {}
    oldest = None
    now = utcnow()
    for cc in ("BE", "DE", "FR", "NL"):
        row = db.execute(select(MarketObservation.value, MarketObservation.observed_at)
                         .where(MarketObservation.series_key == f"{cc.lower()}.load", MarketObservation.observed_at <= now)
                         .order_by(desc(MarketObservation.observed_at)).limit(1)).first()
        if row and row.value > 0 and now - row.observed_at <= timedelta(hours=LOAD_MAX_AGE_HOURS):
            live[cc] = round(float(row.value))
            oldest = min(oldest, row.observed_at) if oldest else row.observed_at
    average = db.scalar(select(func.avg(MarketObservation.value)).where(MarketObservation.series_key == "be.load"))
    grid = GridContext(live_load_mw=live, be_average_load_mw=float(average) if average and average > 0 else None)
    return grid, sorted(live), iso(oldest)


# ------------------------------------------------------------------------------------- drafts and checks


#: The map covers all of Europe (europe-v1), the load flow does not: say so, and do not only say that there is no scenario.
OUTSIDE_MODEL = ("{place} is outside the grid model, so there is no load flow for it. The model has Belgium, Germany, the Netherlands, Luxembourg, France, Switzerland, "
                 "Austria, Czechia, western Poland and western Denmark. Name an asset or a place in one of these countries.")


@lru_cache(maxsize=1)
def _model_countries() -> frozenset[str]:
    """The countries that have a substation in the synchronous model of the engine."""
    net = network()
    return frozenset(c for b in net.bus_ids if (c := net.buses[b]["country"]))


def draft(db: Session, p: Principal, text: str | None, event_id: str | None) -> dict | None:
    """Rule drafts for a request, an event, or both. None: no such event."""
    text = _digits(text or "")
    context, note, context_country = None, None, None
    if event_id:
        e = get_event(db, p, event_id)
        if e is None:
            return None
        context, note = event_context(e)
        context_country = e.country
    answer = _call(lambda: scenario_api.draft(scenario_api.ScenarioDraftRequest(text=text or None, event=context, projects=projects(), limit=DRAFT_LIMIT)))
    if not answer.proposals and context is None:
        answer = _draft_at_place(text) or answer
    if not answer.proposals:
        country = context_country if event_id else geo.locate(text)["country"]
        if country in geo.EUROPE - _model_countries():
            answer = answer.model_copy(update={"note": OUTSIDE_MODEL.format(place=geo.COUNTRIES[country][0])})
    return {"inputs": {"event": note, "loadCountries": []}, "draft": answer.model_dump(mode="json"), "drafter": {"by": "rules", "note": None}}


_NUMBERS = {w: str(n) for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)} | {"a": "1", "an": "1"}
_DURATION_WORDS = re.compile(rf"\b({'|'.join(_NUMBERS)})(?=[\s-](?:hour|day|week|month|year))", re.IGNORECASE)
_COORDINATES = re.compile(r"(\d{1,2}(?:\.\d+)?)°\s?N,?\s(\d{1,3}(?:\.\d+)?)°\s?([EW])")
_WORDS = re.compile(r"[A-ZÀ-Ý][\w'\-À-ÿ]+(?:\s[A-ZÀ-Ý][\w'\-À-ÿ]+){0,2}")


def _digits(text: str) -> str:
    """"three days" as "3 days": the rules of the engine read a duration only with digits, and else take their default."""
    return _DURATION_WORDS.sub(lambda m: _NUMBERS[m[1].lower()], text)


def _named_place(text: str) -> tuple[float, float] | None:
    """The place that a request names: coordinates ("51.22° N, 4.40° E"), else a city or a substation that the engine knows."""
    if at := _COORDINATES.search(text):
        lat, lon = float(at[1]), float(at[2]) * (-1 if at[3] == "W" else 1)
        return (lat, lon) if lat <= 90 and abs(lon) <= 180 else None
    for words in _WORDS.findall(text):
        parts = words.split()
        for i in range(len(parts)):
            for k in range(len(parts), i, -1):
                name = " ".join(parts[i:k])
                hit = resolve_place(name)
                # The engine also finds a part of a word: here only a whole word of the name counts.
                if hit and re.search(rf"\b{re.escape(name)}\b", hit.name, re.IGNORECASE):
                    return hit.lat, hit.lon
    return None


def _draft_at_place(text: str):
    """Drafts for "storm near Antwerp": no asset in the text, but a place. The engine finds the assets near it, as for an
    event at that place. The drafts are what-ifs: a place near an asset does not mean that the asset is affected."""
    at = _named_place(text)
    if at is None:
        return None
    context = EventContext(id="place", title=re.split(r"[:.?!]\s|[:.?!]$", text)[0][:120], summary="", kind="background", categories=[], evidence_status="unverified",
                           lat=at[0], lon=at[1], location_precision="city")
    answer = _call(lambda: scenario_api.draft(scenario_api.ScenarioDraftRequest(text=text, event=context, projects=projects(), limit=DRAFT_LIMIT)))
    if not answer.proposals:
        return None
    # The place is not a stored event, so the scenario must not name one.
    specs = [{**x.spec.model_dump(mode="json"), "event_id": None} for x in answer.proposals]
    checked = _call(lambda: scenario_api.check(scenario_api.ScenarioCheckRequest.model_validate({"specs": specs, "projects": [x.model_dump() for x in projects()]})))
    return answer.model_copy(update={"proposals": checked.proposals})


def follow_up(spec: dict, message: str) -> dict:
    answer = _call(lambda: scenario_api.follow_up(scenario_api.ScenarioFollowupRequest.model_validate({"spec": spec, "message": _digits(message)})))
    return {"proposal": answer.proposal.model_dump(mode="json")}


def check(spec: dict) -> dict:
    answer = _call(lambda: scenario_api.check(scenario_api.ScenarioCheckRequest.model_validate(
        {"specs": [spec], "projects": [x.model_dump() for x in projects()]})))
    if not answer.proposals:
        raise Rejected(answer.refused[0].reason if answer.refused else "The scenario is not valid.")
    return {"proposal": answer.proposals[0].model_dump(mode="json")}


# ------------------------------------------------------------------------------------------------- runs


def _own(p: Principal, kind: str):
    return and_(EngineRun.org_id == p.org_id, EngineRun.author_id == p.employee_id, EngineRun.kind == kind)


def _load(db: Session, p: Principal, run_id: str) -> EngineRun | None:
    return db.scalar(select(EngineRun).where(_own(p, RUN), EngineRun.id == run_id.lower(), EngineRun.status == "succeeded"))


def _child(db: Session, p: Principal, run_id: str, kind: str) -> EngineRun | None:
    stmt = select(EngineRun).where(_own(p, kind), EngineRun.parent_id == run_id.lower()).order_by(desc(EngineRun.created_at)).limit(1)
    return db.scalar(stmt.options(defer(EngineRun.pdf)))


def _store(db: Session, p: Principal, kind: str, **values) -> EngineRun:
    row = EngineRun(id=str(uuid4()), org_id=p.org_id, author_id=p.employee_id, kind=kind, engine_version=ENGINE_VERSION, created_at=utcnow(), **values)
    db.add(row)
    db.commit()
    return row


def _answer(row: EngineRun) -> dict:
    return {"runId": row.id, "finishedAt": iso(row.created_at), "inputs": row.inputs["grideye"], "result": row.outputs}


def run_scenario(db: Session, p: Principal, spec: dict, weather: dict | None) -> dict:
    # An event that is gone does not stop the run: the result then has no evidence gate.
    e = get_event(db, p, spec.get("event_id") if isinstance(spec.get("event_id"), str) else None)
    context, note = event_context(e) if e else (None, None)
    grid, countries, as_of = grid_context(db)

    def body() -> run.ScenarioRunRequest:
        return run.ScenarioRunRequest.model_validate({
            "spec": spec, "event": context.model_dump() if context else None, "grid": grid.model_dump(),
            "projects": [x.model_dump() for x in projects()], "weather": weather})

    request = _call(body)
    result = _call(run.run, request).model_dump(mode="json")
    market = result.pop("market", None)
    row = _store(db, p, RUN, event_id=e.id if e else None, outputs=result,
                 inputs={"request": request.model_dump(mode="json"), "grideye": {"event": note, "loadCountries": countries, "loadAsOf": as_of}})
    if market:  # a price shock solves the market model inside the run
        _store(db, p, ZONAL, parent_id=row.id, outputs=market)
    return _answer(row)


def get_run(db: Session, p: Principal, run_id: str) -> dict | None:
    row = _load(db, p, run_id)
    return _answer(row) if row else None


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_runs(db: Session, p: Principal, q: str, limit: int) -> dict:
    out = EngineRun.outputs
    heading = EngineRun.inputs["grideye"]["event"]["heading"].astext
    title, label, headline = out["title"].astext, out["type_label"].astext, out["headline"].astext
    stmt = select(EngineRun.id, EngineRun.created_at, title, label, headline, heading).where(_own(p, RUN), EngineRun.status == "succeeded")
    for word in q.split()[:8]:
        stmt = stmt.where(func.concat_ws(" ", title, label, headline, heading).ilike(_like(word)))
    rows = db.execute(stmt.order_by(desc(EngineRun.created_at)).limit(limit + 1)).all()
    return {"items": [{"runId": i, "finishedAt": iso(at), "title": t or "Scenario", "typeLabel": lab or "", "headline": h or "", "eventHeading": eh}
                      for i, at, t, lab, h, eh in rows[:limit]], "hasMore": len(rows) > limit}


def map_runs(db: Session, p: Principal) -> dict:
    """The newest runs that the map can draw: a load flow, or the sites of a large load."""
    out = EngineRun.outputs
    drawable = or_(func.jsonb_typeof(out["load_flow"]) == "object", func.jsonb_path_exists(out, cast("$.sites[0]", JSONPATH)))
    rows = db.execute(select(EngineRun.id, EngineRun.created_at, out["title"].astext, out["type_label"].astext)
                      .where(_own(p, RUN), EngineRun.status == "succeeded", drawable).order_by(desc(EngineRun.created_at)).limit(MAP_RUN_LIMIT)).all()
    return {"items": [{"runId": i, "title": t or "Scenario", "typeLabel": lab or "", "finishedAt": iso(at)} for i, at, t, lab in rows]}


def flow_field(db: Session, p: Principal, run_id: str) -> dict | None:
    """The flow of every line for a stored run (flow-field-v2): calculated once, then read from the store."""
    kept = _child(db, p, run_id, FLOWS)
    if kept:
        return {"field": kept.outputs, "reason": None}
    row = _load(db, p, run_id)
    if row is None:
        return None
    if not row.outputs.get("load_flow"):
        return {"field": None, "reason": "This scenario type has no load flow."}
    try:
        field = _call(lambda: flows.run(flows.ScenarioFlowsRequest.model_validate(row.inputs["request"]))).model_dump(mode="json")
    except Rejected as e:
        return {"field": None, "reason": f"The engine refused the stored request: {e}"}
    _store(db, p, FLOWS, parent_id=row.id, outputs=field)
    return {"field": field, "reason": None}


def _zonal_answer(row: EngineRun | None) -> dict:
    if row is None:
        return {"status": "none", "zonalRunId": None, "error": None, "result": None}
    return {"status": row.status, "zonalRunId": row.id, "error": row.error, "result": row.outputs}


def get_zonal(db: Session, p: Principal, run_id: str) -> dict:
    return _zonal_answer(_child(db, p, run_id, ZONAL))


def run_zonal(db: Session, p: Principal, run_id: str) -> dict:
    row = _load(db, p, run_id)
    if row is None:
        return _zonal_answer(None)
    try:
        result = _call(lambda: zonal.run(zonal.ScenarioZonalRequest.model_validate(row.inputs["request"]))).model_dump(mode="json")
    except Rejected as e:
        message = "The market model (PyPSA) is not installed on this server." if str(e) == NO_MARKET_MODEL else str(e)
        return _zonal_answer(_store(db, p, ZONAL, parent_id=row.id, status="failed", error=message))
    return _zonal_answer(_store(db, p, ZONAL, parent_id=row.id, outputs=result))


# ---------------------------------------------------------------------------------------------- reports


def _report_event(db: Session, p: Principal, row: EngineRun) -> dict | None:
    """The event of the run with up to 4 sources (outlet and title only). The point is the one that the engine used."""
    context = row.inputs["request"].get("event")
    if not context:
        return None
    out = {"id": context["id"], "headline": context["title"], "summary": context["summary"], "evidence_status": context["evidence_status"],
           "lat": context["lat"], "lon": context["lon"], "first_seen_at": None, "sources": []}
    e = get_event(db, p, context["id"])
    if e is None:
        return out
    docs = _sources(db, [e.id]).get(e.id, [])[:4]
    return out | {"first_seen_at": e.first_detected_at,
                  "sources": [{"id": f"S{i}", "outlet": (d["outlet"] or d["sourceName"])[:200], "title": d["title"][:500], "tier": d["sourceTier"],
                               "syndicated_copy": d["isSyndicatedCopy"]} for i, d in enumerate(docs, 1)]}


def _report_meta(row: EngineRun) -> dict:
    return row.outputs | {"id": row.id, "runId": row.parent_id, "createdAt": row.created_at.isoformat().replace("+00:00", "Z")}


def get_report(db: Session, p: Principal, run_id: str) -> dict | None:
    row = _child(db, p, run_id, REPORT)
    return _report_meta(row) if row else None


def get_report_pdf(db: Session, p: Principal, run_id: str) -> tuple[bytes, str] | None:
    row = _child(db, p, run_id, REPORT)
    return (row.pdf, row.outputs["filename"]) if row and row.pdf else None


def create_report(db: Session, p: Principal, run_id: str) -> dict | None:
    """The stored report of a run, or a new one with the rule texts. None: no such run."""
    kept = get_report(db, p, run_id)
    if kept:
        return kept
    row = _load(db, p, run_id)
    if row is None:
        return None
    base = {"run_id": row.id, "run": row.outputs, "calculated_at": row.created_at, "issued_at": utcnow(), "event": _report_event(db, p, row)}
    texts = _call(lambda: report_api.respond(report_api.ScenarioReportRequest.model_validate({**base, "render_pdf": False}))).rule_texts.model_dump()
    texts |= {"written_by": "rules", "note": "Texts made by the rules of the report (scenario-report-v1), not by a language model."}
    final = _call(lambda: report_api.respond(report_api.ScenarioReportRequest.model_validate({**base, "texts": texts, "render_pdf": True})))
    pdf = base64.b64decode(final.pdf_base64)
    meta = {"reportId": final.report_id, "reportVersion": final.model_version, "filename": final.filename, "level": str(final.report.get("level") or ""),
            "textsBy": "rules", "textFallbackReason": None, "pages": final.pages, "byteSize": len(pdf)}
    return _report_meta(_store(db, p, REPORT, parent_id=row.id, outputs=meta, pdf=pdf))
