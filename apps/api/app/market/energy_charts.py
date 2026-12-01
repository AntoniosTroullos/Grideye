"""Fetch and parse Belgian, German, Dutch and French series from the Energy-Charts public API.

Energy-Charts (Fraunhofer ISE) republishes ENTSO-E Transparency Platform data without a key.
Three endpoints are used: ``public_power`` (generation by technology, load and net cross-border
trade, MW, 15-minute or hourly), ``price`` (day-ahead price, EUR/MWh) and ``cbpf`` (physical
cross-border flows per neighbour, GW, positive = import into the queried country). All return
parallel arrays of unix seconds and values. These are the same ENTSO-E series that open
grid maps such as Electricity Maps build on.

Parsing is separate from fetching so it is tested on recorded payload shapes. A null value is
a gap at the source and is skipped, never stored as zero. Series the source derives from other
series (residual load, renewable shares) are not stored, so two copies cannot disagree.

Licence: the price endpoint sends its own licence text. It is stored verbatim on the series
and shown wherever the series is shown.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from ..core.settings import get_settings

BASE_URL = "https://api.energy-charts.info"
SOURCE = "energy-charts"
ATTRIBUTION = "Energy-Charts (Fraunhofer ISE), based on ENTSO-E Transparency Platform data"

#: country code -> (public_power country parameter, price bidding zone)
MARKETS = {"BE": ("be", "BE"), "DE": ("de", "DE-LU"), "NL": ("nl", "NL"), "FR": ("fr", "FR")}

#: Energy-Charts neighbour names in ``cbpf`` -> ISO 3166 alpha-2 (GB for Great Britain, as ENTSO-E does).
NEIGHBOURS = {
    "austria": "AT", "belgium": "BE", "czech republic": "CZ", "czechia": "CZ", "denmark": "DK", "france": "FR", "germany": "DE",
    "great britain": "GB", "united kingdom": "GB", "luxembourg": "LU", "netherlands": "NL", "norway": "NO", "poland": "PL",
    "switzerland": "CH", "sweden": "SE", "italy": "IT", "spain": "ES", "ireland": "IE", "slovenia": "SI", "hungary": "HU", "slovakia": "SK",
}

DERIVED = frozenset({"Residual load", "Renewable share of load", "Renewable share of generation"})
RENEWABLE_GROUPS = frozenset({"wind", "wind_onshore", "wind_offshore", "solar", "hydro", "biomass", "geothermal"})


@dataclass(frozen=True)
class SeriesDef:
    key: str
    country: str
    upstream_name: str
    label: str
    category: str
    group: str
    unit: str
    source: str = SOURCE
    attribution: str = ATTRIBUTION


@dataclass(frozen=True)
class Point:
    series: SeriesDef
    observed_at: datetime
    value: float
    duration_minutes: int


@dataclass
class Parsed:
    points: list[Point]
    series: list[SeriesDef]
    skipped: list[str]
    license_note: str | None = None


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def classify(upstream: str) -> tuple[str, str]:
    """(category, fuel group) for an upstream production-type name."""
    n = upstream.lower()
    if n == "load":
        return "load", "load"
    if "cross border" in n:
        return "cross_border", "net_imports"
    if "consumption" in n:
        return "storage", "storage_charge"
    if "battery" in n or "pumped" in n:
        return "storage", "storage_discharge"
    for needle, group in (("nuclear", "nuclear"), ("lignite", "coal"), ("hard coal", "coal"), ("coal-derived", "gas"), ("gas", "gas"), ("oil", "oil"),
                          ("wind offshore", "wind_offshore"), ("wind onshore", "wind_onshore"), ("solar", "solar"), ("hydro", "hydro"),
                          ("biomass", "biomass"), ("geothermal", "geothermal"), ("waste", "other")):
        if needle in n:
            return "generation", group
    return "generation", "other"


def _durations(unix_seconds: list[int], fallback: int) -> list[int]:
    gaps = [(b - a) // 60 for a, b in zip(unix_seconds, unix_seconds[1:], strict=False)]
    if not gaps:
        return [fallback] * len(unix_seconds)
    return [*gaps, gaps[-1]]


def _ts(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, tz=UTC)


def parse_public_power(country: str, payload: dict) -> Parsed:
    secs = payload.get("unix_seconds") or []
    durs = _durations(secs, 15)
    points: list[Point] = []
    series: list[SeriesDef] = []
    skipped: list[str] = []
    for prod in payload.get("production_types") or []:
        name = str(prod.get("name") or "")
        if not name or name in DERIVED:
            skipped.append(name)
            continue
        category, group = classify(name)
        sd = SeriesDef(f"{country.lower()}.{_slug(name)}", country, name, name, category, group, "MW")
        series.append(sd)
        for s, d, v in zip(secs, durs, prod.get("data") or [], strict=False):
            if v is not None:
                points.append(Point(sd, _ts(s), float(v), d))
    return Parsed(points, series, skipped)


def parse_price(country: str, payload: dict) -> Parsed:
    secs = payload.get("unix_seconds") or []
    durs = _durations(secs, 15)
    sd = SeriesDef(f"{country.lower()}.price.day_ahead", country, "price", "Day-ahead price", "price", "price", "EUR/MWh")
    points = [Point(sd, _ts(s), float(v), d) for s, d, v in zip(secs, durs, payload.get("price") or [], strict=False) if v is not None]
    return Parsed(points, [sd], [], license_note=payload.get("license_info"))


def parse_cbpf(country: str, payload: dict) -> Parsed:
    """Physical flows per neighbour. GW upstream, stored in MW; positive = import into ``country``."""
    secs = payload.get("unix_seconds") or []
    durs = _durations(secs, 15)
    points: list[Point] = []
    series: list[SeriesDef] = []
    skipped: list[str] = []
    for entry in payload.get("countries") or []:
        name = str(entry.get("name") or "")
        code = NEIGHBOURS.get(name.strip().lower())
        if not code or code == country:
            skipped.append(name)
            continue
        sd = SeriesDef(f"{country.lower()}.flow.{code.lower()}", country, f"cbpf:{name}", f"Physical flow {code} \u2192 {country}", "flow", code, "MW")
        series.append(sd)
        for s, d, v in zip(secs, durs, entry.get("data") or [], strict=False):
            if v is not None:
                points.append(Point(sd, _ts(s), float(v) * 1000, d))
    return Parsed(points, series, skipped)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def fetch_json(path: str, params: dict[str, str], sleep=time.sleep) -> dict:
    """GET JSON, waiting and retrying only when rate-limited (HTTP 429)."""
    s = get_settings()
    backoff = (5, 15, 45)
    for attempt in range(len(backoff) + 1):
        with httpx.Client(timeout=45, headers={"User-Agent": s.ingestion_user_agent}) as client:
            r = client.get(f"{BASE_URL}/{path}", params=params)
        if r.status_code == 429 and attempt < len(backoff):
            retry = r.headers.get("Retry-After")
            sleep(min(int(retry), 120) if retry and retry.isdigit() else backoff[attempt])
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("unreachable")


def fetch_public_power(country: str, start: datetime, end: datetime) -> dict:
    return fetch_json("public_power", {"country": MARKETS[country][0], "start": _iso(start), "end": _iso(end)})


def fetch_price(country: str, start: datetime, end: datetime) -> dict:
    return fetch_json("price", {"bzn": MARKETS[country][1], "start": _iso(start), "end": _iso(end)})


def fetch_cbpf(country: str, start: datetime, end: datetime) -> dict:
    return fetch_json("cbpf", {"country": MARKETS[country][0], "start": _iso(start), "end": _iso(end)})
