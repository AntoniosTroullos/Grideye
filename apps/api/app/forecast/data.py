"""Daily history for ``forecast-v1``: GDELT event counts, Energy-Charts load and Open-Meteo weather.

All sources are public and keyless; nothing here stores a person's name.

* **GDELT 1.0 daily event export** (http://data.gdeltproject.org/events/YYYYMMDD.export.CSV.zip): one row per coded
  event found in the news that day. We keep only counts per day and area: protests (CAMEO root 14), riots / violent
  protests (base code 145), violence (roots 18-20: assault, fight, mass violence), strikes and boycotts (143), and all
  events (the media-volume normaliser). Counts measure *reported* events in the news, not verified incidents.
  Duplicate rows (same date, event code, actors and place) are counted once.
* **Energy-Charts public_power** (Fraunhofer ISE, ENTSO-E data): total load, daily mean and peak in GW (local day).
* **Open-Meteo** historical archive (ERA5-based) and 16-day forecast: daily weather at population centres.

Parsing is separate from fetching so it is tested on recorded rows. Day aggregates are cached as JSON files so a daily
run only downloads the new days.
"""

from __future__ import annotations

import csv
import io
import json
import math
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

GDELT_URL = "http://data.gdeltproject.org/events/{d:%Y%m%d}.export.CSV.zip"
ENERGY_CHARTS = "https://api.energy-charts.info/public_power"
METEO_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
METEO_FORECAST = "https://api.open-meteo.com/v1/forecast"
UA = {"User-Agent": "GridEye-forecast/1 (public data research)"}

#: Forecast areas. Country areas use GDELT's FIPS country code; office areas use a radius around the office.
AREAS: dict[str, dict] = {
    "BE": {"label": "Belgium", "country": "BE", "fips": "BE"},
    "DE": {"label": "Germany", "country": "DE", "fips": "GM"},
    "BRU": {"label": "Within 20 km of Elia HQ (Brussels)", "country": "BE", "lat": 50.8436, "lon": 4.3570, "radius_km": 20.0},
    "BER": {"label": "Within 20 km of 50Hertz HQ (Berlin)", "country": "DE", "lat": 52.5303, "lon": 13.3708, "radius_km": 20.0},
}
EVENT_KINDS = ("protest", "riot", "violence", "strike", "all")

#: Population centres for weather (name, lat, lon, population weight, ~2023 city populations rounded).
CITIES = {
    "BE": [("Brussels", 50.85, 4.35, 1.22), ("Antwerp", 51.22, 4.40, 0.54), ("Ghent", 51.05, 3.72, 0.27),
           ("Charleroi", 50.41, 4.44, 0.20), ("Liege", 50.63, 5.57, 0.20)],
    "DE": [("Berlin", 52.52, 13.40, 3.75), ("Hamburg", 53.55, 10.00, 1.85), ("Munich", 48.14, 11.58, 1.50),
           ("Cologne", 50.94, 6.96, 1.08), ("Frankfurt", 50.11, 8.68, 0.77), ("Stuttgart", 48.78, 9.18, 0.63)],
}
#: Capital weather drives the protest models of the office areas.
CAPITAL = {"BRU": ("BE", "Brussels"), "BER": ("DE", "Berlin")}
WX_VARS = ("temperature_2m_mean", "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "wind_gusts_10m_max",
           "shortwave_radiation_sum")
TZ = {"BE": ZoneInfo("Europe/Brussels"), "DE": ZoneInfo("Europe/Berlin")}


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(max(0.0, a)))


# --------------------------------------------------------------------------- GDELT


def _kinds(root: str, base: str) -> list[str]:
    out = ["all"]
    if root == "14":
        out.append("protest")
    if base == "145":
        out.append("riot")
    if root in ("18", "19", "20"):
        out.append("violence")
    if base == "143":
        out.append("strike")
    return out


