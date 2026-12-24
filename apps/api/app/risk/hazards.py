"""Weather and system hazards for overhead lines, per region (``grid-hazards-v1``). Rule-based and transparent.

Every rule turns a forecast (Open-Meteo, hourly, next 72 h) or a grid signal into a chance 0-95 % that the hazard
damages or trips lines in the region. The numbers are planning rules, not a fitted model: the tables are shown with
every warning so an engineer can check and change them.

Icing (wet snow / rime / freezing rain on conductors, the cause of e.g. the 2005 Münsterland pylon collapses):
    base chance by temperature band (°C):   0 to -1: 10   -1 to -3: 30   -3 to -5: 50   below -5: 35 (drier snow sticks less)
    x humidity:  RH >= 95 %: 1.5   85-95: 1.2   75-85: 0.8   below 75 %: off (too dry for accretion)
    x wind:      >= 10 m/s: 1.3 (more accretion and galloping)   5-10: 1.1   below 5: 1.0
    + 15 if precipitation or snowfall is forecast in the same hour
    The algorithm only switches on in a region when the temperature is at or below 0 °C and RH >= 75 %.

Other causes covered: storm gusts (conductor clash, trees, pylon damage), wildfire weather (smoke and heat trip
lines; the line is switched off near an active fire), heat (sag and derating), and a cascade from a neighbouring
blackout or forced cross-border outage (ENTSO-E forced transmission outages + news of a blackout next door).
Each warning becomes an event in ``event_alerts`` and is simulated on the grid model as the nearest line out.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Event, GridOutage
from ..core.settings import get_settings
from ..infra.network import _km, network

VERSION = "grid-hazards-v1"

#: Regions of the Elia Group (Elia in Belgium, 50Hertz in north-east Germany): a weather point each.
REGIONS = [
    {"key": "BE-COAST", "name": "West Flanders coast", "country": "BE", "lat": 51.20, "lon": 3.00},
    {"key": "BE-ANT", "name": "Antwerp and port", "country": "BE", "lat": 51.25, "lon": 4.40},
    {"key": "BE-BRU", "name": "Brussels and Flemish Brabant", "country": "BE", "lat": 50.85, "lon": 4.45},
    {"key": "BE-LIM", "name": "Limburg", "country": "BE", "lat": 50.95, "lon": 5.40},
    {"key": "BE-HAI", "name": "Hainaut", "country": "BE", "lat": 50.45, "lon": 4.10},
    {"key": "BE-LIE", "name": "Liège and the Eifel border", "country": "BE", "lat": 50.45, "lon": 5.90},
    {"key": "BE-ARD", "name": "Ardennes (Luxembourg province)", "country": "BE", "lat": 49.95, "lon": 5.45},
    {"key": "DE-BER", "name": "Berlin", "country": "DE", "lat": 52.52, "lon": 13.40},
    {"key": "DE-BB", "name": "Brandenburg", "country": "DE", "lat": 52.40, "lon": 13.90},
    {"key": "DE-MV", "name": "Mecklenburg-Vorpommern", "country": "DE", "lat": 53.85, "lon": 12.70},
    {"key": "DE-HH", "name": "Hamburg", "country": "DE", "lat": 53.55, "lon": 10.00},
    {"key": "DE-SN", "name": "Saxony (Erzgebirge)", "country": "DE", "lat": 50.65, "lon": 13.20},
    {"key": "DE-ST", "name": "Saxony-Anhalt", "country": "DE", "lat": 51.95, "lon": 11.70},
    {"key": "DE-TH", "name": "Thuringia (Thuringian Forest)", "country": "DE", "lat": 50.65, "lon": 10.80},
]

#: One to five weather points for each country of the rest of Europe (europe-v1), for the map only. They are not in ``REGIONS``,
#: because each hazard of a region becomes an event alert for the Elia Group.
EUROPE_POINTS = [{"key": k, "name": name, "country": cc, "lat": lat, "lon": lon} for k, name, cc, lat, lon in [
    ("EU-AT-W", "Vienna", "AT", 48.21, 16.37), ("EU-AT-T", "Tyrol (Innsbruck)", "AT", 47.27, 11.39), ("EU-CH-N", "Zurich", "CH", 47.38, 8.54),
    ("EU-CZ-P", "Prague", "CZ", 50.08, 14.44), ("EU-CZ-M", "Moravia (Brno)", "CZ", 49.20, 16.61), ("EU-PL-C", "Warsaw", "PL", 52.23, 21.01),
    ("EU-PL-N", "Pomerania (Gdansk)", "PL", 54.35, 18.65), ("EU-PL-S", "Upper Silesia (Katowice)", "PL", 50.26, 19.02),
    ("EU-SK", "Central Slovakia (Zilina)", "SK", 49.22, 18.74), ("EU-HU", "Budapest", "HU", 47.50, 19.04), ("EU-SI", "Ljubljana", "SI", 46.05, 14.51),
    ("EU-HR-N", "Zagreb", "HR", 45.81, 15.98), ("EU-HR-S", "Dalmatia (Split)", "HR", 43.51, 16.44), ("EU-BA", "Sarajevo", "BA", 43.86, 18.41),
    ("EU-RS", "Belgrade", "RS", 44.79, 20.45), ("EU-ME", "Podgorica", "ME", 42.44, 19.26), ("EU-MK", "Skopje", "MK", 42.00, 21.43),
    ("EU-AL", "Tirana", "AL", 41.33, 19.82), ("EU-XK", "Pristina", "XK", 42.66, 21.17), ("EU-BG", "Sofia", "BG", 42.70, 23.32),
    ("EU-RO-S", "Bucharest", "RO", 44.43, 26.10), ("EU-RO-N", "Transylvania (Cluj)", "RO", 46.77, 23.60), ("EU-MD", "Chisinau", "MD", 47.01, 28.86),
    ("EU-GR-S", "Athens", "GR", 37.98, 23.73), ("EU-GR-N", "Thessaloniki", "GR", 40.64, 22.94), ("EU-UA-W", "Lviv", "UA", 49.84, 24.03),
    ("EU-UA-C", "Kyiv", "UA", 50.45, 30.52), ("EU-UA-S", "Odesa", "UA", 46.48, 30.73), ("EU-IT-N", "Milan", "IT", 45.46, 9.19),
    ("EU-IT-C", "Rome", "IT", 41.90, 12.50), ("EU-IT-S", "Naples", "IT", 40.85, 14.27), ("EU-IT-I", "Sicily (Palermo)", "IT", 38.12, 13.36),
    ("EU-ES-C", "Madrid", "ES", 40.42, -3.70), ("EU-ES-E", "Catalonia (Barcelona)", "ES", 41.39, 2.17), ("EU-ES-S", "Andalusia (Seville)", "ES", 37.39, -5.99),
    ("EU-ES-N", "Galicia (A Coruna)", "ES", 43.36, -8.41), ("EU-PT-N", "Porto", "PT", 41.15, -8.61), ("EU-PT-S", "Lisbon", "PT", 38.72, -9.14),
    ("EU-FR-N", "Paris region", "FR", 48.86, 2.35), ("EU-FR-W", "Brittany (Rennes)", "FR", 48.11, -1.68), ("EU-FR-SW", "Toulouse", "FR", 43.60, 1.44),
    ("EU-FR-SE", "Rhone valley (Lyon)", "FR", 45.76, 4.84), ("EU-FR-M", "Provence (Marseille)", "FR", 43.30, 5.37), ("EU-NL", "Amsterdam", "NL", 52.37, 4.90),
    ("EU-DE-W", "Ruhr area (Dortmund)", "DE", 51.51, 7.47), ("EU-DE-S", "Bavaria (Munich)", "DE", 48.14, 11.58), ("EU-LU", "Luxembourg", "LU", 49.61, 6.13),
    ("EU-GB-S", "London", "GB", 51.51, -0.13), ("EU-GB-M", "Manchester", "GB", 53.48, -2.24), ("EU-GB-N", "Scotland (Glasgow)", "GB", 55.86, -4.25),
    ("EU-IE", "Dublin", "IE", 53.35, -6.26), ("EU-IE-W", "West of Ireland (Galway)", "IE", 53.27, -9.05), ("EU-DK-W", "Jutland (Aarhus)", "DK", 56.16, 10.20),
    ("EU-DK-E", "Copenhagen", "DK", 55.68, 12.57), ("EU-NO-S", "Oslo", "NO", 59.91, 10.75), ("EU-NO-W", "Bergen", "NO", 60.39, 5.32),
    ("EU-NO-M", "Trondheim", "NO", 63.43, 10.40), ("EU-SE-S", "Malmo", "SE", 55.60, 13.00), ("EU-SE-C", "Stockholm", "SE", 59.33, 18.07),
    ("EU-SE-N", "Lulea", "SE", 65.58, 22.15), ("EU-FI-S", "Helsinki", "FI", 60.17, 24.94), ("EU-FI-N", "Oulu", "FI", 65.01, 25.47),
    ("EU-EE", "Tallinn", "EE", 59.44, 24.75), ("EU-LV", "Riga", "LV", 56.95, 24.11), ("EU-LT", "Vilnius", "LT", 54.69, 25.28),
    ("EU-IS", "Reykjavik", "IS", 64.15, -21.94),
]]
EUROPE_WARN_PCT = 70  # outside the Elia Group the map shows only the strong warnings

ICING_TEMP = [(-1.0, 10, "0 to -1 °C"), (-3.0, 30, "-1 to -3 °C"), (-5.0, 50, "-3 to -5 °C"), (-99.0, 35, "below -5 °C (drier snow sticks less)")]
ICING_RH = [(95, 1.5, "RH >= 95 %"), (85, 1.2, "RH 85-95 %"), (75, 0.8, "RH 75-85 %")]
ICING_WIND = [(10, 1.3, ">= 10 m/s"), (5, 1.1, "5-10 m/s"), (0, 1.0, "< 5 m/s")]
WARN_PCT = 25  # a hazard at or above this chance becomes a warning

#: What GridEye covers for each cause of line failure, and how it is simulated.
COVERAGE = [
    {"cause": "Icing (wet snow, rime, freezing rain)", "rule": "temperature band x humidity x wind + precipitation", "data": "Open-Meteo hourly forecast",
     "simulated": "nearest line out (DC load flow)", "status": "covered"},
    {"cause": "Storm gusts (conductor clash, trees, pylons)", "rule": "gusts >= 20 m/s: 30 %, >= 25: 55 %, >= 30: 80 %", "data": "Open-Meteo gusts",
     "simulated": "nearest line out", "status": "covered"},
    {"cause": "Wildfire near a line", "rule": "hot, dry and windy: T >= 28 °C, RH <= 30 %, wind >= 6 m/s", "data": "Open-Meteo (fire weather proxy)",
     "simulated": "nearest line switched off", "status": "covered (weather proxy; no satellite fire feed yet)"},
    {"cause": "Heat (sag, derating)", "rule": "T >= 32 °C: 25 %, >= 35 °C: 45 %", "data": "Open-Meteo", "simulated": "nearest line out", "status": "covered"},
    {"cause": "Cascade from a neighbouring blackout", "rule": "forced cross-border/transmission outages now + blackout news next door",
     "data": "ENTSO-E outages, news events", "simulated": "border line out", "status": "covered"},
    {"cause": "Physical attack, protest, sabotage", "rule": "likelihood-v1 (event alerts)", "data": "police lists, activist announcements, news",
     "simulated": "nearest substation out", "status": "covered"},
    {"cause": "Lightning", "rule": "-", "data": "needs a lightning feed (e.g. Blitzortung, licence check)", "simulated": "-", "status": "proposed"},
    {"cause": "Flooding of substations", "rule": "-", "data": "needs river gauges / flood maps (e.g. EFAS, Waterinfo.be)", "simulated": "-", "status": "proposed"},
    {"cause": "Geomagnetic storm (transformers)", "rule": "-", "data": "NOAA SWPC Kp index", "simulated": "-", "status": "proposed"},
    {"cause": "Cyber attack", "rule": "-", "data": "-", "simulated": "inverter trip exists in Scenario Builder", "status": "out of hackathon scope"},
]

NEIGHBOURS = {"NL", "FR", "LU", "DE", "BE", "PL", "CZ", "DK", "AT", "CH", "GB"}
BLACKOUT = re.compile(r"blackout|black-out|stroomstoring|stroomuitval|panne (de courant|générale|d'électricité)|coupure (de courant|d'électricité)|"
                      r"stromausfall|netzausfall|power (cut|outage|failure)", re.I)


def icing(temp: float, rh: float, wind: float, precip: float) -> dict | None:
    """Icing chance from one forecast hour, with the table rows used. None when the algorithm is off."""
    if temp > 0 or rh < 75:
        return None
    base, tlabel = next((p, lab) for lim, p, lab in ICING_TEMP if temp > lim or lim == -99.0)
    hf, hlabel = next((f, lab) for lim, f, lab in ICING_RH if rh >= lim)
    wf, wlabel = next((f, lab) for lim, f, lab in ICING_WIND if wind >= lim)
    add = 15 if precip > 0 else 0
    pct = min(95, round(base * hf * wf + add))
    return {"pct": pct, "factors": [{"factor": "temperature", "value": f"{temp:.1f} °C", "rule": tlabel, "effect": f"base {base} %"},
                                    {"factor": "humidity", "value": f"{rh:.0f} %", "rule": hlabel, "effect": f"x {hf}"},
                                    {"factor": "wind", "value": f"{wind:.1f} m/s", "rule": wlabel, "effect": f"x {wf}"},
                                    {"factor": "precipitation", "value": f"{precip:.1f} mm", "rule": "rain or snow in the hour" if add else "none", "effect": f"+ {add}"}]}


def storm(gust: float) -> dict | None:
    for lim, pct in ((30, 80), (25, 55), (20, 30)):
        if gust >= lim:
            return {"pct": pct, "factors": [{"factor": "gusts", "value": f"{gust:.0f} m/s", "rule": f">= {lim} m/s", "effect": f"{pct} %"}]}
    return None


def wildfire(temp: float, rh: float, wind: float) -> dict | None:
    if temp >= 28 and rh <= 30 and wind >= 6:
        pct = 25 + (15 if temp >= 33 else 0) + (15 if rh <= 20 else 0) + (10 if wind >= 10 else 0)
        return {"pct": pct, "factors": [{"factor": "fire weather", "value": f"{temp:.0f} °C, RH {rh:.0f} %, {wind:.0f} m/s", "rule": "T >= 28, RH <= 30, wind >= 6",
                                         "effect": f"{pct} %"}]}
    return None


def heat(temp: float) -> dict | None:
    for lim, pct in ((35, 45), (32, 25)):
        if temp >= lim:
            return {"pct": pct, "factors": [{"factor": "heat", "value": f"{temp:.0f} °C", "rule": f">= {lim} °C (sag, derating)", "effect": f"{pct} %"}]}
    return None


RULES = {"icing": icing, "storm": storm, "wildfire": wildfire, "heat": heat}
LABEL = {"icing": "Line icing", "storm": "Storm gusts", "wildfire": "Wildfire weather", "heat": "Heat sag", "cascade": "Neighbouring blackout cascade"}

# ----------------------------------------------------------------------------------------------- forecast

_CACHE: dict[str, tuple[float, list]] = {}
HOURLY = "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_gusts_10m,precipitation,snowfall"


def fetch_forecast(timeout: float = 8.0, regions: list[dict] | None = None) -> list[dict]:
    """Open-Meteo hourly forecast for every region in one request (next 3 days, UTC, wind in m/s)."""
    points = REGIONS if regions is None else regions
    key = ",".join(x["key"] for x in points)
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    s = get_settings()
    with httpx.Client(timeout=timeout, headers={"User-Agent": s.ingestion_user_agent}) as c:
        r = c.get("https://api.open-meteo.com/v1/forecast", params={"latitude": ",".join(str(x["lat"]) for x in points),
                                                                   "longitude": ",".join(str(x["lon"]) for x in points), "hourly": HOURLY,
                                                                   "wind_speed_unit": "ms", "forecast_days": 3, "timezone": "UTC"})
        r.raise_for_status()
        j = r.json()
    out = j if isinstance(j, list) else [j]
    _CACHE[key] = (time.time(), out)
    return out


def _hours(j: dict, now: datetime) -> list[dict]:
    h = j.get("hourly") or {}
    rows = []
    for i, t in enumerate(h.get("time") or []):
        at = datetime.fromisoformat(t).replace(tzinfo=UTC)
        if at < now - timedelta(hours=1) or at > now + timedelta(hours=72):
            continue
        v = {k: (h.get(k) or [None] * (i + 1))[i] for k in HOURLY.split(",")}
        if v["temperature_2m"] is None:
            continue
        rows.append({"at": at, "temp": float(v["temperature_2m"]), "rh": float(v["relative_humidity_2m"] or 0), "wind": float(v["wind_speed_10m"] or 0),
                     "gust": float(v["wind_gusts_10m"] or 0), "precip": float(v["precipitation"] or 0) + float(v["snowfall"] or 0)})
    return rows


def _apply(kind: str, h: dict) -> dict | None:
    if kind == "icing":
        return icing(h["temp"], h["rh"], h["wind"], h["precip"])
    if kind == "storm":
        return storm(h["gust"])
    if kind == "wildfire":
        return wildfire(h["temp"], h["rh"], h["wind"])
    return heat(h["temp"])


def weather_hazards(forecast: list[dict], now: datetime, regions: list[dict] | None = None) -> list[dict]:
    """Per region and hazard: the worst forecast hour, if it reaches WARN_PCT, with the first warning hour."""
    out = []
    for reg, j in zip(REGIONS if regions is None else regions, forecast, strict=False):
        hours = _hours(j, now)
        for kind in RULES:
            best, best_h, first, active = None, None, None, 0
            for h in hours:
                r = _apply(kind, h)
                if not r:
                    continue
                if r["pct"] >= WARN_PCT:
                    active += 1
                    first = first or h
                if best is None or r["pct"] > best["pct"]:
                    best, best_h = r, h
            if best and best["pct"] >= WARN_PCT:
                out.append({"id": f"hz-{kind}-{reg['key']}-{best_h['at']:%Y%m%d}", "kind": kind, "label": LABEL[kind], "region": reg, "pct": best["pct"],
                            "factors": best["factors"], "peak_at": best_h["at"], "starts_at": first["at"], "active_hours": active,
                            "source": "Open-Meteo forecast (rule-based, grid-hazards-v1)"})
    return out


def cascade_hazards(db: Session, now: datetime) -> list[dict]:
    """Forced transmission outages touching the Elia Group borders now, and blackout news next door (last 24 h)."""
    out = []
    rows = db.scalars(select(GridOutage).where(GridOutage.kind == "transmission", GridOutage.outage_type == "forced", GridOutage.status == "active",
                                               GridOutage.start_at <= now + timedelta(hours=24), GridOutage.end_at >= now,
                                               or_(GridOutage.zone.in_(["BE", "DE"]), GridOutage.zone_to.in_(["BE", "DE"])))).all()
    news = db.scalars(select(Event).where(Event.status != "superseded", Event.data_origin != "synthetic", Event.first_published_at >= now - timedelta(hours=24),
                                          and_(Event.country.isnot(None), Event.country.in_(sorted(NEIGHBOURS))))
                      .order_by(desc(Event.first_published_at)).limit(500)).all()
    news = [e for e in news if BLACKOUT.search(f"{e.title} {e.summary or ''}")]
    by_cc: dict[str, dict] = {}
    for o in rows:
        cc = o.zone if o.zone in ("BE", "DE") else o.zone_to
        by_cc.setdefault(cc, {"outages": [], "news": []})["outages"].append(o)
    for e in news:
        cc = "BE" if e.country in ("BE", "NL", "FR", "LU", "GB") else "DE"
        by_cc.setdefault(cc, {"outages": [], "news": []})["news"].append(e)
    for cc, d in by_cc.items():
        pct = min(90, 20 * len(d["outages"]) + 25 * len(d["news"]))
        if pct < WARN_PCT:
            continue
        reg = next(r for r in REGIONS if r["country"] == cc and r["key"] in ("BE-BRU", "DE-BB"))
        factors = [{"factor": "forced outage", "value": f"{o.asset_name[:60]} ({o.zone}->{o.zone_to or '-'})", "rule": "+20 each", "effect": "+20"} for o in d["outages"][:5]]
        factors += [{"factor": "blackout news", "value": e.title[:80], "rule": "+25 each", "effect": "+25", "event_id": e.id} for e in d["news"][:5]]
        out.append({"id": f"hz-cascade-{cc}-{now:%Y%m%d}", "kind": "cascade", "label": LABEL["cascade"], "region": reg, "pct": pct, "factors": factors, "peak_at": now,
                    "starts_at": now, "active_hours": 24, "source": "ENTSO-E forced outages and news (rule-based, grid-hazards-v1)"})
    return out


def nearest_line(lat: float, lon: float) -> dict | None:
    """Nearest modelled line (by midpoint) to a point: the line that the hazard is assumed to take out."""
    net = network()
    best, best_d = None, 1e9
    for k, br in enumerate(net.branches):
        if br[0] != "line":
            continue
        a, b = net.buses[br[2]], net.buses[br[3]]
        d = _km(lat, lon, (a["lat"] + b["lat"]) / 2, (a["lon"] + b["lon"]) / 2)
        if d < best_d:
            best, best_d = k, d
    if best is None:
        return None
    info = net.branch_info(best)
    return {"line_id": net.branches[best][1], "name": info["name"], "kv": info["kv"], "km": round(best_d, 1)}


def hazards(db: Session, now: datetime | None = None, fetcher=None) -> tuple[list[dict], str | None]:
    now = now or utcnow()
    error = None
    try:
        wx = weather_hazards((fetcher or fetch_forecast)(), now)
    except Exception as e:  # the forecast is optional: cascade rules still run
        wx, error = [], f"Weather forecast unavailable ({type(e).__name__})"
    return wx + cascade_hazards(db, now), error


def tables() -> dict:
    return {"version": VERSION, "warn_at_pct": WARN_PCT,
            "icing": {"temperature": [{"band": lab, "base_pct": p} for _, p, lab in ICING_TEMP], "humidity": [{"band": lab, "factor": f} for _, f, lab in ICING_RH] +
                      [{"band": "RH < 75 %", "factor": "off"}], "wind": [{"band": lab, "factor": f} for _, f, lab in ICING_WIND],
                      "precipitation": "+15 if rain or snow in the hour", "switch_on": "temperature <= 0 °C and RH >= 75 %"},
            "coverage": COVERAGE, "regions": REGIONS}
