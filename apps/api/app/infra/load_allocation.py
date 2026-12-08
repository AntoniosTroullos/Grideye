"""Estimated electricity load per substation (``load-allocation-v1``).

Downscales a country's measured total load to the substations of the GridKit model, so scenarios no
longer spread demand equally over every substation. Hybrid top-down method, after PyPSA-Eur:

1. **Catchments.** Every populated place is served by the nearest onshore substation of its own
   country (a Voronoi cell clipped to the border). Where a site has several voltage levels the
   load attaches to the lowest one, as it does in reality through the transformers.
2. **Point loads.** Known large loads (data centres with a mapped MW figure, scenario loads) are
   placed at their nearest substation first: grid draw = IT MW x utilisation x PUE.
3. **Spread the rest.** The remainder is split into a household share (``HOUSEHOLD_SHARE``, by
   population) and a commercial-and-industry share (by population^``URBAN_EXPONENT``, a proxy
   for economic activity: output grows faster than population in larger cities). PyPSA-Eur uses
   the same 40/60 split with NUTS3 GDP; GDP per region is not bundled yet, hence the proxy.
4. **Balance.** Point loads plus spread load always add up to the country total that was passed
   in (live measured load where stored), so the model never invents demand.

Population: GeoNames cities1000 (CC BY 4.0), ``data/population_points.json``. Results are model
estimates (``data_origin = "model"``), never Elia measurements.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .network import network

VERSION = "load-allocation-v1"
DATA = Path(__file__).parent / "data" / "population_points.json"

#: Share of demand spread by population (households); the rest follows economic activity. PyPSA-Eur default.
HOUSEHOLD_SHARE = 0.4
#: Urban scaling exponent for economic output vs population (Bettencourt et al., PNAS 2007: about 1.1-1.2 for GDP).
URBAN_EXPONENT = 1.15
#: Data centres: average share of IT capacity in use, and power usage effectiveness (EU EED reporting average 1.36).
DC_UTILISATION = 0.5
DC_PUE = 1.36
#: Offshore buses (wind-farm platforms) carry no demand.
OFFSHORE = ("bank", "offshore", "owf", "platform", "borssele")

DEFINITION = (
    "Estimated load = the country's total load (live where stored) allocated to substations: known large loads at their substation first "
    f"(data centres: mapped MW x {DC_UTILISATION:g} utilisation x {DC_PUE:g} PUE), the rest {HOUSEHOLD_SHARE:.0%} by population and "
    f"{1 - HOUSEHOLD_SHARE:.0%} by population^{URBAN_EXPONENT:g} (economic-activity proxy) within each substation's catchment "
    "(nearest substation in the same country). Model estimate, not a measurement."
)
ASSUMPTIONS = [
    "Each populated place (GeoNames, 1,000+ inhabitants) is served by its nearest onshore modelled substation in the same country; load attaches to the site's lowest modelled voltage level.",
    f"{HOUSEHOLD_SHARE:.0%} of demand follows population, {1 - HOUSEHOLD_SHARE:.0%} follows population^{URBAN_EXPONENT:g} as a proxy for economic activity (PyPSA-Eur uses NUTS3 GDP; not bundled yet).",
    f"Data centres with a mapped MW figure draw MW x {DC_UTILISATION:g} x {DC_PUE:g} at their nearest substation; sites without a figure are not counted.",
    "Point loads plus spread load equal the country total in every case.",
]
LIMITATIONS = [
    "Only 220-380 kV substations are modelled, so each one stands for the 150 kV and distribution grid around it.",
    "Large industrial sites are not placed individually yet, so heavy-industry areas (ports, chemical clusters) are likely under-estimated.",
    "Places under 1,000 inhabitants are left out; their share goes to the nearby larger places.",
    "One static share per substation: no hourly sector profiles (heating, office hours) yet.",
]
SOURCE = {"label": "GeoNames cities1000", "url": "https://download.geonames.org/export/dump/", "license": "CC BY 4.0"}


@lru_cache(maxsize=1)
def _points() -> dict[str, np.ndarray]:
    """Population points per country: array of (lon, lat, population)."""
    d = json.loads(DATA.read_text())
    by: dict[str, list] = {}
    for cc, pop, lon, lat in d["points"]:
        by.setdefault(cc, []).append((lon, lat, pop))
    return {cc: np.array(v, dtype=float) for cc, v in by.items()}


def _onshore(b: dict) -> bool:
    return not any(w in (b.get("name") or "").lower() for w in OFFSHORE)


@lru_cache(maxsize=1)
def load_buses() -> dict[str, list[int]]:
    """Per country, the buses that take load: onshore, in the synchronous model, lowest voltage level per site."""
    net = network()
    site: dict[tuple, int] = {}
    for b in net.bus_ids:
        bb = net.buses[b]
        cc = bb.get("country")
        if not cc or not _onshore(bb):
            continue
        key = (cc, bb.get("station") if bb.get("station") is not None else ("bus", b))
        if key not in site or bb["kv"] < net.buses[site[key]]["kv"]:
            site[key] = b
    out: dict[str, list[int]] = {}
    for (cc, _), b in site.items():
        out.setdefault(cc, []).append(b)
    return {cc: sorted(v) for cc, v in out.items()}


def _nearest(buses: list[int], lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Index into ``buses`` of the nearest bus for each point (equirectangular distance, fine at country scale)."""
    net = network()
    blon = np.array([net.buses[b]["lon"] for b in buses])
    blat = np.array([net.buses[b]["lat"] for b in buses])
    out = np.empty(len(lon), dtype=int)
    for s in range(0, len(lon), 2000):  # chunked to bound memory
        la, lo = lat[s:s + 2000, None], lon[s:s + 2000, None]
        dx = (lo - blon[None, :]) * np.cos(np.radians(la))
        dy = la - blat[None, :]
        out[s:s + 2000] = np.argmin(dx * dx + dy * dy, axis=1)
    return out


