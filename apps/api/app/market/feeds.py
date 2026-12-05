"""Additional public data feeds, each refreshed on its own interval within the refresh time budget.

A feed fetches one payload, parses it into the same ``Parsed`` series/points shape as the market
data and is stored with ``service.store``; every run is recorded as a ``MarketIngestRun`` with
``source = <feed key>``. Feeds that need a key stay off until the key is set, and say so.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import MarketIngestRun
from ..core.settings import get_settings
from .energy_charts import Parsed, Point, SeriesDef


def client(timeout: float = 20) -> httpx.Client:
    return httpx.Client(timeout=timeout, headers={"User-Agent": get_settings().ingestion_user_agent}, follow_redirects=True)


@dataclass
class Feed:
    key: str
    label: str
    every: timedelta
    fetch: Callable[[], object]
    parse: Callable[[object], Parsed]
    needs: str | None = None  # settings attribute that must be set (an API key)

    def configured(self) -> bool:
        return not self.needs or bool(getattr(get_settings(), self.needs, None))


# --- Weather: Open-Meteo forecast API (ECMWF IFS and other models) --------------------------

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
WX_ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"
WX_LICENSE = "Open-Meteo data CC BY 4.0; the free API is for non-commercial use (GRIDEYE is a non-commercial hackathon prototype)."
#: point key -> (country, label, lat, lon). One onshore point per zone plus the Belgian offshore zone.
WX_POINTS = {
    "be": ("BE", "Belgium (central)", 50.64, 4.67), "be_offshore": ("BE", "Belgian offshore zone", 51.6, 2.9),
    "nl": ("NL", "Netherlands (central)", 52.25, 5.6), "de": ("DE", "Germany (central)", 51.1, 10.2),
    "fr": ("FR", "France (central)", 46.6, 2.4), "gb": ("GB", "Great Britain (central)", 52.8, -1.6),
}
WX_VARS = {
    "temperature_2m": ("temperature", "Air temperature, 2 m", "°C"),
    "wind_speed_100m": ("wind100", "Wind speed at 100 m (hub height)", "km/h"),
    "shortwave_radiation": ("solar_radiation", "Solar radiation (shortwave)", "W/m²"),
    "cloud_cover": ("cloud_cover", "Cloud cover", "%"),
}


def fetch_weather() -> list[dict]:
    pts = list(WX_POINTS.values())
    params = {"latitude": ",".join(str(p[2]) for p in pts), "longitude": ",".join(str(p[3]) for p in pts), "hourly": ",".join(WX_VARS),
              "past_days": 2, "forecast_days": 4, "timezone": "UTC", "timeformat": "unixtime", "wind_speed_unit": "kmh"}
    with client() as c:
        r = c.get(OPEN_METEO, params=params)
        r.raise_for_status()
        body = r.json()
    return body if isinstance(body, list) else [body]


def parse_weather(payload: list[dict]) -> Parsed:
    points, series = [], {}
    for (key, (country, label, _lat, _lon)), loc in zip(WX_POINTS.items(), payload, strict=False):
        hourly = loc.get("hourly") or {}
        times = hourly.get("time") or []
        for var, (suffix, vlabel, unit) in WX_VARS.items():
            sd = series.setdefault(f"{key}.{var}", SeriesDef(f"wx.{key}.{suffix}", country, f"open-meteo:{var}", f"{vlabel}, {label}", "weather", suffix, unit, "open-meteo", WX_ATTRIBUTION))
            for t, v in zip(times, hourly.get(var) or [], strict=False):
                if v is not None:
                    points.append(Point(sd, datetime.fromtimestamp(int(t), UTC), float(v), 60))
    return Parsed(points, list(series.values()), [], license_note=WX_LICENSE)


# --- Flow-based market coupling: JAO Core publication tool -----------------------------------
# Endpoints follow the public tool's own web service (publicationtool.jao.eu/core/api); the response
# shape is read defensively because its documentation is rendered in the browser only.

JAO = "https://publicationtool.jao.eu/core/api/data"
JAO_ATTRIBUTION = "JAO Core publication tool (publicationtool.jao.eu), Core flow-based day-ahead market coupling"


def _jao_rows(body) -> list[dict]:
    if isinstance(body, dict):
        for k in ("data", "Data", "items"):
            if isinstance(body.get(k), list):
                return body[k]
        return []
    return body if isinstance(body, list) else []


def _jao_time(row: dict) -> datetime | None:
    for k, v in row.items():
        if "utc" in k.lower() and isinstance(v, str) and v[:2] == "20":
            return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(UTC)
    return None


def fetch_jao() -> dict:
    """One business day per request (the publication tool rejects long ranges): yesterday, today and tomorrow."""
    today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    out: dict = {"maxNetPos": [], "shadowPrices": [], "errors": []}
    with client(15) as c:
        for d in (-1, 0, 1):
            frm, to = today + timedelta(days=d), today + timedelta(days=d + 1)
            params = {"FromUtc": frm.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "ToUtc": to.strftime("%Y-%m-%dT%H:%M:%S.000Z")}
            for name in ("maxNetPos", "shadowPrices"):
                # shadowPrices is paged and rejects requests without a page size ("Take must be provided").
                r = c.get(f"{JAO}/{name}", params=params | ({"Skip": 0, "Take": 50000} if name == "shadowPrices" else {}))
                if r.status_code >= 400:
                    out["errors"].append(f"{name} {frm:%Y-%m-%d}: HTTP {r.status_code} {r.text[:150]}")
                    continue
                out[name] += _jao_rows(r.json())
    if not out["maxNetPos"] and not out["shadowPrices"]:
        raise RuntimeError("; ".join(out["errors"])[:280] or "JAO returned no rows")
    return out


def parse_jao(payload: dict) -> Parsed:
    """Belgian min/max net position per hour, and per hour the number of binding constraints (CNECs) and their
    highest shadow price, with the Belgian (Elia) ones counted separately."""
    from collections import defaultdict

    def sd(key, label, unit, group):
        return SeriesDef(key, "BE", "jao-core", label, "congestion", group, unit, "jao-core", JAO_ATTRIBUTION)

    s_min, s_max = sd("be.jao.min_net_pos", "Core flow-based min net position, Belgium", "MW", "min_net_pos"), sd("be.jao.max_net_pos", "Core flow-based max net position, Belgium", "MW", "max_net_pos")
    s_n, s_be = sd("be.jao.binding_cnecs", "Binding Core constraints (all TSOs)", "count", "binding_cnecs"), sd("be.jao.binding_cnecs_elia", "Binding Core constraints operated by Elia", "count", "binding_cnecs_elia")
    s_sp = sd("be.jao.max_shadow_price", "Highest shadow price of a binding Core constraint", "EUR/MW", "max_shadow_price")
    pts, skipped = [], []
    for row in payload.get("maxNetPos") or []:
        t = _jao_time(row)
        lo = next((v for k, v in row.items() if k.lower() in ("minbe", "min_be", "be_min")), None)
        hi = next((v for k, v in row.items() if k.lower() in ("maxbe", "max_be", "be_max")), None)
        if t and lo is not None:
            pts.append(Point(s_min, t, float(lo), 60))
        if t and hi is not None:
            pts.append(Point(s_max, t, float(hi), 60))
    if payload.get("maxNetPos") and not pts:
        skipped.append(f"maxNetPos fields not recognised: {sorted(payload['maxNetPos'][0])[:12]}")
    per: dict[datetime, dict] = defaultdict(lambda: {"n": 0, "be": 0, "sp": 0.0})
    for row in payload.get("shadowPrices") or []:
        t = _jao_time(row)
        if not t:
            continue
        sp = next((row[k] for k in row if k.lower() in ("shadowprice", "shadow_price")), None)
        tso = str(next((row[k] for k in row if k.lower() == "tso"), "") or "")
        slot = per[t]
        slot["n"] += 1
        slot["be"] += 1 if "elia" in tso.lower() or tso.upper().startswith("BE") else 0
        if sp is not None:
            slot["sp"] = max(slot["sp"], float(sp))
    for t, v in per.items():
        pts += [Point(s_n, t, v["n"], 60), Point(s_be, t, v["be"], 60), Point(s_sp, t, v["sp"], 60)]
    if payload.get("shadowPrices") and not per:
        skipped.append(f"shadowPrices fields not recognised: {sorted(payload['shadowPrices'][0])[:12]}")
    skipped += payload.get("errors") or []
    return Parsed(pts, [s_min, s_max, s_n, s_be, s_sp], skipped, license_note="JAO publication tool data; reuse terms not stated on the tool, attribution to JAO and the Core TSOs.")


# --- Gas: ENTSOG Transparency Platform, Belgian (Fluxys) physical flows -----------------------

ENTSOG = "https://transparency.entsog.eu/api/v1/operationalDatas"
ENTSOG_ATTRIBUTION = "ENTSOG Transparency Platform (transparency.entsog.eu), Fluxys Belgium physical flows"
FLUXYS = "BE-TSO-0001"


def fetch_entsog() -> list[dict]:
    today = utcnow().date()
    params = {"indicator": "Physical Flow", "periodType": "day", "operatorKey": FLUXYS, "from": str(today - timedelta(days=10)), "to": str(today),
              "timezone": "WET", "limit": -1, "includeExemptions": 0}
    with client(40) as c:
        r = c.get(ENTSOG, params=params)
        r.raise_for_status()
        body = r.json()
    if isinstance(body, dict):
        return next((v for k, v in body.items() if k.lower().startswith("operational") and isinstance(v, list)), [])
    return body or []


def parse_entsog(rows: list[dict]) -> Parsed:
    """Daily Belgian gas entry and exit (GWh/d, from kWh/d), and LNG send-out at Zeebrugge."""
    from collections import defaultdict

    def sd(key, label, group):
        return SeriesDef(key, "BE", "entsog:Physical Flow", label, "gas", group, "GWh/d", "entsog", ENTSOG_ATTRIBUTION)

    s_in, s_out, s_lng = sd("be.gas.entry", "Gas entering the Belgian network", "entry"), sd("be.gas.exit", "Gas leaving the Belgian network", "exit"), sd("be.gas.lng_zeebrugge", "LNG send-out at Zeebrugge", "lng")
    tot: dict[tuple[str, datetime], float] = defaultdict(float)
    units = set()
    for r in rows:
        v, start, d = r.get("value"), r.get("periodFrom"), str(r.get("directionKey") or "").lower()
        if v is None or not start or d not in ("entry", "exit"):
            continue
        unit = str(r.get("unit") or "kWh/d")
        units.add(unit)
        scale = 1e-6 if unit.lower().startswith("kwh") else 1e-3 if unit.lower().startswith("mwh") else 1.0
        t = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        t = (t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        gwh = float(v) * scale
        tot[(d, t)] += gwh
        if d == "entry" and "lng" in str(r.get("pointLabel") or "").lower():
            tot[("lng", t)] += gwh
    series = {"entry": s_in, "exit": s_out, "lng": s_lng}
    pts = [Point(series[k], t, round(v, 2), 1440) for (k, t), v in sorted(tot.items(), key=lambda kv: kv[0][1])]
    return Parsed(pts, list(series.values()), [f"units: {', '.join(sorted(units))}"] if units else [], license_note="ENTSOG Transparency Platform data (public); no licence text published with the API.")


def _fluvius_fetch():
    from . import fluvius

    return fluvius.fetch()


def _fluvius_parse(payload):
    from . import fluvius

    return fluvius.parse(payload)


FEEDS: list[Feed] = [
    Feed("jao-core", "Flow-based congestion on Belgian borders (JAO Core)", timedelta(hours=6), fetch_jao, parse_jao),
    Feed("entsog", "Belgian gas flows (ENTSOG)", timedelta(hours=12), fetch_entsog, parse_entsog),
    Feed("open-meteo", "Weather forecasts (Open-Meteo)", timedelta(hours=3), fetch_weather, parse_weather),
    Feed("fluvius", "Batteries, local generation and EV chargers on the Flemish distribution grid (Fluvius)", timedelta(hours=24), _fluvius_fetch, _fluvius_parse),
]


def last_run(db: Session, key: str) -> MarketIngestRun | None:
    return db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == key).order_by(desc(MarketIngestRun.id)).limit(1)).first()


def due(db: Session, feed: Feed, now: datetime | None = None) -> bool:
    if not feed.configured():
        return False
    last = last_run(db, feed.key)
    now = now or utcnow()
    if not last or not last.started_at:
        return True
    # A failed run is retried after an hour rather than the full interval.
    wait = feed.every if last.status in ("success", "partial") else min(feed.every, timedelta(hours=1))
    return now - last.started_at >= wait - timedelta(minutes=5)


def run(db: Session, feed: Feed) -> MarketIngestRun:
    from .service import store

    r = MarketIngestRun(source=feed.key)
    db.add(r)
    db.flush()
    t0 = time.monotonic()
    try:
        parsed = feed.parse(feed.fetch())
        with db.begin_nested():
            r.points = store(db, parsed)
        r.status = "success"
        r.detail = [{"feed": feed.key, "series": len(parsed.series), "points": r.points, "seconds": round(time.monotonic() - t0, 1), "skipped": parsed.skipped[:20]}]
    except Exception as e:  # recorded, never fatal to the refresh
        r.status, r.error, r.detail = "failed", f"{type(e).__name__}: {e}"[:300], []
    r.finished_at = utcnow()
    db.commit()
    return r


def refresh_due(db: Session, deadline: float) -> list[dict]:
    """Run every due feed while ``time.monotonic()`` is before ``deadline``; report the rest as deferred."""
    out = []
    for feed in FEEDS:
        if not feed.configured():
            continue
        if not due(db, feed):
            continue
        if time.monotonic() > deadline:
            out.append({"feed": feed.key, "status": "deferred"})
            continue
        r = run(db, feed)
        out.append({"feed": feed.key, "status": r.status, "points": r.points, "error": r.error})
    return out


def status(db: Session) -> list[dict]:
    out = []
    for f in FEEDS:
        last = last_run(db, f.key)
        out.append({"key": f.key, "label": f.label, "configured": f.configured(), "needs": f.needs, "every_hours": f.every.total_seconds() / 3600,
                    "last_status": last.status if last else None, "last_at": last.started_at.isoformat() if last and last.started_at else None,
                    "points": last.points if last else None, "error": last.error if last else None})
    return out


_ = timedelta  # re-exported for feed modules
