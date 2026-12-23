"""Weather hazards, stored outages, and the notification log and channels of the signed-in person, for the web app."""

from __future__ import annotations

import logging

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..alerts.engine import DEFAULT_CHANNELS
from ..auth.access import Principal
from ..core.clock import utcnow
from ..core.models import Alert, Event, GridOutage, Notification, NotificationDelivery, UserPreference
from ..risk import hazards as hz
from ..risk.event_alerts import HAZARD_ACTIONS, THRESHOLD
from .events import iso, origin
from .ids import encode

log = logging.getLogger(__name__)

LOG_PAGE_SIZE = 50
#: Channels that a person can switch off. The in-app message is always stored (alerts/engine.py).
SWITCHES = ("web_push", "email", "sms")


def _europe_forecast() -> list[dict]:
    return hz.fetch_forecast(regions=hz.EUROPE_POINTS)


def weather(db: Session, fetcher=None, europe_fetcher=None) -> dict:
    """The weather hazards of the next 72 h (grid-hazards-v1): a rule-based chance from the forecast, not an observation.

    The regions of the Elia Group have every warning. The rest of Europe (europe-v1) has only the strong ones, as context on the map:
    never a pop-up, and no first actions, because the actions are those of the Elia Group."""
    now = utcnow()
    base = {"version": hz.VERSION, "dataOrigin": "model", "sources": ["Open-Meteo hourly forecast"]}
    try:
        rows = hz.weather_hazards((fetcher or hz.fetch_forecast)(), now)
    except Exception:  # the forecast is optional: the page says that it is not there
        return base | {"generatedAt": None, "status": "not_run", "items": []}
    try:
        europe = hz.weather_hazards((europe_fetcher or _europe_forecast)(), now, hz.EUROPE_POINTS)
        rows += [h | {"context": True} for h in europe if h["pct"] >= hz.EUROPE_WARN_PCT]
    except Exception as e:  # the Elia Group forecast is there: show it, and say what is missing
        log.warning("Weather forecast for the rest of Europe not available: %s", type(e).__name__)
        base["sources"] = [*base["sources"], "Rest of Europe: not available now"]
    items = []
    for h in rows:
        context = h.get("context", False)
        act = h["pct"] >= THRESHOLD and not context
        items.append({
            "id": h["id"], "kind": h["kind"], "label": h["label"], "place": h["region"]["name"], "country": h["region"]["country"], "lat": h["region"]["lat"],
            "lon": h["region"]["lon"], "day": f"{h['peak_at']:%Y-%m-%d}", "pct": h["pct"], "models": {}, "validation": "unconfirmed",
            "show": "popup" if act else "map",
            "sop": {"level": "Act" if act else "Prepare", "ruleId": hz.VERSION, "rule": "; ".join(f"{f['factor']} {f['value']}: {f['effect']}" for f in h["factors"]),
                    "firstActions": [] if context else HAZARD_ACTIONS.get(h["kind"], [])}})
    return base | {"generatedAt": iso(now), "status": "ok", "items": items}


def outages(db: Session) -> dict:
    """The stored outages that cover this moment. The web app looks up their place on its grid layers."""
    now = utcnow()
    rows = db.scalars(select(GridOutage).where(GridOutage.status == "active", GridOutage.start_at <= now, GridOutage.end_at > now)).all()
    sources = db.execute(select(GridOutage.source, func.max(GridOutage.updated_at), func.bool_or(GridOutage.data_origin == "live"))
                         .group_by(GridOutage.source).order_by(GridOutage.source)).all()
    return {
        "at": iso(now),
        "sources": [{"id": s, "asOf": iso(at), "live": bool(live)} for s, at, live in sources],
        "rows": [{"kind": o.kind, "outageType": o.outage_type, "zone": o.zone, "assetName": o.asset_name, "assetEic": o.asset_eic, "psrType": o.psr_type, "fuel": o.fuel,
                  "locationText": o.location, "nominalMw": o.nominal_mw, "minAvailableMw": o.min_available_mw, "startAt": iso(o.start_at), "endAt": iso(o.end_at),
                  "reasonText": o.reason_text, "source": o.source} for o in rows],
    }


_KIND = {"alert": "event_alert", "briefing": "digest"}
_STATUS = {"delivered": "sent", "simulated": "recorded"}


def notification_log(db: Session, p: Principal, page: int) -> dict:
    """The messages to the signed-in person, one row for each channel, newest first."""
    mine = (Notification.org_id == p.org_id, Notification.employee_id == p.employee_id)
    rows = db.execute(select(NotificationDelivery, Notification, Event.data_origin).join(Notification, Notification.id == NotificationDelivery.notification_id)
                      .join(Alert, Alert.id == Notification.alert_id, isouter=True).join(Event, Event.id == Alert.event_id, isouter=True).where(*mine)
                      .order_by(desc(NotificationDelivery.attempted_at), desc(NotificationDelivery.id)).limit(LOG_PAGE_SIZE).offset((page - 1) * LOG_PAGE_SIZE)).unique().all()
    total = db.scalar(select(func.count()).select_from(NotificationDelivery).join(Notification, Notification.id == NotificationDelivery.notification_id).where(*mine)) or 0
    return {"items": [{"id": encode("delivery", d.id), "createdAt": iso(d.attempted_at), "channel": d.channel, "kind": _KIND.get(n.kind, "other"),
                       "level": n.priority if n.kind == "alert" else None, "subject": n.title, "subjectOrigin": origin(o) if o else None,
                       "status": _STATUS.get(d.status, "failed"), "error": None if d.status in _STATUS else (d.detail or None)} for d, n, o in rows],
            "page": page, "pageSize": LOG_PAGE_SIZE, "total": total}


def _channels(pref: UserPreference | None) -> dict[str, list[str]]:
    stored = {k: v for k, v in ((pref.channels if pref else None) or {}).items() if k in DEFAULT_CHANNELS and isinstance(v, list)}
    return {k: list(stored.get(k, v)) for k, v in DEFAULT_CHANNELS.items()}


def channel_settings(db: Session, p: Principal) -> dict:
    channels = _channels(db.get(UserPreference, p.employee_id))
    return {"channels": [{"id": c, "enabled": any(c in v for v in channels.values())} for c in SWITCHES]}


def set_channel(db: Session, p: Principal, channel: str, enabled: bool) -> dict:
    """Off removes the channel from every priority; on puts it back for the priorities that use it by default."""
    pref = db.get(UserPreference, p.employee_id) or UserPreference(employee_id=p.employee_id)
    out = {}
    for priority, listed in _channels(pref).items():
        rest = [c for c in listed if c != channel]
        out[priority] = [*rest, channel] if enabled and (channel in listed or channel in DEFAULT_CHANNELS[priority]) else rest
    pref.channels = out
    db.add(pref)
    db.flush()
    return channel_settings(db, p)