def parse_gdelt_rows(rows, day: date) -> dict[str, dict[str, int]]:
    """Count distinct events per area and kind for one GDELT daily export (rows = lists of tab-separated fields).

    Only events dated within 2 days of the file date count, so old events mentioned again are not counted twice.
    """
    seen: dict[str, set] = defaultdict(set)
    out: dict[str, dict[str, int]] = {a: dict.fromkeys(EVENT_KINDS, 0) for a in AREAS}
    lo = int((day - timedelta(days=2)).strftime("%Y%m%d"))
    hi = int(day.strftime("%Y%m%d"))
    for f in rows:
        if len(f) < 57:
            continue
        cc = f[51]
        if cc not in ("BE", "GM"):
            continue
        try:
            sql = int(f[1])
        except ValueError:
            continue
        if not lo <= sql <= hi:
            continue
        key = (f[1], f[26], f[5], f[15], f[55])  # date, event code, actor1 code, actor2 code, place id
        kinds = _kinds(f[28], f[27])
        areas = ["BE" if cc == "BE" else "DE"]
        try:
            lat, lon = float(f[53]), float(f[54])
        except ValueError:
            lat = lon = None
        if lat is not None:
            for a in ("BRU", "BER"):
                ar = AREAS[a]
                if km(lat, lon, ar["lat"], ar["lon"]) <= ar["radius_km"]:
                    areas.append(a)
        for a in areas:
            if key in seen[a]:
                continue
            seen[a].add(key)
            for k in kinds:
                out[a][k] += 1
    return out


def _gdelt_day(d: date, cache: Path, client: httpx.Client) -> tuple[date, dict | None, str | None]:
    path = cache / f"gdelt-{d:%Y%m%d}.json"
    if path.exists():
        return d, json.loads(path.read_text()), None
    for attempt in range(3):
        try:
            r = client.get(GDELT_URL.format(d=d), timeout=120)
            if r.status_code == 404:
                return d, None, "404"
            r.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                name = z.namelist()[0]
                with z.open(name) as fh:
                    rows = csv.reader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace"), delimiter="\t", quoting=csv.QUOTE_NONE)
                    counts = parse_gdelt_rows(rows, d)
            path.write_text(json.dumps(counts))
            return d, counts, None
        except Exception as e:  # network or a damaged zip: retry, then report the day as missing
            err = f"{type(e).__name__}: {e}"[:200]
            time.sleep(5 * (attempt + 1))
    return d, None, err


def gdelt_history(start: date, end: date, cache: Path, *, workers: int = 8, budget_s: float = 2400) -> tuple[dict[date, dict], list[str]]:
    """Daily GDELT counts for start..end (inclusive). Stops downloading new days when the time budget is spent."""
    cache.mkdir(parents=True, exist_ok=True)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    out: dict[date, dict] = {}
    errors: list[str] = []
    t0 = time.monotonic()
    todo = []
    for d in days:
        p = cache / f"gdelt-{d:%Y%m%d}.json"
        if p.exists():
            out[d] = json.loads(p.read_text())
        else:
            todo.append(d)
    todo.sort(reverse=True)  # newest first: recent history matters most for the live forecast
    with httpx.Client(headers=UA, follow_redirects=True) as client, ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(todo), workers * 4):
            if time.monotonic() - t0 > budget_s:
                errors.append(f"time budget reached, {len(todo) - i} days not downloaded")
                break
            for d, counts, err in ex.map(lambda d: _gdelt_day(d, cache, client), todo[i:i + workers * 4]):
                if counts is not None:
                    out[d] = counts
                elif err:
                    errors.append(f"{d}: {err}")
    return out, errors


# --------------------------------------------------------------------------- load (Energy-Charts)


def parse_load(payload: dict, country: str) -> dict[date, list[float]]:
    """15-minute or hourly load (MW) -> values per local day."""
    ts = payload.get("unix_seconds") or []
    load = next((p.get("data") for p in payload.get("production_types", []) if p.get("name") == "Load"), None)
    out: dict[date, list[float]] = defaultdict(list)
    if not load:
        return out
    for t, v in zip(ts, load, strict=False):
        if v is None:
            continue
        out[datetime.fromtimestamp(t, UTC).astimezone(TZ[country]).date()].append(float(v))
    return out


