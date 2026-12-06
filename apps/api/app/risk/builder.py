"""Event picker and scenario builder (steps 3 and 4 of the GRIDEYE workflow, ``scenario-builder-v1``).

* ``exposure``: for an AI-detected event, a historical event or a hypothetical point, list the modelled
  substations, lines, plants and tracked projects within a radius, and propose disruption scenarios that fit the
  event's risk category. Being near an asset does not mean the asset fails: the proposals are "what if" options.
* ``parse``: turn a plain-language request ("Zeebrugge substation out for 3 days with low wind") into the
  structured parameters ``simulate.run`` takes. Rule-based, multilingual keywords; every field says where it
  came from so the user can correct it before running.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ..core.models import Event
from ..infra.network import _km, network
from ..reference import grid_projects
from . import taxonomy
from .radar import assess
from .simulate import CONDITIONS, _plants

VERSION = "scenario-builder-v1"

#: Which disruption fits which risk category (first = default proposal).
CATEGORY_DISRUPTIONS = {
    "sabotage_physical": ["substation_outage", "line_outage"],
    "cyber_hybrid": ["substation_outage", "line_outage"],
    "weather_climate": ["line_derate", "line_outage", "substation_outage"],
    "contractor_supply": ["plant_outage", "line_outage"],
}
DEFAULT_DISRUPTIONS = ["line_outage", "substation_outage"]


def _lines_near(lat: float, lon: float, radius_km: float) -> list[tuple[float, int]]:
    net = network()
    out = []
    for k in range(net.m):
        if not net.is_line[k]:
            continue
        _, _, a, b, *_ = net.branches[k]
        ba, bb = net.buses[a], net.buses[b]
        d = min(_km(lat, lon, ba["lat"], ba["lon"]), _km(lat, lon, bb["lat"], bb["lon"]), _km(lat, lon, (ba["lat"] + bb["lat"]) / 2, (ba["lon"] + bb["lon"]) / 2))
        if d <= radius_km:
            out.append((d, k))
    return sorted(out)


def exposure(db: Session, org_id: int, *, event_id: int | None = None, lat: float | None = None, lon: float | None = None, radius_km: float = 25.0,
             label: str | None = None) -> dict:
    net = network()
    ev = None
    cats: dict = {}
    if event_id is not None:
        ev = db.get(Event, event_id)
        if ev is None or ev.org_id != org_id:
            raise ValueError("Event not found.")
        if ev.lat is None or ev.lon is None:
            raise ValueError("This event has no location; pick a point on the map instead.")
        lat, lon = ev.lat, ev.lon
        cats = assess(ev)["categories"]
    if lat is None or lon is None:
        raise ValueError("Give an event or a point.")
    radius_km = max(2.0, min(radius_km, 100.0))
    subs = sorted(((_km(lat, lon, net.buses[b]["lat"], net.buses[b]["lon"]), b) for b in net.bus_ids), key=lambda t: t[0])
    subs = [(d, b) for d, b in subs if d <= radius_km][:12]
    lines = _lines_near(lat, lon, radius_km)[:12]
    plants = sorted(((_km(lat, lon, net.buses[p.bus]["lat"], net.buses[p.bus]["lon"]), p) for p in _plants()), key=lambda t: t[0])
    plants = [(d, p) for d, p in plants if d <= radius_km][:8]
    projects = [{"key": p["key"], "name": p["name"], "distance_km": round(_km(lat, lon, p["lat"], p["lon"]), 1)} for p in grid_projects.PROJECTS
                if _km(lat, lon, p["lat"], p["lon"]) <= radius_km * 2]

    kinds = next((CATEGORY_DISRUPTIONS[c] for c in CATEGORY_DISRUPTIONS if c in cats), DEFAULT_DISRUPTIONS)
    proposals = []
    for kind in kinds:
        if kind == "substation_outage" and subs:
            b = subs[0][1]
            proposals.append({"disruption": kind, "bus_id": b, "label": f"{net.buses[b]['name']} ({net.buses[b]['kv']} kV) out of service"})
        elif kind in ("line_outage", "line_derate") and lines:
            info = net.branch_info(lines[0][1])
            if kind == "line_outage":
                proposals.append({"disruption": kind, "line_id": info["id"], "label": f"{info['name']} ({info['kv']} kV) out of service"})
            else:
                proposals.append({"disruption": kind, "line_id": info["id"], "capacity_reduction_pct": 50, "label": f"{info['name']} derated to 50%"})
        elif kind == "plant_outage" and plants:
            p = plants[0][1]
            proposals.append({"disruption": kind, "plant_name": p.name, "label": f"{p.name} ({p.fuel}, {p.mw:.0f} MW) unavailable"})
    for pr in proposals:
        pr.update({"duration_hours": 24, "conditions": "normal"})

    return {
        "version": VERSION, "center": {"lat": lat, "lon": lon}, "radius_km": radius_km,
        "event": {"id": ev.id, "title": ev.title, "status": ev.status, "categories": cats, "geo_precision": ev.geo_precision} if ev else {"title": label or "Hypothetical point"},
        "substations": [{"bus_id": b, "name": net.buses[b]["name"], "kv": net.buses[b]["kv"], "country": net.buses[b].get("country"), "distance_km": round(d, 1)} for d, b in subs],
        "lines": [net.branch_info(k) | {"distance_km": round(d, 1)} for d, k in lines],
        "plants": [{"name": p.name, "fuel": p.fuel, "capacity_mw": p.mw, "distance_km": round(d, 1)} for d, p in plants],
        "projects": projects, "proposals": proposals,
        "note": "Exposure is proximity, not failure: an event near an asset does not mean the asset is affected. The proposals are what-if scenarios to test.",
    }


# --------------------------------------------------------------------------- plain-language parser

_KIND_WORDS = [
    ("generation_trip", r"inverter|\b\d+(?:[.,]\d+)?\s?gw\b|(solar|pv|wind|der|rooftop)\b.*\b(trip|hack|attack|disconnect|shut)|(trip|hack|attack)\b.*\b(solar|pv|inverter)"),
    ("line_derate", r"\b(derat|reduc|limit|halve|half|capacity (cut|drop))|\b\d{1,3}\s?%"),
    ("substation_outage", r"substation|umspannwerk|poste|hoogspanningsstation|\bstation\b|switchyard"),
    ("plant_outage", r"\bplant\b|centrale|kraftwerk|reactor|unit\b|nuclear|wind ?farm"),
    ("line_outage", r"\bline\b|\blink\b|cable|leitung|lijn|ligne|circuit|pylon|tower|mast"),
]
_DURATION = re.compile(r"(\d+(?:[.,]\d+)?)\s*(h|hours?|uur|stunden?|heures?|d|days?|dagen|tage|jours?|w|weeks?|weken|wochen|semaines?|months?|maanden|monate|mois)\b", re.I)
_UNIT_H = {"h": 1, "hour": 1, "uur": 1, "stunde": 1, "heure": 1, "d": 24, "day": 24, "dag": 24, "tag": 24, "jour": 24, "w": 168, "week": 168, "wek": 168, "woche": 168,
           "semaine": 168, "month": 720, "maand": 720, "monat": 720, "mois": 720}
_COUNTRY_WORDS = {"BE": r"belgi|belg", "DE": r"german|deutsch|duits|allemagne", "NL": r"netherlands|dutch|nederland", "FR": r"france|french|frankrijk"}
_CONDITION_WORDS = {"low_wind": r"low wind|windstil|weinig wind|dunkelflaute|no wind", "high_wind": r"high wind|storm|strong wind|veel wind",
                    "high_solar": r"sunny|high solar|heat ?wave", "high_demand": r"cold|winter peak|high demand|peak demand|koude", "low_demand": r"low demand|holiday|night"}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _find_bus(text: str) -> tuple[int, str] | None:
    net = network()
    low = f" {_norm(text)} "
    best = None
    for b in net.bus_ids:
        name = net.buses[b]["name"]
        if name.lower().startswith("near "):
            continue
        n = _norm(name)
        if len(n) >= 3 and f" {n} " in low and (best is None or len(n) > len(_norm(net.buses[best]["name"])) or net.buses[b]["kv"] > net.buses[best]["kv"]):
            best = b
    return (best, net.buses[best]["name"]) if best is not None else None


def _find_plant(text: str) -> str | None:
    """Full plant name in the text, else the largest plant whose first word (4+ letters) is in the text ("Doel" -> DOEL 4)."""
    low = f" {_norm(text)} "
    plants = _plants()
    full = [p for p in plants if len(_norm(p.name)) >= 3 and f" {_norm(p.name)} " in low]
    if full:
        return max(full, key=lambda p: p.mw).name
    first = [p for p in plants if len((_norm(p.name).split() or [""])[0]) >= 4 and f" {_norm(p.name).split()[0]} " in low]
    return max(first, key=lambda p: p.mw).name if first else None


def _find_line(text: str, bus: int | None) -> int | None:
    """A line between two named substations, or the highest-voltage line at the named one."""
    net = network()
    low = f" {_norm(text)} "
    named = [b for b in net.bus_ids if not net.buses[b]["name"].lower().startswith("near ") and len(_norm(net.buses[b]["name"])) >= 3
             and f" {_norm(net.buses[b]['name'])} " in low]
    for k, br in enumerate(net.branches):
        if br[0] == "line" and br[2] in named and br[3] in named and br[2] != br[3]:
            return br[1]
    if bus is not None:
        cands = [(br[6] or 0, br[1]) for br in net.branches if br[0] == "line" and bus in (br[2], br[3])]
        if cands:
            return max(cands)[1]
    return None


def parse(text: str) -> dict:
    """Plain language -> simulation parameters, with the reason for each field and what is still missing."""
    low = (text or "").lower()
    why: dict[str, str] = {}
    kind = next((k for k, pat in _KIND_WORDS if re.search(pat, low)), "substation_outage")
    why["disruption"] = f"keyword match ({kind.replace('_', ' ')})" if any(re.search(p, low) for _, p in _KIND_WORDS) else "default: no disruption keyword found"
    params: dict = {"disruption": kind}
    bus = _find_bus(text)
    plant = _find_plant(text) if kind == "plant_outage" else None
    if kind == "substation_outage":
        if bus:
            params["bus_id"], why["bus_id"] = bus[0], f"substation named in the text: {bus[1]}"
    elif kind in ("line_outage", "line_derate"):
        line = _find_line(text, bus[0] if bus else None)
        if line is not None:
            params["line_id"] = line
            why["line_id"] = "line between the two substations named in the text, or the highest-voltage line at the one named"
        if kind == "line_derate":
            m = re.search(r"(\d{1,3})\s?%", low)
            params["capacity_reduction_pct"] = float(m.group(1)) if m else 50.0
            why["capacity_reduction_pct"] = "percentage in the text" if m else "default 50%"
    elif kind == "plant_outage" and plant:
        params["plant_name"], why["plant_name"] = plant, "plant named in the text"
    m = _DURATION.search(low)
    if m:
        unit = m.group(2).lower().rstrip("s")
        unit = next((u for u in _UNIT_H if unit.startswith(u)), "h")
        params["duration_hours"] = float(m.group(1).replace(",", ".")) * _UNIT_H[unit]
        why["duration_hours"] = f"'{m.group(0)}' in the text"
    else:
        params["duration_hours"], why["duration_hours"] = 24.0, "default 24 h"
    cond = next((c for c, pat in _CONDITION_WORDS.items() if re.search(pat, low)), "normal")
    params["conditions"], why["conditions"] = cond, ("keyword in the text" if cond != "normal" else "default: average conditions")
    if kind == "generation_trip":
        m = re.search(r"(\d+(?:[.,]\d+)?)\s?(gw|mw)\b", low)
        mw = float(m.group(1).replace(",", ".")) * (1000 if m and m.group(2) == "gw" else 1) if m else 3000.0
        params["mw"], why["mw"] = mw, (f"'{m.group(0)}' in the text" if m else "default 3,000 MW (the reference incident)")
        cc = next((c for c, pat in _COUNTRY_WORDS.items() if re.search(pat, low)), "BE")
        params["country"], why["country"] = cc, ("country named in the text" if re.search(_COUNTRY_WORDS[cc], low) else "default Belgium")
    need = {"generation_trip": "mw", "substation_outage": "bus_id", "line_outage": "line_id", "line_derate": "line_id", "plant_outage": "plant_name"}[kind]
    missing = [] if need in params else [need]
    return {"version": VERSION, "text": text, "params": params, "why": why, "missing": missing, "conditions_available": list(CONDITIONS),
            "categories": taxonomy.tag(text),
            "note": "Rule-based reading of the request. Check the fields before running; pick the asset on the map if one is missing."}
