"""Infrastructure Map read model: grid layers, country summaries, asset search and "what is near here".

Everything here is public reference data (``data_origin = public_reference``) except events, which
keep their own origin and evidence status. No database tables: the grid file ships with the code.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Company, Event
from ..reference import grid_projects
from ..reference import plants as plant_ref
from .network import _km, dataset

COUNTRY_NAMES = {"BE": "Belgium", "NL": "Netherlands", "LU": "Luxembourg", "FR": "France", "DE": "Germany", "CH": "Switzerland", "AT": "Austria",
                 "CZ": "Czechia", "DK": "Denmark", "PL": "Poland", "GB": "Great Britain"}
TSO = {"BE": "Elia", "NL": "TenneT NL", "LU": "Creos", "FR": "RTE", "DE": "50Hertz, Amprion, TenneT DE, TransnetBW", "CH": "Swissgrid", "AT": "APG",
       "CZ": "ČEPS", "DK": "Energinet", "PL": "PSE", "GB": "National Grid (NESO)"}
ELIA_GROUP = {"BE": "Elia Transmission Belgium", "DE": "50Hertz (north-east Germany)"}


# 50Hertz control area (Berlin, Brandenburg, Mecklenburg-Vorpommern, Saxony, Saxony-Anhalt, Thuringia, Hamburg),
# a coarse outline good enough to tag 220-380 kV assets on the map. Elia = everything in Belgium.
_50HZ = [(9.7, 53.75), (11.0, 54.25), (14.4, 54.3), (14.4, 53.3), (14.9, 52.4), (14.6, 51.0), (15.05, 50.85), (14.3, 50.85),
         (12.1, 50.2), (11.9, 50.45), (10.1, 50.5), (9.9, 51.35), (10.6, 51.6), (10.75, 52.6), (11.0, 52.95), (10.6, 53.4), (9.7, 53.4)]


def _in_poly(lon: float, lat: float, poly: list[tuple[float, float]]) -> bool:
    inside, j = False, len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def elia_operator(bus: dict) -> str | None:
    """'Elia' for Belgian buses, '50Hertz' inside the 50Hertz control area, else None (approximate, by location)."""
    if bus.get("country") == "BE":
        return "Elia"
    if bus.get("country") == "DE" and _in_poly(bus["lon"], bus["lat"], _50HZ):
        return "50Hertz"
    return None


def _op(*buses: dict) -> str | None:
    ops = [o for o in (elia_operator(b) for b in buses) if o]
    return ops[0] if ops else None


def _source() -> dict:
    d = dataset()
    return {"dataset": d["dataset"], "license": d["license"], "attribution": d["attribution"], "as_of": d["as_of"]}


def _op_point(coords: list, buses: list[dict]) -> str | None:
    """Elia Group if either end of a planned line is nearest to an Elia or 50Hertz substation (by location, approximate)."""
    ends = []
    for lon, lat in (coords[0], coords[-1]):
        b = min(buses, key=lambda x: (x["lon"] - lon) ** 2 + (x["lat"] - lat) ** 2)
        if (b["lon"] - lon) ** 2 + (b["lat"] - lat) ** 2 < 0.3 ** 2:
            ends.append(b)
    return _op(*ends)


@lru_cache(maxsize=1)
def grid_geojson() -> dict:
    """Lines, HVDC links, substations and TYNDP projects as GeoJSON for the map (about 1 MB, cache it client-side)."""
    d = dataset()
    buses = {b["id"]: b for b in d["buses"]}
    degree: dict[int, int] = defaultdict(int)
    for ln in d["lines"]:
        degree[ln["b0"]] += 1
        degree[ln["b1"]] += 1
    lines = [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": ln["coords"]},
              "properties": {"id": ln["id"], "kv": ln["kv"], "circuits": ln["circuits"], "km": ln["km"], "underground": ln["underground"], "status": "under_construction" if ln["uc"] else "in_service",
                             "tie_line": ln["tie"], "name": f"{buses[ln['b0']]['name']} – {buses[ln['b1']]['name']}",
                             "countries": sorted({c for c in (buses[ln["b0"]].get("country"), buses[ln["b1"]].get("country")) if c}),
                             "operator": _op(buses[ln["b0"]], buses[ln["b1"]])}}
             for ln in d["lines"] if len(ln["coords"]) >= 2]
    links = [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": lk["coords"]},
              "properties": {"id": lk["id"], "km": lk["km"], "status": "under_construction" if lk["uc"] else "in_service", "mw": lk["mw"], "name": lk["name"] or "HVDC link",
                             "operator": _op(*(buses[x] for x in (lk["b0"], lk["b1"]) if x in buses))}}
             for lk in d["links"] if len(lk["coords"]) >= 2]
    subs = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [b["lon"], b["lat"]]},
             "properties": {"id": b["id"], "name": b["name"], "kv": b["kv"], "country": b.get("country"), "symbol": b["symbol"], "hvdc": b["dc"],
                            "status": "under_construction" if b["uc"] else "in_service", "lines": degree.get(b["id"], 0), "operator": elia_operator(b)}}
            for b in d["buses"] if b["symbol"] != "joint"]
    projects = [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": p["coords"]},
                 "properties": {**{k: p[k] for k in ("id", "kind", "status", "build_year", "kv", "km", "url", "tyndp_id")}, "operator": _op_point(p["coords"], d["buses"])}} for p in d["projects"]]
    fc = lambda f: {"type": "FeatureCollection", "features": f}
    return {"lines": fc(lines), "links": fc(links), "substations": fc(subs), "tyndp": fc(projects), "source": _source(),
            "tyndp_attribution": d["projects_attribution"], "data_origin": "public_reference"}


def summary(companies: list[Company]) -> dict:
    """Per-country facts for the Data view: circuit length by voltage, substations, interconnections, plants by fuel."""
    d = dataset()
    buses = {b["id"]: b for b in d["buses"]}
    rows: dict[str, dict] = {}

    def row(cc: str) -> dict:
        return rows.setdefault(cc, {"country": cc, "name": COUNTRY_NAMES.get(cc, cc), "tso": TSO.get(cc), "elia_group": ELIA_GROUP.get(cc),
                                    "circuit_km": {"220": 0.0, "300": 0.0, "380": 0.0}, "substations": 0, "cross_border_lines": 0, "under_construction_km": 0.0,
                                    "plants_mw": defaultdict(float), "plants": 0})

    for b in d["buses"]:
        if b.get("country") and b["symbol"] != "joint":
            row(b["country"])["substations"] += 1
    for ln in d["lines"]:
        c0, c1 = buses[ln["b0"]].get("country"), buses[ln["b1"]].get("country")
        for cc in {c for c in (c0, c1) if c}:
            share = 0.5 if c0 and c1 and c0 != c1 else 1.0
            r = row(cc)
            if ln["uc"]:
                r["under_construction_km"] += ln["km"] * ln["circuits"] * share
            else:
                r["circuit_km"][str(ln["kv"])] = r["circuit_km"].get(str(ln["kv"]), 0.0) + ln["km"] * ln["circuits"] * share
            if c0 and c1 and c0 != c1:
                r["cross_border_lines"] += 1
    pl = plant_ref.plants(companies, countries=set(COUNTRY_NAMES))
    for f in pl["features"]:
        p = f["properties"]
        r = row(p["country"])
        r["plants_mw"][p["fuel"]] += p["capacity_mw"]
        r["plants"] += 1
    out = []
    for r in rows.values():
        r["circuit_km"] = {k: round(v) for k, v in r["circuit_km"].items()}
        r["total_circuit_km"] = sum(r["circuit_km"].values())
        r["under_construction_km"] = round(r["under_construction_km"])
        r["plants_mw"] = {k: round(v) for k, v in sorted(r["plants_mw"].items(), key=lambda kv: -kv[1])}
        r["plants_total_mw"] = sum(r["plants_mw"].values())
        out.append(r)
    out.sort(key=lambda r: (r["country"] not in ("BE", "DE"), -r["total_circuit_km"]))
    return {"countries": out, "grid_source": _source(), "plants_source": {"dataset": pl["dataset"], "license": pl["license"], "attribution": pl["attribution"], "as_of": pl["as_of"]},
            "definitions": {"circuit_km": "Route length times number of circuits, 220-380 kV, lines in service. Cross-border lines are split half per country.",
                            "plants_mw": "Installed capacity of plants of 50 MW or more (WRI Global Power Plant Database, data to 2021).",
                            "substations": "Stations on the ENTSO-E map extract (220 kV and above), not counting line joints."},
            "data_origin": "public_reference"}


def search_substations(query: str, country: str | None = None, limit: int = 15) -> list[dict]:
    q = query.strip().lower()
    out = []
    for b in dataset()["buses"]:
        if b["symbol"] == "joint" or (country and b.get("country") != country):
            continue
        if q and q not in b["name"].lower():
            continue
        out.append({"bus_id": b["id"], "name": b["name"], "kv": b["kv"], "country": b.get("country"), "lat": b["lat"], "lon": b["lon"], "hvdc": b["dc"]})
        if len(out) >= limit:
            break
    return out


def nearby(db: Session, org_id: int, companies: list[Company], lat: float, lon: float, radius_km: float = 25.0, days: int = 90) -> dict:
    """Substations, plants, tracked grid projects and located events within ``radius_km``."""
    radius_km = max(1.0, min(radius_km, 150.0))
    subs = []
    for b in dataset()["buses"]:
        if b["symbol"] == "joint":
            continue
        dd = _km(lat, lon, b["lat"], b["lon"])
        if dd <= radius_km:
            subs.append({"bus_id": b["id"], "name": b["name"], "kv": b["kv"], "country": b.get("country"), "distance_km": round(dd, 1), "data_origin": "public_reference"})
    subs.sort(key=lambda r: r["distance_km"])
    plants = []
    for f in plant_ref.plants(companies)["features"]:
        lo, la = f["geometry"]["coordinates"]
        dd = _km(lat, lon, la, lo)
        if dd <= radius_km:
            p = f["properties"]
            plants.append({"name": p["name"], "fuel": p["fuel"], "capacity_mw": p["capacity_mw"], "owner": p["owner"], "company_id": p["company_id"], "distance_km": round(dd, 1),
                           "data_origin": "public_reference"})
    plants.sort(key=lambda r: r["distance_km"])
    projects = [{"key": p["key"], "name": p["name"], "kind": p["kind"], "stage": p["stage"], "distance_km": round(_km(lat, lon, p["lat"], p["lon"]), 1), "data_origin": "public_reference"}
                for p in grid_projects.PROJECTS if _km(lat, lon, p["lat"], p["lon"]) <= radius_km]
    evs = db.scalars(select(Event).where(Event.org_id == org_id, Event.is_noise.is_(False), Event.status != "superseded", Event.lat.is_not(None),
                                         Event.geo_precision.in_(["point", "city"]), Event.first_published_at >= utcnow() - timedelta(days=days))).unique().all()
    events = []
    for e in evs:
        dd = _km(lat, lon, e.lat, e.lon)
        if dd <= radius_km:
            events.append({"id": e.id, "title": e.title, "status": e.status, "priority": e.priority, "distance_km": round(dd, 1), "geo_precision": e.geo_precision,
                           "data_origin": e.data_origin, "published_at": e.first_published_at.isoformat() if e.first_published_at else None})
    events.sort(key=lambda r: (r["priority"], r["distance_km"]))
    return {"center": {"lat": lat, "lon": lon}, "radius_km": radius_km, "substations": subs[:25], "plants": plants[:25], "grid_projects": projects, "events": events[:15],
            "plants_total_mw": round(sum(p["capacity_mw"] for p in plants)), "grid_source": _source()}