def load_history(country: str, start: date, end: date, cache: Path) -> tuple[dict[date, dict], list[str]]:
    """Daily mean and peak load in GW. Past months are cached; the current month is always fetched again."""
    cache.mkdir(parents=True, exist_ok=True)
    out: dict[date, dict] = {}
    errors: list[str] = []
    m = date(start.year, start.month, 1)
    with httpx.Client(headers=UA, timeout=90) as client:
        while m <= end:
            nxt = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
            path = cache / f"load-{country}-{m:%Y%m}.json"
            current = nxt > end - timedelta(days=3)
            if path.exists() and not current:
                days = json.loads(path.read_text())
            else:
                try:
                    # Energy-Charts answers 429 to fast series of requests: wait and retry, and pace every request.
                    for attempt in range(5):
                        r = client.get(ENERGY_CHARTS, params={"country": country.lower(), "start": m.isoformat(), "end": nxt.isoformat()})
                        if r.status_code != 429:
                            break
                        time.sleep(float(r.headers.get("retry-after") or 0) or 20.0 * (attempt + 1))
                    r.raise_for_status()
                    per = parse_load(r.json(), country)
                    days = {d.isoformat(): {"load_mean": sum(v) / len(v) / 1000, "load_peak": max(v) / 1000, "n": len(v)}
                            for d, v in per.items() if m <= d < nxt}
                    if not current:
                        path.write_text(json.dumps(days))
                    time.sleep(3.0)
                except Exception as e:
                    errors.append(f"load {country} {m:%Y-%m}: {type(e).__name__}: {str(e).splitlines()[0]}"[:160])
                    days = {}
            # A day with less than 90% of its quarter-hours is incomplete (usually the latest day): drop it.
            for k, v in days.items():
                n_full = 96 if v["n"] > 30 else 24
                if v["n"] >= 0.9 * n_full:
                    out[date.fromisoformat(k)] = {"load_mean": v["load_mean"], "load_peak": v["load_peak"]}
            m = nxt
    return out, errors


# --------------------------------------------------------------------------- weather (Open-Meteo)


def _meteo(client: httpx.Client, url: str, cities: list, params: dict) -> list[dict]:
    r = client.get(url, params={"latitude": ",".join(str(c[1]) for c in cities), "longitude": ",".join(str(c[2]) for c in cities),
                                "daily": ",".join(WX_VARS), "timezone": "Europe/Berlin", **params})
    r.raise_for_status()
    j = r.json()
    return j if isinstance(j, list) else [j]


def combine_weather(per_city: list[dict], cities: list) -> tuple[dict[date, dict], dict[str, dict[date, dict]]]:
    """Population-weighted daily weather for the country, and each city's own weather."""
    country: dict[date, dict] = {}
    by_city: dict[str, dict[date, dict]] = {}
    acc: dict[date, dict] = defaultdict(lambda: defaultdict(float))
    wsum: dict[date, dict] = defaultdict(lambda: defaultdict(float))
    for c, j in zip(cities, per_city, strict=True):
        d = j.get("daily") or {}
        mine: dict[date, dict] = {}
        for i, t in enumerate(d.get("time", [])):
            day = date.fromisoformat(t)
            row = {}
            for v in WX_VARS:
                x = (d.get(v) or [None] * (i + 1))[i]
                if x is None:
                    continue
                row[v] = float(x)
                acc[day][v] += c[3] * float(x)
                wsum[day][v] += c[3]
            mine[day] = row
        by_city[c[0]] = mine
    for day, vals in acc.items():
        country[day] = {v: vals[v] / wsum[day][v] for v in vals}
    return country, by_city


def weather_history(country: str, start: date, end: date) -> tuple[dict, dict, list[str]]:
    """Observed daily weather start..end: ERA5 archive, with the last days filled from the forecast API's past days."""
    cities = CITIES[country]
    errors: list[str] = []
    with httpx.Client(headers=UA, timeout=120) as client:
        try:
            arch = _meteo(client, METEO_ARCHIVE, cities, {"start_date": start.isoformat(), "end_date": end.isoformat()})
        except Exception as e:
            errors.append(f"weather archive {country}: {type(e).__name__}: {e}"[:200])
            arch = [{} for _ in cities]
        try:
            recent = _meteo(client, METEO_FORECAST, cities, {"past_days": 31, "forecast_days": 16})
        except Exception as e:
            errors.append(f"weather forecast {country}: {type(e).__name__}: {e}"[:200])
            recent = [{} for _ in cities]
    c_arch, city_arch = combine_weather(arch, cities)
    c_rec, city_rec = combine_weather(recent, cities)
    # Archive wins where it has a complete row; the forecast API fills recent days and the next 16 days.
    country_wx = {**c_rec, **{d: v for d, v in c_arch.items() if len(v) == len(WX_VARS)}}
    city_wx = {n: {**city_rec.get(n, {}), **{d: v for d, v in city_arch.get(n, {}).items() if len(v) == len(WX_VARS)}} for n in city_rec | city_arch}
    return country_wx, city_wx, errors
