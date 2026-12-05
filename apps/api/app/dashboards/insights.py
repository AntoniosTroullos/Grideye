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


# --- Live data signals per department ---------------------------------------------------------

#: Which live signals each department sees first (keys of ``_SIGNALS``).
ROLE_SIGNALS = {
    "grid_engineering": ["load", "wind", "congestion", "outages", "imbalance", "batteries", "temperature"],
    "executive": ["load", "outages", "congestion", "price", "wind", "gas"],
    "strategy_finance": ["price", "imbalance", "gas", "batteries", "tenders", "wind"],
    "market_intel": ["tenders", "price", "imbalance", "congestion", "gas"],
    "regulatory": ["congestion", "imbalance", "price", "tenders"],
    "innovation": ["batteries", "local_gen", "ev", "wind", "solar", "congestion", "tenders"],
}


def _series_window(db: Session, key: str, start, end) -> list[tuple]:
    from ..core.models import MarketObservation

    return db.execute(select(MarketObservation.observed_at, MarketObservation.value).where(
        MarketObservation.series_key == key, MarketObservation.observed_at >= start, MarketObservation.observed_at < end).order_by(MarketObservation.observed_at)).all()


def signals(db: Session, p: Principal, role: str) -> list[dict]:
    """Short, sourced figures from the live feeds, chosen for the department. Missing feeds are simply absent."""
    from ..core.models import GridOutage

    now = utcnow()
    out: dict[str, dict] = {}
    wind = _series_window(db, "wx.be_offshore.wind100", now, now + timedelta(hours=48))
    if wind:
        peak = max(wind, key=lambda r: r[1])
        out["wind"] = {"label": "Offshore wind, next 48 h", "value": round(sum(v for _, v in wind) / len(wind)), "unit": "km/h at 100 m",
                       "detail": f"peak {round(peak[1])} km/h on {peak[0]:%a %H:00} UTC", "source": "Open-Meteo forecast", "forecast": True, "link": "/live-grid",
                       "definition": "Mean forecast wind speed at hub height in the Belgian offshore zone over the next 48 hours."}
    sun = _series_window(db, "wx.be.solar_radiation", now, now + timedelta(hours=48))
    if sun:
        peak = max(sun, key=lambda r: r[1])
        out["solar"] = {"label": "Solar radiation, next 48 h peak", "value": round(peak[1]), "unit": "W/m²", "detail": f"on {peak[0]:%a %H:00} UTC, central Belgium",
                        "source": "Open-Meteo forecast", "forecast": True, "link": "/live-grid", "definition": "Highest forecast shortwave radiation in central Belgium in the next 48 hours."}
    temp = _series_window(db, "wx.be.temperature", now, now + timedelta(hours=72))
    if temp:
        low = min(temp, key=lambda r: r[1])
        out["temperature"] = {"label": "Lowest temperature, next 3 days", "value": round(low[1], 1), "unit": "°C", "detail": f"on {low[0]:%a %H:00} UTC, central Belgium",
                              "source": "Open-Meteo forecast", "forecast": True, "link": "/live-grid", "definition": "Forecast minimum air temperature; cold spells drive peak load."}
    cn = _series_window(db, "be.jao.binding_cnecs", now - timedelta(hours=36), now + timedelta(hours=36))
    if cn:
        elia = _series_window(db, "be.jao.binding_cnecs_elia", now - timedelta(hours=36), now + timedelta(hours=36))
        hours_elia = sum(1 for _, v in elia if v > 0)
        out["congestion"] = {"label": "Binding Core grid constraints", "value": round(sum(v for _, v in cn) / len(cn), 1), "unit": "per hour",
                             "detail": f"Elia elements binding in {hours_elia} of {len(elia)} hours", "source": "JAO Core flow-based", "link": "/live-grid",
                             "definition": "Average number of active (binding) flow-based constraints per market hour, latest published days (JAO Core)."}
    entry = _series_window(db, "be.gas.entry", now - timedelta(days=10), now)
    if entry:
        lng = dict(_series_window(db, "be.gas.lng_zeebrugge", now - timedelta(days=10), now))
        t, v = entry[-1]
        share = f", {round(100 * lng.get(t, 0) / v)}% LNG at Zeebrugge" if v else ""
        out["gas"] = {"label": "Gas into Belgium", "value": round(v), "unit": "GWh/d", "detail": f"gas day {t:%d %b}{share}", "source": "ENTSOG (Fluxys)",
                      "link": "/live-grid", "definition": "Physical gas entering the Belgian transmission network on the latest published gas day."}
    price = _series_window(db, "be.price.day_ahead", now - timedelta(hours=24), now + timedelta(hours=24))
    if price:
        out["price"] = {"label": "Belgian day-ahead price", "value": round(sum(v for _, v in price) / len(price), 1), "unit": "EUR/MWh",
                        "detail": f"range {round(min(v for _, v in price))} to {round(max(v for _, v in price))}", "source": "ENTSO-E via Energy-Charts", "link": "/market",
                        "definition": "Mean hourly day-ahead price over the stored hours around now (24 h back, 24 h ahead)."}
    load = _series_window(db, "be.elia.load.measured", now - timedelta(hours=24), now + timedelta(hours=1))
    if load:
        t, v = load[-1]
        out["load"] = {"label": "Belgian grid load", "value": round(v), "unit": "MW", "detail": f"at {t:%H:%M} UTC, 24 h peak {round(max(x for _, x in load))} MW",
                       "source": "Elia Open Data", "link": "/live-grid", "definition": "Latest total load on the Belgian grid published by Elia (near real-time)."}
    imb = _series_window(db, "be.elia.imbalance.price", now - timedelta(hours=24), now + timedelta(hours=1))
    if imb:
        t, v = imb[-1]
        out["imbalance"] = {"label": "Belgian imbalance price", "value": round(v, 1), "unit": "EUR/MWh", "detail": f"at {t:%H:%M} UTC, 24 h range {round(min(x for _, x in imb))} to {round(max(x for _, x in imb))}",
                            "source": "Elia Open Data", "link": "/live-grid", "definition": "Latest quarter-hour imbalance price published by Elia (near real-time)."}
    def latest(key: str, since_days: int = 800):
        rows = _series_window(db, key, now - timedelta(days=since_days), now + timedelta(days=1))
        return rows[-1] if rows else None

    bat, bat_p = latest("be.fluvius.storage.energy"), latest("be.fluvius.storage.power")
    if bat:
        out["batteries"] = {"label": "Batteries on the Flemish distribution grid", "value": round(bat[1]), "unit": "MWh in service",
                            "detail": f"{round(bat_p[1]) if bat_p else '?'} MVA, commissioned up to {bat[0]:%b %Y}", "source": "Fluvius open data", "link": "/live-grid",
                            "definition": "Running total of battery storage capacity commissioned on the Fluvius distribution grid, by month of commissioning."}
    lp = latest("be.fluvius.local_production.total", 3650)
    if lp:
        out["local_gen"] = {"label": "Local generation on the Fluvius grid", "value": round(lp[1]), "unit": "MVA installed", "detail": f"all technologies, reference date {lp[0]:%d %b %Y}",
                            "source": "Fluvius open data", "link": "/live-grid", "definition": "Installed capacity of local (decentralised) generation connected to the Fluvius grid at the latest reference date."}
    ev = latest("be.fluvius.ev.count", 3650)
    if ev:
        out["ev"] = {"label": "Private EV chargers (Flanders)", "value": round(ev[1]), "unit": "chargers", "detail": f"registered with Fluvius up to {ev[0]:%Y}",
                     "source": "Fluvius open data", "link": "/live-grid", "definition": "Running total of private EV charging points registered with Fluvius, by year of commissioning."}
    from ..market.outages import dedupe

    outs = dedupe(list(db.scalars(select(GridOutage).where(GridOutage.status == "active", GridOutage.zone == "BE", GridOutage.start_at <= now, GridOutage.end_at > now))))
    if outs:
        from ..market.entsoe import unavailable_at

        mw = sum(unavailable_at(o, now) or 0 for o in outs if o.kind == "generation")
        out["outages"] = {"label": "Belgian generation out of service", "value": round(mw), "unit": "MW", "detail": f"{sum(1 for o in outs if o.outage_type == 'forced')} forced, {len(outs)} outages in total",
                          "source": "ENTSO-E Transparency", "link": "/live-grid", "definition": "Nominal minus available capacity of Belgian units on outage right now (outages-v1)."}
    from ..core.models import SourceDocument

    ted = db.execute(select(SourceDocument.event_id, SourceDocument.title).where(SourceDocument.org_id == p.org_id, SourceDocument.url.like("https://ted.europa.eu/%"),
                                                                                  SourceDocument.retrieved_at >= now - timedelta(days=21)).order_by(SourceDocument.id.desc())).all()
    if ted:
        out["tenders"] = {"label": "Grid-equipment tenders and awards", "value": len(ted), "unit": "notices, 21 days", "detail": (ted[0].title or "")[:80],
                          "source": "EU TED", "link": "/market", "definition": "Cable, transformer, switchgear and power-line notices from buyers in BE, DE, NL and FR on TED."}
    checks = _checks(db)
    return [dict(v, key=k, check=checks.get(k)) for k in ROLE_SIGNALS.get(role, ROLE_SIGNALS["executive"]) if (v := out.get(k))]


