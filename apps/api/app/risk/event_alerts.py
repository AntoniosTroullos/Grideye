"""Event alerts: likelihood per upcoming event, routing, grid impact and one report per Elia team (``event-alerts-v1``).

One evidence base, several department views. For every upcoming event that matters for Elia (official assembly lists,
activist announcements such as Code Rouge, news announcements) GridEye shows five separate numbers, never merged:

* **Likelihood 0-100** (``likelihood-v1``): how likely the announced action takes place at the stated place and time.
  A points score with every factor shown. It is *not calibrated*: there are no resolved outcomes yet to fit it to, so
  70 means "strong signals", not "70 out of 100 such events happen". Calibration plan in ``CALIBRATION``.
* **Credibility** of the source (official list, the group's own channel, news, rumour).
* **Confirmation** label (confirmed / reported / unconfirmed), from the evidence engine.
* **Relevance 0-3** for Elia (``demo-forecast-v1`` rules: energy topic, near a site, blockade/direct-action group).
* **Severity 0-3** (ENTSO-E ICS-like scale): what it could do to Elia if it happens (distance to a substation, tactic).

Routing (``routing-v1``): likelihood >= 70 -> executives get an automated message, operational parties (security
operations, national control centre, regional site team, police liaison) get an automated call; below 70 -> one
email to the same parties. Actions depend on the time left before the event. Every delivery is SANDBOXED: it is
recorded as ``simulated`` in an outbox and never contacts anyone (no live call or email adapter exists here).

Grid impact: the worst case is modelled, i.e. the substation nearest to the event is forced out of service (zero flow
through it), on the DC load-flow model (``dcflow-gridkit-v1``) of the public GridKit 220-380 kV network. Mitigation
re-runs the same outage with wind and solar availability from the Open-Meteo forecast for the next hour and the next
day at the site. Results are model outputs for screening, never Elia measurements.

Costs (``event-cost-v1``) keep company cost (security deployment, redispatch) apart from societal cost (value of lost
load), so nothing is counted twice. All rates are planning assumptions listed with the result.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Event, MarketIngestRun
from ..core.settings import get_settings
from ..infra.network import _km, network
from . import demo_forecast as dfc
from . import hazards as hz
from . import simulate
from .threat_brief import LABELS, OFFICES

VERSION = "event-alerts-v1"
LIKELIHOOD_VERSION = "likelihood-v1"
ROUTING_VERSION = "routing-v2"
COST_VERSION = "event-cost-v1"
THRESHOLD = 70
OUTBOX_SOURCE = "event-alert-outbox"
TEAMS = ("security", "grid_ops", "finance", "management")
TZ = {"BE": ZoneInfo("Europe/Brussels"), "DE": ZoneInfo("Europe/Berlin")}
#: Substations of the modelled network (220-380 kV); an event further than this from one is shown, but flagged.
NEAR_SUBSTATION_KM = 25.0

CALIBRATION = {
    "status": "not calibrated",
    "resolved_outcomes": 0,
    "note": "Likelihood is a transparent points score. No resolved outcomes are stored yet, so it cannot be checked against what "
            "happened. Plan: every Berlin/Dresden list snapshot and every announcement is kept; after each event date the analyst marks "
            "'took place / disruptive / did not happen' and, from 50 resolved events, a reliability table (score band vs share that "
            "happened) replaces the points. Until then read 70+ as 'strong signals', not as a frequency.",
}

# ----------------------------------------------------------------------------------------------- places

#: Approximate public coordinates for places activists name (city or site level).
PLACES = {
    "antwerp port": (51.28, 4.33), "port of antwerp": (51.28, 4.33), "haven van antwerpen": (51.28, 4.33), "port d'anvers": (51.28, 4.33),
    "doel": (51.32, 4.26), "tihange": (50.53, 5.27), "zeebrugge": (51.33, 3.20), "zelzate": (51.20, 3.81), "ghent port": (51.10, 3.77),
    "antwerp": (51.22, 4.40), "antwerpen": (51.22, 4.40), "anvers": (51.22, 4.40), "ghent": (51.05, 3.72), "gent": (51.05, 3.72),
    "liège": (50.63, 5.57), "liege": (50.63, 5.57), "luik": (50.63, 5.57), "charleroi": (50.41, 4.44), "namur": (50.47, 4.87),
    "brussels": (50.85, 4.35), "bruxelles": (50.85, 4.35), "brussel": (50.85, 4.35),
    "lubmin": (54.14, 13.62), "jänschwalde": (51.83, 14.46), "janschwalde": (51.83, 14.46), "boxberg": (51.41, 14.57),
    "schwarze pumpe": (51.53, 14.35), "lausitz": (51.60, 14.40), "lusatia": (51.60, 14.40), "hamburg": (53.55, 10.00),
    "leipzig": (51.34, 12.37), "dresden": (51.05, 13.74), "rostock": (54.09, 12.13), "berlin": (52.52, 13.40),
}
_PLACE_RX = re.compile(r"\b(" + "|".join(sorted(map(re.escape, PLACES), key=len, reverse=True)) + r")\b", re.I)
#: Centres of the Berlin postcodes the demonstration forecast treats as near 50Hertz HQ.
BERLIN_POSTCODES = {"10557": (52.525, 13.365), "10559": (52.530, 13.345), "10115": (52.532, 13.385), "10117": (52.515, 13.390), "10555": (52.520, 13.335)}
CITY = {"Berlin": (52.52, 13.405), "Dresden": (51.05, 13.74), "Brussels": (50.85, 4.35)}


def place_in(text: str) -> tuple[str, float, float] | None:
    m = _PLACE_RX.search(text or "")
    if not m:
        return None
    lat, lon = PLACES[m.group(1).lower()]
    return m.group(1), lat, lon


def country_of(lat: float, lon: float) -> str:
    return "DE" if lon > 6.2 and lat > 50.3 else "BE"


# ----------------------------------------------------------------------------------------------- likelihood

#: Base points by kind of source (what the announcement itself tells us about occurrence).
SOURCE_BASE = {
    "official_list": (55, "high", "Notified to the police (official list): the organisers have formally announced it"),
    "activist_announcement": (45, "medium-high", "Announced by the group itself with a date: intent is public, place and size may change"),
    "news_reported": (35, "medium", "Announced in public news, at least one independent source"),
    "news_unconfirmed": (20, "low", "Single news item or rumour, not corroborated"),
}


def likelihood(source_kind: str, *, independent_sources: int = 1, disruptive_group: bool = False, momentum: int = 0, hours_to_event: float | None = None,
               disputed: bool = False) -> dict:
    """Points score 1-99 with every factor (``likelihood-v1``). Deterministic; uncalibrated (see ``CALIBRATION``)."""
    base, cred, reason = SOURCE_BASE[source_kind]
    factors = [{"factor": "source", "points": base, "reason": reason}]
    if independent_sources >= 3:
        factors.append({"factor": "corroboration", "points": 15, "reason": f"{independent_sources} independent sources report it"})
    elif independent_sources == 2:
        factors.append({"factor": "corroboration", "points": 10, "reason": "2 independent sources report it"})
    if disruptive_group:
        factors.append({"factor": "track record", "points": 15, "reason": "Group or tactic with a record of carrying out blockades or direct action"})
    if momentum >= 3:
        factors.append({"factor": "mobilisation", "points": 10, "reason": f"{momentum} related items in the last 14 days (calls to join, logistics, media)"})
    if hours_to_event is not None:
        if hours_to_event <= 24:
            factors.append({"factor": "timing", "points": 10, "reason": "Within 24 hours: plans rarely change this late"})
        elif hours_to_event <= 72:
            factors.append({"factor": "timing", "points": 5, "reason": "Within 3 days"})
        elif hours_to_event > 7 * 24:
            factors.append({"factor": "timing", "points": -5, "reason": "More than 7 days away: plans often change"})
    if disputed:
        factors.append({"factor": "disputed", "points": -20, "reason": "Sources contradict each other"})
    score = max(1, min(99, sum(f["points"] for f in factors)))
    band = "high" if score >= THRESHOLD else "elevated" if score >= 50 else "possible" if score >= 30 else "low"
    return {"value": score, "band": band, "credibility": cred, "factors": factors, "version": LIKELIHOOD_VERSION, "calibrated": False}


def severity(km_to_substation: float | None, disruptive: bool, energy_topic: bool) -> tuple[int, str]:
    """0-3: what the event could do to Elia if it happens (not how likely it is)."""
    if km_to_substation is not None and km_to_substation <= 5 and disruptive:
        return 3, f"Blockade/direct-action tactic {km_to_substation:.1f} km from a 220-380 kV substation"
    if disruptive and (energy_topic or (km_to_substation is not None and km_to_substation <= NEAR_SUBSTATION_KM)):
        return 2, "Blockade/direct-action tactic with an energy target or near a substation"
    if energy_topic or disruptive:
        return 1, "Energy topic or disruptive tactic, but not close to a modelled substation"
    return 0, "Relevant only by place (near an office)"


# ----------------------------------------------------------------------------------------------- routing and actions

PARTIES = [
    {"key": "executives", "name": "Executive committee (CEO office, Chief Security Officer)", "group": "executive"},
    {"key": "security_ops", "name": "Security operations centre", "group": "operational"},
    {"key": "control_room", "name": "National control centre (grid operations)", "group": "operational"},
    {"key": "site_team", "name": "Regional maintenance team responsible for the substation", "group": "operational"},
    {"key": "police_liaison", "name": "Police liaison (local police zone / NCCN in Belgium, Landespolizei in Germany)", "group": "operational"},
]


def channel_for(group: str, score: int, severity_value: int, hours: float | None) -> tuple[str, str]:
    """Channel by likelihood, severity and time left to act (routing-v2)."""
    soon = hours is not None and hours <= 24
    if score >= THRESHOLD:
        if group == "executive":
            return "whatsapp", f"likelihood {score} >= {THRESHOLD}: executives get a WhatsApp message"
        return ("call", f"likelihood {score} >= {THRESHOLD} and under 24 h to act: phone call") if soon else \
            ("whatsapp", f"likelihood {score} >= {THRESHOLD}, more than 24 h to act: WhatsApp message")
    if severity_value >= 2 and hours is not None and hours <= 6 and group != "executive":
        return "whatsapp", f"likelihood {score} < {THRESHOLD} but severity {severity_value} and under 6 h to act: WhatsApp message"
    return "email", f"likelihood {score} < {THRESHOLD}: email (Gmail) with the report"


def routing(score: int, severity_value: int, hours: float | None = None) -> dict:
    """Who is told, how: >= THRESHOLD WhatsApp to executives + phone call (or WhatsApp if > 24 h) to operational parties; below, email."""
    high = score >= THRESHOLD
    parties = [p for p in PARTIES if high or p["key"] != "police_liaison" or severity_value >= 2]
    out = []
    for p in parties:
        channel, why = channel_for(p["group"], score, severity_value, hours)
        out.append(p | {"channel": channel, "contact": "not configured (sandbox)", "why": why})
    chans = sorted({d["channel"] for d in out}, key=["call", "whatsapp", "email"].index)
    return {"version": ROUTING_VERSION, "threshold": THRESHOLD, "tier": "+".join(chans), "channels": chans, "deliveries": out,
            "mode": "sandbox", "note": "Simulated: deliveries are logged in the outbox and never sent. Live calls, WhatsApp and email need a provider, contacts and the user's approval."}


def horizon(hours: float | None) -> str:
    if hours is None:
        return "unknown"
    if hours <= 24:
        return "within 24 h"
    if hours <= 72:
        return "1-3 days"
    if hours <= 7 * 24:
        return "3-7 days"
    return "more than 7 days"


HAZARD_ACTIONS = {
    "icing": ["Switch on de-icing current or load shifting on the exposed lines (where the line allows it)", "Pre-position line crews, ice-load inspection by drone or helicopter",
              "Check ice-load and galloping limits for the exposed spans; reduce loading if needed"],
    "storm": ["Pre-position line crews and tree-cutting teams", "Postpone planned outages and works on parallel lines", "Prepare switching to restore around tripped lines"],
    "wildfire": ["Agree with the fire service which lines may be switched off near a fire", "Patrol rights of way; clear dry vegetation where possible",
                 "Prepare reduced loading on lines through forests and heath"],
    "heat": ["Apply seasonal/dynamic line ratings; check sag on critical spans", "Avoid planned outages that push flow onto heated lines"],
    "cascade": ["Coordinate with the neighbouring TSO control room (and Coreso) on the outage", "Check N-1 with the border line out; prepare redispatch and counter-trading",
                "Arm defence-plan settings (under-frequency load shedding) review with the control room"],
}


def hazard_actions(kind: str, hours: float | None, score: int, line: str | None) -> list[dict]:
    target = f"line {line}" if line else "the exposed lines"
    by = "now" if hours is not None and hours <= 24 else "before the window"
    out = [{"team": "grid_ops", "do": f"Run the N-1 check with {target} out; line up redispatch", "by": by}]
    out += [{"team": "site_team" if i == 1 else "grid_ops", "do": a if score >= THRESHOLD or i != 1 else "Prepare to " + a[0].lower() + a[1:], "by": by}
            for i, a in enumerate(HAZARD_ACTIONS.get(kind, []))]
    out.append({"team": "management", "do": "Inform the crisis cell; decide on public communication if supply is at risk" if score >= THRESHOLD else "Keep watching the forecast",
                "by": by})
    return out


def actions(hours: float | None, score: int, severity_value: int, substation: str | None) -> list[dict]:
    """Concrete steps by time left. Below the threshold, deploy steps become 'prepare' steps."""
    sub = f"substation {substation}" if substation else "the nearest substation"
    hz = horizon(hours)
    high = score >= THRESHOLD
    out: list[dict] = []
    if hz == "within 24 h":
        out += [
            {"team": "security", "do": f"Request police presence at {sub} through the police liaison", "by": "now" if high else "if signals strengthen"},
            {"team": "security", "do": f"Double mobile patrols around {sub} and access roads; guard at the gate", "by": "before the event starts"},
            {"team": "security", "do": "Check fences, gates, locks, cameras and intrusion alarms on site; lock down non-essential access", "by": "within 6 h"},
            {"team": "grid_ops", "do": f"Prepare the switching plan for losing {sub} (N-1 check, redispatch partners on standby)", "by": "within 6 h"},
            {"team": "grid_ops", "do": "Postpone planned works and outages near the site", "by": "now"},
            {"team": "site_team", "do": "Technicians on call near the site for fast restoration", "by": "event window"},
            {"team": "management", "do": "Crisis cell on standby; agree the external line (press, authorities)", "by": "before the event starts"},
        ]
    elif hz == "1-3 days":
        out += [
            {"team": "security", "do": "Brief the local police zone and agree patrols for the event window", "by": "within 24 h"},
            {"team": "security", "do": f"Schedule extra patrols and a perimeter check at {sub}", "by": "day before"},
            {"team": "grid_ops", "do": f"Run the N-1 check for losing {sub} with the next-day forecast; line up redispatch", "by": "day before"},
            {"team": "site_team", "do": "Confirm on-call crews and spare parts for the event window", "by": "day before"},
            {"team": "management", "do": "Decide on escalation if likelihood rises above the threshold", "by": "daily review"},
        ]
    elif hz == "3-7 days":
        out += [
            {"team": "security", "do": "Verify the announcement with police and open a case; watch for route or target changes", "by": "this week"},
            {"team": "grid_ops", "do": "Note the window in the outage planning; avoid planned works at the site", "by": "this week"},
        ]
    else:
        out.append({"team": "security", "do": "Keep watching the announcement; re-score when it gets closer", "by": "weekly"})
    if not high:
        for a in out:
            if a["do"].startswith(("Request police", "Double mobile", "Technicians on call")):
                a["do"] = "Prepare to " + a["do"][0].lower() + a["do"][1:]
    if severity_value >= 3 and hz in ("within 24 h", "1-3 days"):
        out.insert(0, {"team": "security", "do": f"Treat {sub} as a likely target: direct-action tactic within 5 km", "by": "now"})
    return out


# ----------------------------------------------------------------------------------------------- candidates


def _hours_to(day: str, hhmm: str, country: str, now: datetime) -> float:
    h, m = (int(x) for x in (hhmm or "12:00").split(":")[:2]) if re.match(r"^\d{1,2}:\d{2}", hhmm or "") else (12, 0)
    local = datetime.combine(date.fromisoformat(day), datetime.min.time()).replace(hour=h, minute=m, tzinfo=TZ.get(country, TZ["BE"]))
    return (local.astimezone(UTC) - now).total_seconds() / 3600


def _momentum(db: Session, org_id: int, term: str | None) -> int:
    if not term:
        return 0
    since = utcnow() - timedelta(days=14)
    rx = re.compile(re.escape(term), re.I)
    n = 0
    for e in db.scalars(select(Event).where(Event.org_id == org_id, Event.status != "superseded", Event.data_origin != "synthetic",
                                            Event.first_published_at >= since).order_by(desc(Event.first_published_at)).limit(1500)):
        if rx.search(f"{e.title} {e.summary or ''}"):
            n += 1
    return n


def _demo_cases(now: datetime) -> list[dict]:
    """Two clearly labelled scenario demonstrations, so both routes can be shown: synthetic, not real events."""
    soon = now + timedelta(hours=18)
    later = now + timedelta(days=5)
    return [
        {"id": "demo-antwerp-blockade", "title": "Scenario demonstration: climate group announces a blockade of 'fossil infrastructure' in the Antwerp port area",
         "date": soon.date().isoformat(), "time": soon.astimezone(TZ["BE"]).strftime("%H:%M"), "hours": (soon - now).total_seconds() / 3600,
         "place": "Antwerp port (Kallo / Zandvliet area)", "lat": 51.27, "lon": 4.30, "country": "BE", "geo": "site",
         "source_kind": "activist_announcement", "label": "reported", "independent": 2, "disruptive": True, "energy": True, "momentum": 4, "disputed": False,
         "source": "Scenario demonstration (synthetic announcement, not a real event)", "source_url": None, "event_id": None, "data_origin": "synthetic",
         "evidence": [{"label": "reported", "text": "Group's own channel: date, meeting point and 'block the fossil port' call (synthetic)"},
                      {"label": "reported", "text": "Two news sites repeat the call (synthetic)"},
                      {"label": "unconfirmed", "text": "Social post: 'the substation is the weak point' (synthetic, single source)"}]},
        {"id": "demo-lubmin-march", "title": "Scenario demonstration: rumour of a march to the Lubmin grid connection site",
         "date": later.date().isoformat(), "time": "11:00", "hours": (later - now).total_seconds() / 3600,
         "place": "Lubmin (Mecklenburg-Vorpommern)", "lat": 54.14, "lon": 13.62, "country": "DE", "geo": "site",
         "source_kind": "news_unconfirmed", "label": "unconfirmed", "independent": 1, "disruptive": False, "energy": True, "momentum": 0, "disputed": False,
         "source": "Scenario demonstration (synthetic rumour, not a real event)", "source_url": None, "event_id": None, "data_origin": "synthetic",
         "evidence": [{"label": "unconfirmed", "text": "One local forum post, no date confirmed by police (synthetic)"}]},
    ]


def _activist_announcements(db: Session, org_id: int, today: date, days: int, skip_ids: set[str], now: datetime) -> list[dict]:
    """Group announcements (Code Rouge, Ende Gelände, XR...) or energy protests in public news with a date in the window."""
    since = utcnow() - timedelta(days=30)
    rows = []
    for e in db.scalars(select(Event).where(Event.org_id == org_id, Event.status != "superseded", Event.data_origin != "synthetic",
                                            Event.first_published_at >= since).order_by(desc(Event.first_published_at)).limit(3000)).unique():
        text = f"{e.title}. {e.summary or ''}"
        group = dfc.DISRUPTIVE.search(text)
        if not (group or (dfc.PROTEST.search(text) and dfc.ENERGY.search(text))):
            continue
        for d in dfc.dates_in(text, today):
            rid = f"ev{e.id}-{d.isoformat()}"
            if not (today <= d <= today + timedelta(days=days)) or rid in skip_ids:
                continue
            pl = place_in(text)
            lat, lon, geo, place = (e.lat, e.lon, e.geo_precision or "city", e.region or (pl[0] if pl else "")) if e.lat is not None and e.lon is not None \
                else ((pl[1], pl[2], "city", pl[0]) if pl else (None, None, "none", "place not stated"))
            cc = e.country if e.country in ("BE", "DE") else (country_of(lat, lon) if lat is not None else "BE")
            own = bool(group) and any(k in (e.title or "").lower() for k in ("code rouge", "ende gelände", "ende gelande", "extinction rebellion", "letzte generation"))
            label = LABELS.get(e.status, "unconfirmed")
            kind = "activist_announcement" if own else ("news_reported" if label in ("confirmed", "reported") else "news_unconfirmed")
            rows.append({"id": rid, "title": e.title[:300], "date": d.isoformat(), "time": "", "hours": _hours_to(d.isoformat(), "", cc, now),
                         "place": place, "lat": lat, "lon": lon, "country": cc, "geo": geo, "source_kind": kind, "label": label,
                         "independent": max(1, e.independent_source_count or 1), "disruptive": bool(group), "energy": bool(dfc.ENERGY.search(text)),
                         "momentum": _momentum(db, org_id, group.group(0) if group else None), "disputed": e.status == "disputed",
                         "source": "activist announcement" if own else "news announcement", "source_url": None, "event_id": e.id, "data_origin": e.data_origin,
                         "evidence": [{"label": label, "text": e.title[:200]}]})
    return rows


def candidates(db: Session, org_id: int, days: int = 7, include_demo: bool = True, now: datetime | None = None) -> list[dict]:
    now = now or utcnow()
    today = now.date()
    out: list[dict] = []
    agenda = dfc.forecast(db, org_id, days, today)["agenda"]
    for a in agenda:
        city = a["city"]
        cc = "BE" if city == "Brussels" else "DE"
        if city == "Berlin" and a.get("postcode") in BERLIN_POSTCODES:
            lat, lon = BERLIN_POSTCODES[a["postcode"]]
            geo = "postcode"
        else:
            pl = place_in(f"{a.get('place', '')} {a.get('topic', '')}") if city == "Brussels" else None
            lat, lon = (pl[1], pl[2]) if pl else CITY.get(city, CITY["Brussels"])
            geo = "city"
        official = city in ("Berlin", "Dresden")
        why = " ".join(a.get("why") or [])
        text = f"{a['topic']} {a.get('place', '')} {a.get('route', '')}"
        group = dfc.DISRUPTIVE.search(text)
        out.append({"id": a["id"] if official else a["id"], "title": a["topic"][:300], "date": a["date"], "time": a.get("from") or "",
                    "hours": _hours_to(a["date"], a.get("from") or "", cc, now), "place": f"{city}{' ' + a['postcode'] if a.get('postcode') else ''}"
                    f"{' · ' + a['place'] if a.get('place') and a['place'] != city else ''}", "lat": lat, "lon": lon, "country": cc, "geo": geo,
                    "source_kind": "official_list" if official else ("news_reported" if a.get("label") in ("confirmed", "reported") else "news_unconfirmed"),
                    "label": a.get("label", "unconfirmed"), "independent": 1, "disruptive": bool(group), "energy": "energy" in why,
                    "momentum": _momentum(db, org_id, group.group(0) if group else None), "disputed": False, "source": a["source"],
                    "source_url": a.get("source_url"), "event_id": a.get("event_id"), "data_origin": "live", "relevance_0_3": a["relevance"], "relevance_why": a.get("why") or [],
                    "evidence": [{"label": a.get("label", "unconfirmed"), "text": f"{a['source']}: {a['topic'][:160]}"}]})
    out += _activist_announcements(db, org_id, today, days, {c["id"] for c in out}, now)
    out += hazard_candidates(db, now, include_demo)
    if include_demo:
        out += _demo_cases(now)
    return out


def _hazard_candidate(h: dict, now: datetime, synthetic: bool = False) -> dict:
    reg = h["region"]
    hours = (h["starts_at"] - now).total_seconds() / 3600
    line = hz.nearest_line(reg["lat"], reg["lon"])
    return {"id": h["id"], "title": f"{'Scenario demonstration: ' if synthetic else ''}{h['label']} risk {h['pct']} % in {reg['name']}",
            "date": h["starts_at"].date().isoformat(), "time": h["starts_at"].strftime("%H:%M") + " UTC", "hours": hours, "place": reg["name"],
            "lat": reg["lat"], "lon": reg["lon"], "country": reg["country"], "geo": "region", "source_kind": "hazard", "label": "forecast",
            "independent": 1, "disruptive": False, "energy": True, "momentum": 0, "disputed": False, "source": h["source"], "source_url": None, "event_id": None,
            "data_origin": "synthetic" if synthetic else "model", "hazard": h | {"line": line},
            "evidence": [{"label": "forecast", "text": f"{f['factor']}: {f['value']} ({f['rule']}, {f['effect']})"} for f in h["factors"]]}


def hazard_candidates(db: Session, now: datetime, include_demo: bool = True) -> list[dict]:
    """Weather and cascade hazards per region (grid-hazards-v1), as events. Forecast failures are recorded, never fatal."""
    found, err = hz.hazards(db, now)
    out = [_hazard_candidate(h, now) for h in found]
    if include_demo:
        r = hz.icing(-2.5, 97, 11, 1.2)
        reg = next(x for x in hz.REGIONS if x["key"] == "BE-ARD")
        start = now + timedelta(hours=8)
        out.append(_hazard_candidate({"id": "demo-icing-ardennes", "kind": "icing", "label": hz.LABEL["icing"], "region": reg, "pct": r["pct"], "factors": r["factors"],
                                      "peak_at": start + timedelta(hours=3), "starts_at": start, "active_hours": 9,
                                      "source": "Scenario demonstration (synthetic forecast hour, real rule table)"}, now, synthetic=True))
    _HAZARD_STATUS["error"] = err
    return out


_HAZARD_STATUS: dict = {"error": None}


def _site(lat: float | None, lon: float | None) -> dict | None:
    if lat is None or lon is None:
        return None
    net = network()
    b = net.nearest_bus(lat, lon, 150)
    if b is None:
        return None
    bb = net.buses[b]
    return {"bus_id": b, "name": bb["name"], "kv": bb["kv"], "lat": bb["lat"], "lon": bb["lon"], "country": bb.get("country"),
            "km": round(_km(lat, lon, bb["lat"], bb["lon"]), 1)}


def score(c: dict) -> dict:
    """Candidate -> scored alert (likelihood, credibility, confirmation, relevance, severity, routing, actions)."""
    site = _site(c.get("lat"), c.get("lon"))
    km = site["km"] if site else None
    if "relevance_0_3" in c:
        rel, rel_why = c["relevance_0_3"], c["relevance_why"]
    else:
        near = f"{km:.0f} km from substation {site['name']}" if site and km is not None and km <= NEAR_SUBSTATION_KM else None
        rel, rel_why = dfc.relevance(c["title"], near)
    hzd = c.get("hazard")
    if hzd:
        pct = hzd["pct"]
        lk = {"value": pct, "band": "high" if pct >= THRESHOLD else "elevated" if pct >= 50 else "possible" if pct >= 30 else "low", "credibility": "weather model",
              "factors": [{"factor": f["factor"], "points": None, "reason": f"{f['value']}: {f['rule']} -> {f['effect']}"} for f in hzd["factors"]],
              "version": hz.VERSION, "calibrated": False}
        sev = 3 if pct >= THRESHOLD else 2 if pct >= 45 else 1
        sev_why = f"{hzd['label']} chance {pct} % on the lines of {hzd['region']['name']}; {hzd['active_hours']} forecast hour(s) at or above {hz.WARN_PCT} %"
        rel, rel_why = 3, [f"{hzd['label'].lower()} on Elia Group overhead lines"]
    else:
        lk = likelihood(c["source_kind"], independent_sources=c["independent"], disruptive_group=c["disruptive"], momentum=c["momentum"],
                        hours_to_event=c["hours"], disputed=c["disputed"])
        sev, sev_why = severity(km, c["disruptive"], c["energy"])
    office = min(OFFICES, key=lambda o: _km(c["lat"], c["lon"], o["lat"], o["lon"])) if c.get("lat") is not None else None
    return {
        "id": c["id"], "title": c["title"], "date": c["date"], "time": c["time"], "hours_to_event": round(c["hours"], 1), "horizon": horizon(c["hours"]),
        "place": c["place"], "lat": c["lat"], "lon": c["lon"], "country": c["country"], "geo_precision": c["geo"],
        "source": c["source"], "source_url": c["source_url"], "event_id": c["event_id"], "data_origin": c["data_origin"],
        "likelihood": lk, "credibility": lk["credibility"], "confirmation": c["label"], "relevance": {"value": rel, "why": rel_why},
        "severity": {"value": sev, "why": sev_why}, "substation": site,
        "substation_note": None if site is None else (None if site["km"] <= NEAR_SUBSTATION_KM else
                                                      f"No modelled 220-380 kV substation within {NEAR_SUBSTATION_KM:.0f} km; the nearest is shown"),
        "nearest_office": {"name": office["name"], "km": round(_km(c["lat"], c["lon"], office["lat"], office["lon"]), 1)} if office else None,
        "evidence": c["evidence"], "routing": routing(lk["value"], sev, c["hours"]),
        "actions": hazard_actions(hzd["kind"], c["hours"], lk["value"], (hzd.get("line") or {}).get("name")) if hzd
        else actions(c["hours"], lk["value"], sev, site["name"] if site else None),
        "hazard": {"kind": hzd["kind"], "label": hzd["label"], "pct": hzd["pct"], "line": hzd.get("line"), "active_hours": hzd["active_hours"],
                   "peak_at": hzd["peak_at"].isoformat()} if hzd else None,
    }


def board(db: Session, org_id: int, days: int = 7, include_demo: bool = True, now: datetime | None = None) -> dict:
    now = now or utcnow()
    alerts = [score(c) for c in candidates(db, org_id, days, include_demo, now)]
    alerts = [a for a in alerts if a["hours_to_event"] > -12]  # drop events that are over
    alerts.sort(key=lambda a: (-a["likelihood"]["value"], -a["severity"]["value"], a["hours_to_event"]))
    return {
        "version": VERSION, "generated_at": now.isoformat(), "days": days, "threshold": THRESHOLD, "alerts": alerts[:60],
        "counts": {"total": len(alerts), "above_threshold": sum(a["likelihood"]["value"] >= THRESHOLD for a in alerts),
                   "within_24h": sum(a["horizon"] == "within 24 h" for a in alerts), "synthetic": sum(a["data_origin"] == "synthetic" for a in alerts)},
        "calibration": CALIBRATION, "offices": OFFICES,
        "definitions": {
            "likelihood": "0-100 points score (likelihood-v1) that the announced action takes place at the stated place and time. Every factor is listed. "
                          "Not calibrated: read 70+ as strong signals, not as a frequency.",
            "credibility": "How reliable the source type is: official list high, the group's own channel medium-high, news medium, rumour low.",
            "confirmation": "Evidence label: confirmed (official or several independent sources), reported, unconfirmed.",
            "relevance": "0-3 for Elia: energy topic, near a site or office, blockade/direct-action group (demo-forecast-v1 rules).",
            "severity": "0-3: what it could do to Elia if it happens (tactic and distance to a 220-380 kV substation), not how likely it is.",
        },
        "hazards": {"tables": hz.tables(), "forecast_error": _HAZARD_STATUS.get("error")},
        "routing_rule": f"Likelihood >= {THRESHOLD}: WhatsApp to executives, phone call to operational parties (WhatsApp if more than 24 h to act). Below: email, or WhatsApp to operational parties when severity >= 2 and under 6 h to act. Sandbox only.",
    }


def find(db: Session, org_id: int, alert_id: str, include_demo: bool = True) -> dict | None:
    for c in candidates(db, org_id, 14, include_demo):
        if c["id"] == alert_id:
            return score(c)
    return None


# ----------------------------------------------------------------------------------------------- weather and grid

_WX_CACHE: dict[tuple, tuple[float, dict]] = {}


def fetch_weather(lat: float, lon: float, timeout: float = 6.0) -> dict:
    """Hourly 100 m wind speed and solar radiation for the next 48 h at the site (Open-Meteo forecast, no key)."""
    key = (round(lat, 2), round(lon, 2))
    hit = _WX_CACHE.get(key)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    s = get_settings()
    with httpx.Client(timeout=timeout, headers={"User-Agent": s.ingestion_user_agent}) as cl:
        r = cl.get("https://api.open-meteo.com/v1/forecast", params={"latitude": lat, "longitude": lon, "hourly": "wind_speed_100m,shortwave_radiation",
                                                                     "wind_speed_unit": "ms", "forecast_days": 3, "timezone": "UTC"})
        r.raise_for_status()
        j = r.json()
    _WX_CACHE[key] = (time.time(), j)
    return j


def wind_cf(ms: float) -> float:
    """Fleet capacity factor from 100 m wind speed: cut-in 3 m/s, rated 12 m/s, cut-out 25 m/s, 10% losses (assumption)."""
    if ms < 3 or ms > 25:
        return 0.0
    if ms >= 12:
        return 0.9
    return round(0.9 * ((ms - 3) / 9) ** 3, 3)


def solar_cf(wm2: float) -> float:
    """PV capacity factor from global horizontal irradiance: GHI / 1000 W/m2 x 0.8 performance ratio (assumption)."""
    return round(max(0.0, min(1.0, wm2 / 1000 * 0.8)), 3)


def renewable_hours(wx: dict, now: datetime) -> list[dict]:
    h = wx.get("hourly") or {}
    out = []
    for t, w, g in zip(h.get("time") or [], h.get("wind_speed_100m") or [], h.get("shortwave_radiation") or [], strict=False):
        at = datetime.fromisoformat(t).replace(tzinfo=UTC)
        if at < now - timedelta(hours=1) or at > now + timedelta(hours=48) or w is None or g is None:
            continue
        out.append({"at": at.isoformat(), "wind_ms": float(w), "ghi_wm2": float(g), "Wind": wind_cf(float(w)), "Solar": solar_cf(float(g))})
    return out


def _sim_summary(r: dict) -> dict:
    return {"new_overloads": len(r["impact"]["new_overloads"]), "unserved_mw": r["risk"]["unserved_mw"], "islanded_substations": r["risk"]["islanded_substations"],
            "headline": r["impact"]["headline"]}


def grid_impact(alert: dict, db: Session | None = None, duration_hours: float = 12.0, weather_fetcher=None, now: datetime | None = None) -> dict:
    """Worst case: the substation nearest to the event out of service; then the same outage under next-hour and next-day wind/solar."""
    site = alert.get("substation")
    if not site:
        return {"available": False, "reason": "The event has no location, so no substation can be modelled."}
    now = now or utcnow()
    hzd = alert.get("hazard")
    line = (hzd or {}).get("line")
    if line:
        params = {"disruption": "line_outage", "line_id": line["line_id"], "conditions": "normal", "duration_hours": duration_hours}
    else:
        params = {"disruption": "substation_outage", "bus_id": site["bus_id"], "conditions": "normal", "duration_hours": duration_hours}
    base = simulate.run(params, db, top=12)
    hours, wx_error = [], None
    try:
        hours = renewable_hours((weather_fetcher or fetch_weather)(site["lat"], site["lon"]), now)
    except Exception as e:  # weather is optional: the base case still stands
        wx_error = f"Weather forecast unavailable ({type(e).__name__}); typical availability used."
    outlook = []
    if hours:
        nxt = hours[0]
        day = [h for h in hours if h["at"] >= (now + timedelta(hours=12)).isoformat() and h["at"] <= (now + timedelta(hours=36)).isoformat()] or hours
        best = max(day, key=lambda h: h["Wind"] + h["Solar"])
        worst = min(day, key=lambda h: h["Wind"] + h["Solar"])
        for label, h in (("next hour", nxt), ("next day, most wind+solar", best), ("next day, least wind+solar", worst)):
            r = simulate.run(params | {"availability": {"Wind": h["Wind"], "Solar": h["Solar"]}}, db, top=5)
            outlook.append({"case": label, "at": h["at"], "wind_ms": round(h["wind_ms"], 1), "ghi_wm2": round(h["ghi_wm2"]), "wind_cf": h["Wind"],
                            "solar_cf": h["Solar"]} | _sim_summary(r))
    over = base["impact"]["new_overloads"]
    excess = sum(max(0.0, abs(o["risk_mw"]) - (o.get("rating_mw") or 0)) for o in over if o.get("rating_mw"))
    lowest = min(outlook, key=lambda o: (o["new_overloads"], o["unserved_mw"])) if outlook else None
    mitigation = []
    if base["risk"]["unserved_mw"] > 0:
        mitigation.append({"what": "Restore supply to the cut-off load", "detail": f"{base['risk']['unserved_mw']:,.0f} MW is cut off in the model: plan DSO back-feeding "
                           "from neighbouring substations and a mobile transformer; prevention (keeping the site in service) matters most."})
    if excess > 0:
        mitigation.append({"what": "Redispatch to relieve overloads", "detail": f"About {excess:,.0f} MW above typical ratings on {len(over)} line(s): "
                           "reduce generation upstream and raise it downstream (screening estimate, not an optimised redispatch)."})
    elif not over:
        mitigation.append({"what": "No new overloads in the model", "detail": "The rest of the grid carries the rerouted flow within typical ratings."})
    if lowest and outlook:
        mitigation.append({"what": "Use the weather window", "detail": f"Lowest stress in the forecast window: {lowest['case']} ({lowest['at'][:16].replace('T', ' ')} UTC, "
                           f"wind {lowest['wind_ms']} m/s, solar {lowest['ghi_wm2']} W/m2): {lowest['new_overloads']} new overload(s). Schedule switching and "
                           "restoration then; keep reserves for the low-renewable hours."})
    net = network()
    cc = site.get("country") or "BE"
    lost = base["disruption"]["lost_substations"]
    affected: dict[int, dict] = {}
    for b in lost:
        affected[b["bus_id"]] = b | {"role": "out of service (zero flow)"}
    for b in base["risk"].get("islanded") or []:
        affected.setdefault(b["bus_id"], b | {"role": "cut off (islanded): load not served"})
    for r in base["impact"]["new_overloads"] + base["impact"]["largest_flow_changes"][:8]:
        if r.get("out_of_service"):
            continue
        for key in ("from_bus", "to_bus"):
            bid = r.get(key)
            if bid in net.buses and bid not in affected:
                bb = net.buses[bid]
                affected[bid] = {"bus_id": bid, "name": bb["name"], "kv": bb["kv"], "lat": bb["lat"], "lon": bb["lon"],
                                 "role": f"carries rerouted flow ({r['name']}: {r['delta_mw']:+.0f} MW, {r['risk_loading_pct']:.0f}% loading)"}
    lines = [{"name": r.get("name"), "kv": r.get("kv"), "status": "out of service", "base_mw": None, "risk_mw": 0.0, "delta_mw": None,
              "base_loading_pct": None, "risk_loading_pct": 0.0} for r in base["disruption"]["open_branches"] if r.get("kind") == "line"]
    seen = set()
    for r in base["impact"]["new_overloads"] + base["impact"]["largest_flow_changes"]:
        if r.get("out_of_service") or r["id"] in seen:
            continue
        seen.add(r["id"])
        lines.append({"name": r["name"], "kv": r.get("kv"), "status": "overloaded" if r["risk_loading_pct"] > 100 else "more flow" if r["delta_mw"] > 0 else "less flow",
                      "base_mw": r["base_mw"], "risk_mw": r["risk_mw"], "delta_mw": r["delta_mw"], "base_loading_pct": r["base_loading_pct"],
                      "risk_loading_pct": r["risk_loading_pct"]})
    c0 = base["baseline"]["countries"].get(cc) or {}
    load = {"country": cc, "demand_mw": c0.get("demand_mw"), "load_source": c0.get("load_source"),
            "substation_load_mw": round(sum(max(0.0, b.get("net_load_mw") or 0) for b in lost), 1),
            "unserved_mw": base["risk"]["unserved_mw"], "unserved_mwh": base["risk"]["unserved_mwh"],
            "served_after_mw": round((c0.get("demand_mw") or 0) - base["risk"]["unserved_mw"]) if c0.get("demand_mw") else None,
            "definition": "Demand = modelled country load (live latest hour where stored); substation load = net load allocated to the lost substation "
                          "(load-allocation-v1, model estimate); unserved = load on substations cut off from the grid."}
    return {
        "available": True, "engine": simulate.ENGINE, "load": load, "affected_substations": list(affected.values())[:30], "affected_lines": lines[:30], "data_origin": "model", "label": "Model output (dcflow-gridkit-v1), not an Elia measurement",
        "scenario": (f"{hzd['label']}: line {line['name']} ({line['kv']} kV) trips for {duration_hours:g} h: zero flow through it." if line else
                     f"Worst case: {site['name']} ({site['kv']} kV) forced out of service for {duration_hours:g} h: zero flow through it."),
        "substation": site, "duration_hours": duration_hours,
        "result": {"headline": base["impact"]["headline"], "unserved_mw": base["risk"]["unserved_mw"], "unserved_mwh": base["risk"]["unserved_mwh"],
                   "islanded_substations": base["risk"]["islanded_substations"], "new_overloads": over, "largest_flow_changes": base["impact"]["largest_flow_changes"],
                   "value_of_lost_load": base["risk"]["value_of_lost_load"], "open_branches": base["disruption"]["open_branches"]},
        "redispatch_mw": round(excess, 1), "renewable_outlook": outlook, "weather_note": wx_error or ("Open-Meteo forecast at the substation: wind at 100 m and solar "
                                                                                                    "radiation, turned into capacity factors (assumed power curves)."),
        "mitigation": mitigation, "assumptions": base["assumptions"] + [
            ("The hazard is assumed to trip the modelled line nearest to the region's weather point; real exposure depends on the span, conductor and terrain."
             if line else "Worst case: the substation is forced out (intrusion, sabotage or safety shutdown). A peaceful blockade usually leaves it in service."),
            "Wind and solar capacity factors from the site's forecast are applied to every wind and solar plant in the model.",
            "Wind: cut-in 3 m/s, rated 12 m/s, cut-out 25 m/s, 0.9 maximum; solar: GHI/1000 x 0.8."],
        "limitations": base["limitations"],
    }


# ----------------------------------------------------------------------------------------------- costs

COST_ASSUMPTIONS = {
    "guard_eur_h": (45.0, "Private security guard, per hour (planning assumption; replace with Elia's contract rate)"),
    "patrol_vehicle_eur_h": (65.0, "Mobile patrol vehicle with two guards' car costs, per hour (planning assumption)"),
    "technician_eur_h": (90.0, "Elia technician on call or on site, per hour, loaded rate (planning assumption)"),
    "redispatch_eur_mwh": (120.0, "Average redispatch cost per MWh moved (planning assumption; Elia's published redispatch costs vary by year)"),
}


def deployment(hz: str, high: bool) -> dict:
    """Staffing by time left and tier (planning assumption)."""
    if hz == "within 24 h":
        return {"guards": 6 if high else 2, "patrol_vehicles": 2 if high else 1, "technicians": 2 if high else 1, "hours": 24}
    if hz == "1-3 days":
        return {"guards": 4 if high else 2, "patrol_vehicles": 1, "technicians": 1, "hours": 24}
    return {"guards": 0, "patrol_vehicles": 0, "technicians": 0, "hours": 0}


def costs(alert: dict, grid: dict) -> dict:
    """Company cost (security, redispatch) and societal cost (value of lost load), kept apart (``event-cost-v1``)."""
    a = {k: v[0] for k, v in COST_ASSUMPTIONS.items()}
    dep = deployment(alert["horizon"], alert["likelihood"]["value"] >= THRESHOLD)
    sec = dep["hours"] * (dep["guards"] * a["guard_eur_h"] + dep["patrol_vehicles"] * a["patrol_vehicle_eur_h"] + dep["technicians"] * a["technician_eur_h"])
    hours = grid.get("duration_hours", 0) if grid.get("available") else 0
    red_mwh = (grid.get("redispatch_mw") or 0) * hours
    red = red_mwh * a["redispatch_eur_mwh"]
    voll = sum(v["eur"] for v in (grid.get("result") or {}).get("value_of_lost_load") or [])
    return {
        "version": COST_VERSION,
        "company": [
            {"item": "Security deployment (prevention)", "eur": round(sec), "basis": f"{dep['guards']} guards, {dep['patrol_vehicles']} patrol vehicle(s), "
             f"{dep['technicians']} technician(s) for {dep['hours']} h", "when": "spent whether or not the event happens"},
            {"item": "Redispatch if the substation is lost", "eur": round(red), "basis": f"{red_mwh:,.0f} MWh above typical ratings x EUR {a['redispatch_eur_mwh']:.0f}/MWh",
             "when": "only if the worst case happens"},
        ],
        "societal": [{"item": "Value of lost load if the substation is lost", "eur": round(voll),
                      "basis": "Unserved energy x official VoLL (Belgium only, Commission Decision (EU) 2022/639)" if voll else "No unserved energy, or no official VoLL for this country",
                      "when": "only if the worst case happens"}],
        "note": "Company and societal costs are separate views of the same outage and must not be added. Not multiplied by the likelihood, "
                "because the likelihood is not calibrated.",
        "assumptions": [{"key": k, "value": v[0], "definition": v[1]} for k, v in COST_ASSUMPTIONS.items()],
    }


# ----------------------------------------------------------------------------------------------- team reports


def _map(alert: dict, grid: dict) -> dict:
    pts = []
    if alert.get("lat") is not None:
        pts.append({"kind": "event", "name": alert["title"][:80], "lat": alert["lat"], "lon": alert["lon"], "severity": alert["severity"]["value"]})
    if alert.get("substation"):
        s = alert["substation"]
        pts.append({"kind": "substation", "name": f"{s['name']} ({s['kv']} kV) - send the team here", "lat": s["lat"], "lon": s["lon"]})
    for o in OFFICES:
        pts.append({"kind": "office", "name": o["name"], "lat": o["lat"], "lon": o["lon"]})
    lines = []
    if grid.get("available"):
        for r in grid["result"]["open_branches"][:20]:
            if r.get("coords"):
                lines.append({"name": r.get("name"), "coords": r["coords"], "kind": "out"})
        for r in grid["result"]["largest_flow_changes"][:10] + grid["result"]["new_overloads"]:
            if not r.get("out_of_service"):
                lines.append({"name": r["name"], "coords": r["coords"], "kind": "overload" if r["risk_loading_pct"] > 100 else "more", "loading_pct": r["risk_loading_pct"],
                              "delta_mw": r["delta_mw"]})
    return {"points": pts, "lines": lines}


def report(alert: dict, team: str = "all", db: Session | None = None, weather_fetcher=None) -> dict:
    """One evidence base, a view per team. ``team`` in TEAMS or 'all'."""
    grid = grid_impact(alert, db, weather_fetcher=weather_fetcher)
    cost = costs(alert, grid)
    s = alert["substation"]
    when = f"{alert['date']}{' ' + alert['time'] if alert['time'] else ''} ({alert['horizon']}, {alert['hours_to_event']:.0f} h from now)"
    common = {
        "alert_id": alert["id"], "title": alert["title"], "when": when, "place": alert["place"], "data_origin": alert["data_origin"],
        "likelihood": alert["likelihood"], "confirmation": alert["confirmation"], "credibility": alert["credibility"], "relevance": alert["relevance"],
        "severity": alert["severity"], "map": _map(alert, grid), "evidence": alert["evidence"], "calibration": CALIBRATION,
    }
    by_team = {
        "security": {
            "headline": (f"Send line crews to {alert['hazard']['line']['name']} ({alert['hazard']['line']['kv']} kV) in {alert['place']}" if (alert.get("hazard") or {}).get("line")
                         else f"Send the team to {s['name']} ({s['km']} km from the event)" if s else "Location not stated: confirm the place with police first"),
            "deploy_to": s, "parties": alert["routing"]["deliveries"], "actions": [a for a in alert["actions"] if a["team"] in ("security", "site_team", "management")],
            "staffing": deployment(alert["horizon"], alert["likelihood"]["value"] >= THRESHOLD), "nearest_office": alert["nearest_office"],
        },
        "grid_ops": {
            "headline": grid.get("scenario") or grid.get("reason"), "grid": grid, "actions": [a for a in alert["actions"] if a["team"] in ("grid_ops", "site_team")],
        },
        "finance": {
            "headline": f"Prevention EUR {cost['company'][0]['eur']:,}; if the substation is lost: redispatch EUR {cost['company'][1]['eur']:,} (company) "
                        f"and EUR {cost['societal'][0]['eur']:,} value of lost load (societal, separate)",
            "costs": cost, "grid_summary": {k: (grid.get("result") or {}).get(k) for k in ("unserved_mw", "unserved_mwh")} | {"redispatch_mw": grid.get("redispatch_mw")},
        },
        "management": {
            "headline": f"Likelihood {alert['likelihood']['value']} ({alert['likelihood']['band']}, uncalibrated), severity {alert['severity']['value']}/3, {alert['horizon']}",
            "summary": [
                f"{alert['title']} - {alert['place']}, {when}.",
                f"Evidence: {alert['confirmation']} via {alert['source']}; credibility {alert['credibility']}.",
                (f"Worst case on the model: {grid['result']['headline']}" if grid.get("available") else grid.get("reason", "")),
                f"Prevention cost about EUR {cost['company'][0]['eur']:,}; routing: {alert['routing']['tier']} ({alert['routing']['mode']}).",
            ],
            "decisions": ["Approve police request and extra patrols" if alert["likelihood"]["value"] >= THRESHOLD else "Keep watching; no deployment yet",
                          "Agree external communication line" if alert["severity"]["value"] >= 2 else "No external communication needed"],
        },
    }
    teams = TEAMS if team == "all" else (team,)
    rep = {"version": VERSION, "generated_at": utcnow().isoformat(), **common, "source": alert["source"], "teams": {t: by_team[t] for t in teams if t in by_team},
           "routing": alert["routing"], "actions": alert["actions"]}
    rep["paper"] = paper(rep)
    return rep


# ----------------------------------------------------------------------------------------------- report paper


def _eur(v) -> str:
    return f"EUR {v:,.0f}"


def _mw(v) -> str:
    return "-" if v is None else f"{v:,.0f} MW"


def _sgn(v) -> str:
    return "" if v is None else f"{v:+.0f}"


def paper(rep: dict) -> str:
    """The incident report as a printable Markdown paper. Built by rules from the report: no free text is generated."""
    lk, sev = rep["likelihood"], rep["severity"]
    sec, ops, fin, mgt = (rep["teams"].get(t, {}) for t in TEAMS)
    grid = ops.get("grid") or {}
    L = [f"# Incident report: {rep['title']}", ""]
    if rep["data_origin"] == "synthetic":
        L += ["> SCENARIO DEMONSTRATION: synthetic event, not a real announcement.", ""]
    L += [f"Generated {rep['generated_at'][:16].replace('T', ' ')} UTC by GridEye ({VERSION}, {LIKELIHOOD_VERSION}, {ROUTING_VERSION}, {COST_VERSION}). "
          "Rule-based: every number comes from the rules and models named here.", "",
          "## 1. Summary", "",
          "| | |", "|---|---|",
          f"| When | {rep['when']} |", f"| Where | {rep['place']} |",
          f"| Likelihood | {lk['value']}/100 ({lk['band']}, not calibrated) |",
          f"| Confirmation | {rep['confirmation'].upper()} (credibility {rep['credibility']}) |",
          f"| Relevance for Elia | {rep['relevance']['value']}/3 ({'; '.join(rep['relevance']['why']) or 'place only'}) |",
          f"| Severity | {sev['value']}/3 ({sev['why']}) |",
          f"| Routing | {rep['routing']['tier']} ({rep['routing']['mode']}) |", ""]
    L += ["## 2. Why this likelihood", ""] + [f"- {f['factor']}: {'' if f['points'] is None else format(f['points'], '+d') + ' '}({f['reason']})" for f in lk["factors"]] + ["", f"_{rep['calibration']['note']}_", ""]
    L += ["## 3. Evidence", ""] + [f"- [{e['label'].upper()}] {e['text']}" for e in rep["evidence"]] + [""]
    if grid.get("available"):
        ld = grid["load"]
        L += ["## 4. Grid scenario (model output, dcflow-gridkit-v1)", "", grid["scenario"], "", grid["result"]["headline"], "",
              "### Load and consumption", "",
              f"- {ld['country']} demand in the model: {_mw(ld['demand_mw'])} ({ld['load_source']})",
              f"- Load at the lost substation: {_mw(ld['substation_load_mw'])}",
              f"- Unserved: {_mw(ld['unserved_mw'])} ({ld['unserved_mwh']:,.0f} MWh over {grid['duration_hours']:g} h)",
              f"- Served after the outage: {_mw(ld['served_after_mw'])}", "",
              "### Substations affected", "", "| Substation | kV | Effect |", "|---|---|---|"]
        L += [f"| {b['name']} | {b['kv']} | {b['role']} |" for b in grid["affected_substations"]]
        L += ["", "### Transmission lines affected", "", "| Line | kV | Status | Before MW | After MW | Change in |MW| | Loading after |", "|---|---|---|---|---|---|---|"]
        L += [f"| {r['name']} | {r['kv'] or ''} | {r['status']} | {_sgn(r['base_mw'])} | {r['risk_mw']:+.0f} | "
              f"{_sgn(r['delta_mw'])} | {r['risk_loading_pct']:.0f}% |" for r in grid["affected_lines"]]
        if grid["renewable_outlook"]:
            L += ["", "### Next hour and next day with forecast wind and solar", "", "| Case | Time (UTC) | Wind m/s | Solar W/m2 | New overloads | Unserved MW |",
                  "|---|---|---|---|---|---|"]
            L += [f"| {o['case']} | {o['at'][:16].replace('T', ' ')} | {o['wind_ms']} | {o['ghi_wm2']} | {o['new_overloads']} | {o['unserved_mw']:,.0f} |"
                  for o in grid["renewable_outlook"]]
        L += ["", f"_{grid['weather_note']}_", "", "### Mitigation", ""] + [f"- **{m['what']}**: {m['detail']}" for m in grid["mitigation"]] + [""]
    else:
        L += ["## 4. Grid scenario", "", grid.get("reason", "Not available."), ""]
    L += ["## 5. Actions by team", "", f"Time left: {rep['when']}.", "", "| Team | Action | By |", "|---|---|---|"]
    L += [f"| {a['team'].replace('_', ' ')} | {a['do']} | {a['by']} |" for a in rep["actions"]] + [""]
    if sec:
        st = sec["staffing"]
        L += ["## 6. Security: where to send the team", "", sec["headline"] + ".",
              f"Staffing: {st['guards']} guards, {st['patrol_vehicles']} patrol vehicle(s), {st['technicians']} technician(s) for {st['hours']} h.", ""]
    L += ["## 7. Parties and routing", "", "| Party | Channel | Status |", "|---|---|---|"]
    L += [f"| {d['name']} | {d['channel']} | {d['contact']} |" for d in rep["routing"]["deliveries"]] + ["", f"_{rep['routing']['note']}_", ""]
    if fin:
        c = fin["costs"]
        L += ["## 8. Finance", "", "| Cost | EUR | Basis | When |", "|---|---|---|---|"]
        L += [f"| Company: {x['item']} | {x['eur']:,} | {x['basis']} | {x['when']} |" for x in c["company"]]
        L += [f"| Societal: {x['item']} | {x['eur']:,} | {x['basis']} | {x['when']} |" for x in c["societal"]]
        L += ["", f"_{c['note']}_", ""] + [f"- {a['definition']}: {a['value']:g}" for a in c["assumptions"]] + [""]
    if mgt:
        L += ["## 9. Management decisions", ""] + [f"- {d}" for d in mgt["decisions"]] + [""]
    if grid.get("available"):
        L += ["## Assumptions and limits", ""] + [f"- {a}" for a in grid["assumptions"] + grid["limitations"]]
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------------------------- dispatch (sandbox)


def dispatch(db: Session, alert: dict, by: str) -> dict:
    """Record the deliveries the routing asks for, as SIMULATED. Nothing is sent; live mode is not implemented here."""
    now = utcnow()
    rows = [{"at": now.isoformat(), "alert_id": alert["id"], "title": alert["title"][:200], "party": d["key"], "party_name": d["name"], "channel": d["channel"],
             "status": "simulated", "mode": "sandbox", "likelihood": alert["likelihood"]["value"], "by": by,
             "text": (f"[GridEye {'CALL' if d['channel'] == 'call' else 'WHATSAPP' if d['channel'] == 'whatsapp' else 'EMAIL'}] {alert['title'][:120]} - {alert['place']} {alert['date']} {alert['time']}. "
                      f"Likelihood {alert['likelihood']['value']} (uncalibrated), severity {alert['severity']['value']}/3, {alert['confirmation'].upper()}. "
                      f"First action: {alert['actions'][0]['do'] if alert['actions'] else 'watch'}.")}
            for d in alert["routing"]["deliveries"]]
    run = MarketIngestRun(source=OUTBOX_SOURCE, status="success", points=len(rows), detail=rows, finished_at=now)
    db.add(run)
    db.commit()
    return {"mode": "sandbox", "deliveries": rows, "note": "Simulated only: no message, call or email was sent."}


def outbox(db: Session, limit: int = 50) -> list[dict]:
    out: list[dict] = []
    for r in db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == OUTBOX_SOURCE).order_by(desc(MarketIngestRun.id)).limit(20)):
        out += r.detail or []
    return out[:limit]


__all__ = ["VERSION", "THRESHOLD", "board", "find", "report", "dispatch", "outbox", "likelihood", "routing", "actions", "severity", "grid_impact", "costs",
           "wind_cf", "solar_cf", "paper"]
