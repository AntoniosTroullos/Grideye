"""Estimated electricity load of each substation (`load-allocation-v1`).

Port of the reference project's `infra/load_allocation.py` (TASKS.md T5.7), without the
data-centre point loads: GRIDEYE has no data-centre layer yet.

The method takes the total load of a country and divides it over the substations of the grid
model (top-down, after PyPSA-Eur):

1. Catchments: each populated place is served by the nearest onshore substation of its own
   country. Where a site has more than one voltage level, the load attaches to the lowest one.
2. Spread: a household share (by population) and a commercial and industry share (by
   population^URBAN_EXPONENT, a proxy for economic activity).
3. Balance: the loads of a country always add up to the total that the caller gave.

Population: GeoNames cities1000 (CC BY 4.0), `data/population_points.json`. Results are model
estimates, never measurements.
"""

from __future__ import annotations

import json
from functools import cache, lru_cache
from typing import Any, cast

import numpy as np

from engine.grid.network import DATA_DIR, Bus, FloatArray, IndexArray, network

LOAD_ALLOCATION_VERSION = "load-allocation-v1"
POPULATION_FILE = DATA_DIR / "population_points.json"
POPULATION_SOURCE = "GeoNames cities1000 (CC BY 4.0)"

#: Share of demand that follows population (households). The rest follows economic activity.
#: PyPSA-Eur default.
HOUSEHOLD_SHARE = 0.4
#: Urban scaling exponent of economic output against population (Bettencourt et al., PNAS 2007).
URBAN_EXPONENT = 1.15
#: Offshore buses (wind-farm platforms) carry no demand.
OFFSHORE = ("bank", "offshore", "owf", "platform", "borssele")

DEFINITION = (
    "Estimated load = the total load of the country, divided over its substations: "
    f"{HOUSEHOLD_SHARE:.0%} by population and {1 - HOUSEHOLD_SHARE:.0%} by "
    f"population^{URBAN_EXPONENT:g} (a proxy for economic activity) in the catchment of each "
    "substation (the nearest substation in the same country). Model estimate, not a measurement."
)


@lru_cache(maxsize=1)
def _points() -> dict[str, FloatArray]:
    """Population points of each country: an array of (lon, lat, population)."""
    data = cast(dict[str, Any], json.loads(POPULATION_FILE.read_text(encoding="utf-8")))
    by: dict[str, list[tuple[float, float, float]]] = {}
    for cc, pop, lon, lat in data["points"]:
        by.setdefault(str(cc), []).append((float(lon), float(lat), float(pop)))
    return {cc: np.array(v, dtype=np.float64) for cc, v in by.items()}


def _onshore(bus: Bus) -> bool:
    return not any(word in bus["name"].lower() for word in OFFSHORE)


@lru_cache(maxsize=1)
def load_buses() -> dict[str, tuple[int, ...]]:
    """For each country, the buses that take load: onshore, in the synchronous model, and the
    lowest voltage level of each site."""
    net = network()
    site: dict[tuple[str, int], int] = {}
    for b in net.bus_ids:
        bus = net.buses[b]
        cc = bus["country"]
        if not cc or not _onshore(bus):
            continue
        key = (cc, bus["station"])
        if key not in site or bus["kv"] < net.buses[site[key]]["kv"]:
            site[key] = b
    out: dict[str, list[int]] = {}
    for (cc, _), b in site.items():
        out.setdefault(cc, []).append(b)
    return {cc: tuple(sorted(v)) for cc, v in out.items()}


def _nearest(buses: tuple[int, ...], lon: FloatArray, lat: FloatArray) -> IndexArray:
    """Index into `buses` of the nearest bus for each point (equirectangular distance, which is
    sufficient at the scale of a country)."""
    net = network()
    blon = np.array([net.buses[b]["lon"] for b in buses])
    blat = np.array([net.buses[b]["lat"] for b in buses])
    out: IndexArray = np.empty(len(lon), dtype=np.intp)
    for s in range(0, len(lon), 2000):  # in parts, to limit the memory
        la, lo = lat[s : s + 2000, None], lon[s : s + 2000, None]
        dx = (lo - blon[None, :]) * np.cos(np.radians(la))
        dy = la - blat[None, :]
        out[s : s + 2000] = np.argmin(dx * dx + dy * dy, axis=1)
    return out


@cache
def shares(country: str) -> dict[int, float]:
    """Share of the country's load for each load bus. The shares add up to 1."""
    buses = load_buses().get(country, ())
    if not buses:
        return {}
    pts = _points().get(country)
    if pts is None or not len(pts):  # no population data: equal parts
        return {b: 1 / len(buses) for b in buses}
    near = _nearest(buses, pts[:, 0], pts[:, 1])
    pop = pts[:, 2]
    households = np.bincount(near, weights=pop, minlength=len(buses))
    activity = np.bincount(near, weights=pop**URBAN_EXPONENT, minlength=len(buses))
    weight = (
        HOUSEHOLD_SHARE * households / households.sum()
        + (1 - HOUSEHOLD_SHARE) * activity / activity.sum()
    )
    return {b: float(weight[i]) for i, b in enumerate(buses)}


def allocate(country: str, total_mw: float) -> dict[int, float]:
    """MW for each load bus of one country. The values add up to `total_mw`."""
    if total_mw <= 0:
        return {}
    return {b: total_mw * share for b, share in shares(country).items()}