#: Which validation-v1 result backs each signal: a cross-source check where two sources publish it, else freshness.
SIGNAL_CHECKS = {"load": ("cross", "load"), "price": ("fresh", "be.price.day_ahead"), "imbalance": ("fresh", "be.elia.imbalance.price"),
                 "congestion": ("fresh", "be.jao.max_net_pos"), "gas": ("fresh", "be.gas.entry"), "batteries": ("fresh", "be.fluvius.storage.energy"),
                 "wind": ("fresh", "wx.be.temperature"), "solar": ("fresh", "wx.be.temperature"), "temperature": ("fresh", "wx.be.temperature")}


def _checks(db: Session) -> dict:
    from ..market import validation

    v = validation.latest(db) or {}
    cross = {c["key"]: c for c in v.get("cross_source", [])}
    fresh = {f["key"]: f for f in v.get("freshness", [])}
    out = {}
    for sig, (kind, key) in SIGNAL_CHECKS.items():
        c = cross.get(key) if kind == "cross" else fresh.get(key)
        if not c:
            continue
        if kind == "cross":
            out[sig] = {"status": c["status"], "label": {"verified": "verified", "minor_difference": "sources differ slightly", "conflict": "sources disagree",
                                                         "insufficient": "not cross-checked"}[c["status"]], "reason": c.get("reason"), "as_of": v.get("as_of")}
        else:
            out[sig] = {"status": c["status"], "label": {"fresh": "up to date", "stale": "stale", "missing": "no data"}[c["status"]],
                        "reason": f"{c['label']}: newest value {c.get('age_hours', '?')} h old (expected within {c['max_age_hours']:g} h).", "as_of": v.get("as_of")}
    return out