@lru_cache(maxsize=None)
def shares(country: str) -> dict[int, dict]:
    """Spread share per load bus of one country: ``{bus: {"share", "population", "places"}}``; shares sum to 1."""
    buses = load_buses().get(country) or []
    pts = _points().get(country)
    if not buses:
        return {}
    if pts is None or not len(pts):  # no population data: equal split, flagged
        return {b: {"share": 1 / len(buses), "population": 0, "places": 0} for b in buses}
    near = _nearest(buses, pts[:, 0], pts[:, 1])
    pop = pts[:, 2]
    hh = np.bincount(near, weights=pop, minlength=len(buses))
    ci = np.bincount(near, weights=pop**URBAN_EXPONENT, minlength=len(buses))
    places = np.bincount(near, minlength=len(buses))
    w = HOUSEHOLD_SHARE * hh / hh.sum() + (1 - HOUSEHOLD_SHARE) * ci / ci.sum()
    return {b: {"share": float(w[i]), "population": int(hh[i]), "places": int(places[i])} for i, b in enumerate(buses)}


def data_centre_loads(rows: list[dict]) -> list[dict]:
    """Point loads from data-centre rows (``country``, ``lat``, ``lon``, ``mw`` as mapped IT capacity). Rows without MW are skipped."""
    out = []
    for r in rows:
        cc, mw = r.get("country"), r.get("mw")
        if not mw or mw <= 0 or r.get("status", "existing") != "existing" or cc not in load_buses():
            continue
        buses = load_buses()[cc]
        b = buses[int(_nearest(buses, np.array([float(r["lon"])]), np.array([float(r["lat"])]))[0])]
        out.append({"bus_id": b, "country": cc, "mw": round(float(mw) * DC_UTILISATION * DC_PUE, 1), "kind": "data_centre",
                    "name": r.get("name") or "Data centre", "reason": f"{mw:g} MW mapped IT capacity x {DC_UTILISATION:g} utilisation x {DC_PUE:g} PUE",
                    "source": r.get("url")})
    return out


def allocate(totals: dict[str, float], point_loads: list[dict] | None = None) -> tuple[dict[int, float], dict[str, dict]]:
    """MW per bus for each country total. Point loads (``bus_id``, ``country``, ``mw``) are placed first, capped at the total.

    Returns ``({bus: MW}, {country: summary})``. Every country's bus loads add up to its total exactly.
    """
    loads: dict[int, float] = {}
    summary: dict[str, dict] = {}
    pls = point_loads or []
    for cc, total in totals.items():
        sh = shares(cc)
        if not sh or total <= 0:
            continue
        mine = [p for p in pls if p.get("country") == cc and p.get("bus_id") in sh and p.get("mw", 0) > 0]
        placed = sum(p["mw"] for p in mine)
        scale = min(1.0, total / placed) if placed else 1.0
        for p in mine:
            loads[p["bus_id"]] = loads.get(p["bus_id"], 0.0) + p["mw"] * scale
        rest = total - placed * scale
        for b, s in sh.items():
            loads[b] = loads.get(b, 0.0) + rest * s["share"]
        summary[cc] = {"total_mw": round(total, 1), "point_load_mw": round(placed * scale, 1), "point_loads": len(mine),
                       "spread_mw": round(rest, 1), "substations": len(sh), "method": VERSION}
    return loads, summary


def data_centre_rows(db) -> list[dict]:
    """Latest successful OpenStreetMap data-centre snapshot, if the data-centre layer has stored one."""
    if db is None:
        return []
    from sqlalchemy import desc, select

    from ..core.models import MarketIngestRun

    snap = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == "osm-data-centres", MarketIngestRun.status == "success")
                      .order_by(desc(MarketIngestRun.id)).limit(1)).first()
    return list(snap.detail or []) if snap else []


def table(country: str, total_mw: float | None = None, point_loads: list[dict] | None = None, limit: int = 500) -> dict:
    """Estimated load per substation for one country, largest first, with method, sources and caveats."""
    net = network()
    sh = shares(country)
    total = float(total_mw) if total_mw and total_mw > 0 else None
    loads, summ = allocate({country: total}, point_loads) if total else ({}, {})
    pl_by_bus: dict[int, list[dict]] = {}
    for p in point_loads or []:
        if p.get("country") == country:
            pl_by_bus.setdefault(p["bus_id"], []).append(p)
    rows = []
    for b, s in sh.items():
        bb = net.buses[b]
        rows.append({"bus_id": b, "name": bb["name"], "kv": bb["kv"], "lat": bb["lat"], "lon": bb["lon"], "share_pct": round(s["share"] * 100, 2),
                     "population_served": s["population"], "places": s["places"], "estimated_mw": round(loads[b], 1) if total else None,
                     "point_loads": [{k: p.get(k) for k in ("name", "kind", "mw", "reason", "source")} for p in pl_by_bus.get(b, [])]})
    rows.sort(key=lambda r: -(r["estimated_mw"] if r["estimated_mw"] is not None else r["share_pct"]))
    return {"version": VERSION, "data_origin": "model", "country": country, "total_mw": total, "summary": summ.get(country),
            "substations": rows[:limit], "count": len(rows), "definition": DEFINITION, "unit": "MW (estimated average for the given total)",
            "assumptions": ASSUMPTIONS, "limitations": LIMITATIONS, "source": SOURCE}
