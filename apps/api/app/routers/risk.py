"""Security Risk Intelligence: project delay radar, threats near assets and corridor siting screen."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth.access import Principal
from ..auth.service import get_principal
from ..core.db import get_db
from ..core.models import SimRequest
from ..core.settings import get_settings
from ..risk import builder, delay, demo_forecast, event_alerts, radar, simulate, social, threat_brief, zonal
from .common import iso

router = APIRouter(tags=["risk"])


@router.get("/risk/radar")
def risk_radar(days: int = 180, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Tracked Elia Group build projects ranked by risk index, with permit stage, categories and the signals behind it."""
    p.require("events:read")
    return radar.radar(db, p.org_id, max(14, min(days, 730)))


@router.get("/risk/threats")
def risk_threats(days: int = 120, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Sabotage, theft, drone, cyber and subsea-cable items in the region, with the nearest project and substation."""
    p.require("events:read")
    return radar.threats(db, p.org_id, max(7, min(days, 730)))


@router.get("/risk/threat-brief")
def risk_threat_brief(hours: int = 48, lang: str = "en", region: str | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Daily threat brief: bottom line, Stay alert / Calm, five analyst sections, labels, Elia Group region and km from Elia HQ (threat-brief-v2).

    region: BE (Elia, Belgium), 50HZ (50Hertz area: Berlin, Brandenburg, Hamburg, Mecklenburg-Vorpommern, Saxony, Saxony-Anhalt, Thuringia)
    or OTHER; leave empty for all."""
    p.require("events:read")
    reg = (region or "").upper() or None
    b = threat_brief.build(db, p.org_id, max(6, min(hours, 24 * 14)), lang, region_filter=reg if reg in ("BE", "50HZ", "OTHER") else None)
    return b | {"text": threat_brief.to_text(b)}


@router.get("/risk/demo-forecast")
def risk_demo_forecast(days: int = 7, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """7-day demonstration agenda near the Brussels and Berlin offices, scored 0-3 for relevance to Elia (demo-forecast-v1)."""
    p.require("events:read")
    return demo_forecast.forecast(db, p.org_id, max(1, min(days, 14)))


@router.get("/risk/event-alerts")
def risk_event_alerts(days: int = 7, demo: bool = True, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Upcoming events with likelihood 0-100 (uncalibrated points score), credibility, confirmation, relevance, severity, routing and actions
    (event-alerts-v1). ``demo`` adds two labelled synthetic scenario demonstrations."""
    p.require("events:read")
    return event_alerts.board(db, p.org_id, max(1, min(days, 14)), demo)


@router.get("/risk/event-alerts/outbox")
def risk_event_alerts_outbox(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Simulated deliveries (sandbox): what would have been sent, to whom, on which channel."""
    p.require("alerts:read")
    return {"mode": "sandbox", "deliveries": event_alerts.outbox(db)}


@router.get("/risk/event-alerts/{alert_id}/report")
def risk_event_alert_report(alert_id: str, team: str = "all", demo: bool = True, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Incident report for one event: grid scenario (substation out), load, affected substations and lines, mitigation with forecast
    wind/solar, actions, parties and costs, with a view per team (security, grid_ops, finance, management) and a Markdown paper."""
    p.require("events:read")
    if team not in (*event_alerts.TEAMS, "all"):
        raise HTTPException(400, f"team must be one of {', '.join(event_alerts.TEAMS)} or all")
    alert = event_alerts.find(db, p.org_id, alert_id, demo)
    if not alert:
        raise HTTPException(404, "No upcoming event with this id")
    return event_alerts.report(alert, team, db)


@router.post("/risk/event-alerts/{alert_id}/dispatch")
def risk_event_alert_dispatch(alert_id: str, demo: bool = True, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Run the routing for one event in SANDBOX mode: deliveries are logged as simulated, nothing is sent."""
    p.require("alerts:read")
    alert = event_alerts.find(db, p.org_id, alert_id, demo)
    if not alert:
        raise HTTPException(404, "No upcoming event with this id")
    return event_alerts.dispatch(db, alert, p.email)


@router.get("/risk/forecast")
def risk_forecast(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """forecast-v1: 1-7 day protest, violent-incident and load forecasts with their rolling-origin backtest (model output)."""
    from ..forecast import service

    p.require("events:read")
    return service.latest(db)


@router.get("/risk/social-pulse")
def risk_social_pulse(days: int = 90, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Unverified community & institutional social listening pulse per tracked project (social-pulse-v1; never corroborates)."""
    p.require("events:read")
    return social.social_pulse(db, p.org_id, max(7, min(days, 365)))


class Waypoint(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class SitingIn(BaseModel):
    route: list[Waypoint] = Field(min_length=1, max_length=50)
    radius_km: float = Field(default=10.0, gt=0, le=50)


@router.post("/risk/siting")
def risk_siting(body: SitingIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Screen a candidate corridor (waypoints) against the public permit, opposition, environment and security record."""
    p.require("events:read")
    return radar.siting(db, p.org_id, [(w.lat, w.lon) for w in body.route], body.radius_km)


@router.get("/risk/exposure")
def risk_exposure(event_id: int | None = None, lat: float | None = None, lon: float | None = None, radius_km: float = 25.0,
                  p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Event picker: modelled assets near an event (or a hypothetical point) and what-if disruptions to test. Exposure is not failure."""
    p.require("events:read")
    try:
        return builder.exposure(db, p.org_id, event_id=event_id, lat=lat, lon=lon, radius_km=radius_km)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


class ParseIn(BaseModel):
    text: str = Field(min_length=3, max_length=1000)


@router.post("/risk/scenario/parse")
def risk_scenario_parse(body: ParseIn, p: Principal = Depends(get_principal)):
    """Scenario builder: plain language to simulation parameters, each with its reason."""
    p.require("events:read")
    return builder.parse(body.text)


class ScenarioIn(BaseModel):
    disruption: str = Field(pattern="^(line_outage|line_derate|substation_outage|plant_outage|generation_trip)$")
    country: str | None = Field(default=None, max_length=2)
    mw: float | None = Field(default=None, gt=0, le=50000)
    fuel: str | None = Field(default=None, max_length=60)
    line_id: int | None = None
    bus_id: int | None = None
    plant_name: str | None = Field(default=None, max_length=200)
    capacity_reduction_pct: float | None = Field(default=None, ge=0, le=100)
    duration_hours: float = Field(default=24, gt=0, le=24 * 365)
    conditions: str = "normal"


@router.post("/risk/scenario/run")
def risk_scenario_run(body: ScenarioIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Baseline vs risk scenario on the 220-380 kV grid model (dcflow-gridkit-v1, model output)."""
    p.require("events:read")
    if body.conditions not in simulate.CONDITIONS:
        raise HTTPException(400, f"conditions must be one of {', '.join(simulate.CONDITIONS)}")
    try:
        return simulate.run(body.model_dump(exclude_none=True), db)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


class PypsaIn(ScenarioIn):
    title: str = Field(default="Risk scenario", max_length=300)


def _dispatch() -> str:
    """Start the PyPSA workflow now when a token is configured (our own repository only); otherwise it waits for the next scheduled run."""
    s = get_settings()
    if not s.github_dispatch_token:
        return "queued: runs with the next scheduled simulation (no GitHub dispatch token set)"
    import httpx

    try:
        r = httpx.post(f"https://api.github.com/repos/{s.github_repo}/actions/workflows/risk-requests.yml/dispatches", json={"ref": "main"}, timeout=10,
                       headers={"Authorization": f"Bearer {s.github_dispatch_token}", "Accept": "application/vnd.github+json"})
        return "started" if r.status_code == 204 else f"queued: dispatch answered HTTP {r.status_code}"
    except httpx.HTTPError as e:
        return f"queued: dispatch failed ({type(e).__name__})"


def _req(r: SimRequest) -> dict:
    return {"id": r.id, "title": r.title, "status": r.status, "params": r.params, "changes": r.changes, "mapping_note": r.mapping_note, "created_at": iso(r.created_at),
            "started_at": iso(r.started_at), "finished_at": iso(r.finished_at), "result": r.result, "error": r.error, "data_origin": "model", "engine": "pypsa-zonal-v1"}


@router.post("/risk/scenario/pypsa")
def risk_scenario_pypsa(body: PypsaIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Queue the full PyPSA (zonal) confirmation run for a scenario; the instant load flow answers first."""
    p.require("events:read")
    params = body.model_dump(exclude_none=True, exclude={"title"})
    try:
        changes, note = zonal.to_zonal(params)
    except zonal.NotZonal as e:
        raise HTTPException(422, str(e)) from e
    r = SimRequest(org_id=p.org_id, title=body.title, params=params, changes=changes, mapping_note=note)
    db.add(r)
    db.commit()
    return _req(r) | {"dispatch": _dispatch()}


@router.get("/risk/scenario/pypsa/{request_id}")
def risk_scenario_pypsa_get(request_id: int, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    p.require("events:read")
    r = db.get(SimRequest, request_id)
    if r is None or r.org_id != p.org_id:
        raise HTTPException(404, "Not found")
    return _req(r)


class DelayImpactIn(BaseModel):
    project_key: str = Field(min_length=2, max_length=100)
    days: int = Field(default=180, ge=14, le=730)
    capex_m_eur: float | None = Field(default=None, gt=0, le=50000)
    annual_revenue_m_eur: float | None = Field(default=None, ge=0, le=10000)
    opex_m_eur_per_year: float | None = Field(default=None, ge=0, le=5000)
    lifetime_years: float | None = Field(default=None, ge=5, le=60)
    discount_rate_pct: float | None = Field(default=None, ge=0.5, le=25)
    construction_years: float | None = Field(default=None, ge=1, le=15)
    delay_months: float | None = Field(default=None, ge=0, le=72)
    delay_cost_m_eur_per_month: float | None = Field(default=None, ge=0, le=100)
    equipment_share_pct: float | None = Field(default=None, ge=0, le=100)
    equipment_price_shock_pct: float | None = Field(default=None, ge=-50, le=200)
    disruption_cost_m_eur: float | None = Field(default=None, ge=0, le=5000)
    mitigation_cost_m_eur: float | None = Field(default=None, ge=0, le=5000)
    mitigation_delay_reduction_pct: float | None = Field(default=None, ge=0, le=100)
    mitigation_equip_reduction_pct: float | None = Field(default=None, ge=0, le=100)
    case_weights: list[float] | None = Field(default=None, min_length=3, max_length=3)
    weight_origin: str = Field(default="user_assumption", max_length=60)


@router.get("/risk/delay-impact/{project_key}")
def risk_delay_impact_get(project_key: str, days: int = 180, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """Project delay (delay-v1) and CAPEX/NPV/mitigation/exposure impact (delay-cost-v1) using live risk-radar signals."""
    p.require("events:read")
    try:
        return delay.evaluate_project_delay_impact(db, p.org_id, project_key=project_key, days=max(14, min(days, 730)))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/risk/delay-impact")
def risk_delay_impact_post(body: DelayImpactIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    """What-if project delay, equipment price shock, mitigation BCR and explicit-weight exposure (delay-v1 + delay-cost-v1)."""
    p.require("events:read")
    overrides = body.model_dump(exclude_none=True, exclude={"project_key", "days", "case_weights", "weight_origin"})
    weights = tuple(body.case_weights) if body.case_weights is not None else None
    w_origin = body.weight_origin if weights is not None else "user_editable_default"
    try:
        return delay.evaluate_project_delay_impact(
            db,
            p.org_id,
            project_key=body.project_key,
            days=body.days,
            overrides=overrides,
            case_weights=weights,
            weight_origin=w_origin,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
