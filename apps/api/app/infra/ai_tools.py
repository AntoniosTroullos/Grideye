"""AI tools for the Infrastructure Map: find assets, look around a place, screen a connection, rank hosting capacity.

Every number comes from the grid data file or the ``ptdf-gridkit-v1`` engine and is registered as a
citation, so the assistant never estimates loadings or capacities itself. Results carry a ``map_link``
that opens the Infrastructure page on the same place and scenario.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

from sqlalchemy import select

from ..core.models import Company
from ..intel.geo import CITIES
from . import network, service
from .places import PLACES


def resolve_place(place: str) -> dict | None:
    """Substation name, then a known city. Returns lat/lon and what matched."""
    q = (place or "").strip()
    if not q:
        return None
    low = q.lower()
    for name, lat, lon in PLACES:
        if name.lower() == low:
            return {"name": name, "lat": lat, "lon": lon, "match": "place"}
    if low in CITIES:
        cc, lat, lon = CITIES[low]
        return {"name": q.title(), "lat": lat, "lon": lon, "match": "place"}
    subs = service.search_substations(q, limit=1)
    if subs:
        s = subs[0]
        return {"name": s["name"], "lat": s["lat"], "lon": s["lon"], "match": "substation", "bus_id": s["bus_id"]}
    for name, lat, lon in PLACES:
        if low in name.lower():
            return {"name": name, "lat": lat, "lon": lon, "match": "place"}
    return None


def _link(**params) -> str:
    return "/infrastructure?" + urlencode({k: v for k, v in params.items() if v is not None})


def _grid_cite(ctx) -> str:
    src = network.dataset()
    return ctx.cites.add("source", "gridkit", title=f"Transmission grid: {src['dataset']}", publisher="ENTSO-E map via GridKit / PyPSA-Eur", date=src["as_of"], origin="public_reference")


def find_grid_assets(ctx, query: str = "", country: str | None = None) -> dict:
    subs = service.search_substations(query, country.upper() if country else None, limit=12)
    cid = _grid_cite(ctx)
    return {"cite": cid, "substations": [s | {"map_link": _link(lat=s["lat"], lon=s["lon"], z=10, bus=s["bus_id"])} for s in subs],
            "note": "Substations 220 kV and above from the ENTSO-E map extract. Names are the station or a nearby place."}


def whats_near(ctx, place: str = "", lat: float | None = None, lon: float | None = None, radius_km: float = 25.0) -> dict:
    if lat is None or lon is None:
        hit = resolve_place(place)
        if not hit:
            return {"error": f"Could not place '{place}'. Give a city, a substation name or coordinates."}
        lat, lon, label = hit["lat"], hit["lon"], hit["name"]
    else:
        label = f"{lat:.3f}, {lon:.3f}"
    companies = list(ctx.db.scalars(select(Company).where(Company.org_id == ctx.principal.org_id)))
    res = service.nearby(ctx.db, ctx.principal.org_id, companies, lat, lon, radius_km)
    gc = _grid_cite(ctx)
    pc = ctx.cites.add("source", "wri-gppd", title="Power plants: WRI Global Power Plant Database v1.3 (CC BY 4.0)", publisher="World Resources Institute", date="2021", origin="public_reference")
    events = []
    for e in res["events"]:
        ec = ctx.cites.add("event", e["id"], title=e["title"], link=f"/events/{e['id']}", origin=e["data_origin"], status=e["status"])
        events.append(e | {"cite": ec})
    return {"place": label, "radius_km": res["radius_km"], "grid_cite": gc, "plants_cite": pc, "substations": res["substations"][:10], "plants": res["plants"][:10],
            "plants_total_mw": res["plants_total_mw"], "grid_projects": res["grid_projects"], "events": events, "map_link": _link(lat=lat, lon=lon, z=9)}


def screen_grid_connection(ctx, mw: float, place: str = "", substation_id: int | None = None, kind: str = "load", free_headroom_pct: float = 30.0) -> dict:
    bus_id, lat, lon = substation_id, None, None
    if bus_id is None:
        hit = resolve_place(place)
        if not hit:
            return {"error": f"Could not place '{place}'. Give a city, a substation name or a substation id."}
        bus_id, lat, lon = hit.get("bus_id"), hit["lat"], hit["lon"]
    res = network.connection_scenario(mw=mw, bus_id=bus_id, lat=lat, lon=lon, kind=kind if kind in ("load", "generation") else "load", free_headroom_pct=free_headroom_pct)
    if "error" in res:
        return res
    i = res["inputs"]
    cid = ctx.cites.add("calculation", f"conn-{i['bus_id']}-{i['mw']}-{i['kind']}-{i['free_headroom_pct']}",
                        title=f"Grid screening ({network.ENGINE}): {i['mw']:.0f} MW {i['kind']} at {i['substation']}", link=_link(tab="scenarios", bus=i["bus_id"], mw=round(i["mw"]), kind=i["kind"]),
                        origin="model")
    return {"cite": cid, "grid_cite": _grid_cite(ctx), "inputs": i, "results": res["results"], "most_affected_lines": res["lines"][:6],
            "limitations": res["limitations"], "map_link": _link(tab="scenarios", bus=i["bus_id"], mw=round(i["mw"]), kind=i["kind"])}


def rank_hosting_capacity(ctx, country: str = "BE", free_headroom_pct: float = 30.0) -> dict:
    res = network.hosting_ranking(country.upper(), round(free_headroom_pct, 1), "load", 10)
    cid = ctx.cites.add("calculation", f"hosting-{country}-{free_headroom_pct}", title=f"Hosting-capacity screening ({network.ENGINE}), {country.upper()}", link=_link(tab="scenarios", country=country.upper()), origin="model")
    return {"cite": cid, "grid_cite": _grid_cite(ctx), "country": country.upper(), "free_headroom_pct": res["free_headroom_pct"], "top_substations": res["substations"],
            "substations_screened": res["count"], "limitations": res["limitations"]}


def grid_country_facts(ctx, country: str = "BE") -> dict:
    companies = list(ctx.db.scalars(select(Company).where(Company.org_id == ctx.principal.org_id)))
    s = service.summary(companies)
    row = next((r for r in s["countries"] if r["country"] == country.upper()), None)
    if not row:
        return {"error": f"No grid data for {country}."}
    return {"grid_cite": _grid_cite(ctx), "plants_cite": ctx.cites.add("source", "wri-gppd", title="Power plants: WRI Global Power Plant Database v1.3 (CC BY 4.0)", publisher="World Resources Institute", date="2021", origin="public_reference"),
            "facts": row, "definitions": s["definitions"], "map_link": _link(tab="data", country=country.upper())}


MW_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(gw|mw)\b", re.I)


def parse_mw(text: str) -> float | None:
    m = MW_RE.search(text)
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    return v * 1000 if m.group(2).lower() == "gw" else v


def parse_place(text: str) -> str | None:
    low = text.lower()
    names = [n for n, _, _ in PLACES] + [c.title() for c in CITIES]
    hits = [(low.find(n.lower()), n) for n in names if re.search(r"(?<![a-z])" + re.escape(n.lower()) + r"(?![a-z])", low)]
    return min(hits)[1] if hits else None
