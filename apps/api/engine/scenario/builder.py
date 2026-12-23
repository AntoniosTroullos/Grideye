"""Exposure of the grid model near a point, and the reading of a plain-language outage request
(`scenario-builder-v1`).

Port of the reference project's `risk/builder.py` (TASKS.md T5.7).

* `exposure`: the substations, lines, plants and tracked projects of the model within a radius
  of a point, and outage proposals that fit the risk categories of the event. To be near an
  asset does not mean that the asset fails: the proposals are "what if" options.
* `parse`: a plain-language request ("Zeebrugge substation out for 3 days with low wind") as
  the inputs of an outage. Rules with keywords in EN, NL, FR and DE. Each field says where it
  came from, so that a person can correct it before the run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict

from engine.grid import physics
from engine.grid.dcflow import Conditions
from engine.grid.network import BranchRef, km, network
from engine.grid.plants import Plant, attached_plants
from engine.scenario.context import TrackedProject
from engine.scenario.spec import OutageDisruption, OutageParams

BUILDER_VERSION = "scenario-builder-v1"

#: The disruptions that fit a risk category (taxonomy-v1). The first one is the main proposal.
CATEGORY_DISRUPTIONS: dict[str, tuple[OutageDisruption, ...]] = {
    "sabotage_physical": ("substation_outage", "line_outage"),
    "cyber_hybrid": ("substation_outage", "line_outage"),
    "weather_climate": ("line_derate", "line_outage", "substation_outage"),
    "contractor_supply": ("plant_outage", "line_outage"),
}
DEFAULT_DISRUPTIONS: tuple[OutageDisruption, ...] = ("line_outage", "substation_outage")
EXPOSURE_NOTE = (
    "Exposure is distance, not failure: an event near an asset does not mean that the asset is "
    "affected. The proposals are what-if scenarios to test."
)


class NearbySubstation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bus_id: int
    name: str
    kv: int
    country: str | None
    distance_km: float


class NearbyLine(BranchRef):
    distance_km: float


class NearbyPlant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    fuel: str
    capacity_mw: float
    distance_km: float


class NearbyProject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    name: str
    distance_km: float


class OutageProposal(BaseModel):
    """One what-if outage of an asset near the point."""

    model_config = ConfigDict(extra="forbid")

    label: str
    params: OutageParams


class Exposure(BaseModel):
    """What the grid model has near a point."""

    model_config = ConfigDict(extra="forbid")

    model_version: str = BUILDER_VERSION
    lat: float
    lon: float
    radius_km: float
    substations: list[NearbySubstation]
    lines: list[NearbyLine]
    plants: list[NearbyPlant]
    projects: list[NearbyProject]
    proposals: list[OutageProposal]
    note: str = EXPOSURE_NOTE


def _lines_near(lat: float, lon: float, radius_km: float) -> list[tuple[float, int]]:
    net = network()
    out: list[tuple[float, int]] = []
    for k, br in enumerate(net.branches):
        if br.kind != "line":
            continue
        a, b = net.buses[br.b0], net.buses[br.b1]
        d = min(
            km(lat, lon, a["lat"], a["lon"]),
            km(lat, lon, b["lat"], b["lon"]),
            km(lat, lon, (a["lat"] + b["lat"]) / 2, (a["lon"] + b["lon"]) / 2),
        )
        if d <= radius_km:
            out.append((d, k))
    return sorted(out)


def exposure(
    lat: float,
    lon: float,
    *,
    radius_km: float = 25.0,
    categories: list[str] | None = None,
    projects: list[TrackedProject] | None = None,
) -> Exposure:
    """The model assets within `radius_km` of a point, with outage proposals."""
    net = network()
    radius_km = max(2.0, min(radius_km, 100.0))
    subs = sorted((km(lat, lon, net.buses[b]["lat"], net.buses[b]["lon"]), b) for b in net.bus_ids)
    subs = [(d, b) for d, b in subs if d <= radius_km][:12]
    lines = _lines_near(lat, lon, radius_km)[:12]
    near_plants: list[tuple[float, Plant]] = sorted(
        (
            (km(lat, lon, net.buses[p.bus]["lat"], net.buses[p.bus]["lon"]), p)
            for p in attached_plants()
        ),
        key=lambda item: item[0],
    )
    near_plants = [(d, p) for d, p in near_plants if d <= radius_km][:8]
    near_projects = [
        NearbyProject(key=p.key, name=p.name, distance_km=round(km(lat, lon, p.lat, p.lon), 1))
        for p in projects or []
        if p.lat is not None and p.lon is not None and km(lat, lon, p.lat, p.lon) <= radius_km * 2
    ]

    cats = categories or []
    kinds = next(
        (CATEGORY_DISRUPTIONS[c] for c in CATEGORY_DISRUPTIONS if c in cats), DEFAULT_DISRUPTIONS
    )
    proposals: list[OutageProposal] = []
    for kind in kinds:
        if kind == "substation_outage" and subs:
            bus = net.buses[subs[0][1]]
            proposals.append(
                OutageProposal(
                    label=f"{bus['name']} ({bus['kv']} kV) out of service",
                    params=OutageParams(disruption=kind, bus_id=bus["id"]),
                )
            )
        elif kind in ("line_outage", "line_derate") and lines:
            ref = net.branch_ref(lines[0][1])
            if kind == "line_outage":
                proposals.append(
                    OutageProposal(
                        label=f"{ref.name} ({ref.kv} kV) out of service",
                        params=OutageParams(disruption=kind, line_id=ref.id),
                    )
                )
            else:
                proposals.append(
                    OutageProposal(
                        label=f"{ref.name} derated to 50%",
                        params=OutageParams(
                            disruption=kind, line_id=ref.id, capacity_reduction_pct=50
                        ),
                    )
                )
        elif kind == "plant_outage" and near_plants:
            plant = near_plants[0][1]
            proposals.append(
                OutageProposal(
                    label=f"{plant.name} ({plant.fuel}, {plant.mw:.0f} MW) unavailable",
                    params=OutageParams(disruption=kind, plant_name=plant.name),
                )
            )

    return Exposure(
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        substations=[
            NearbySubstation(
                bus_id=b,
                name=net.buses[b]["name"],
                kv=net.buses[b]["kv"],
                country=net.buses[b]["country"],
                distance_km=round(d, 1),
            )
            for d, b in subs
        ],
        lines=[
            NearbyLine(**net.branch_ref(k).model_dump(), distance_km=round(d, 1)) for d, k in lines
        ],
        plants=[
            NearbyPlant(name=p.name, fuel=p.fuel, capacity_mw=p.mw, distance_km=round(d, 1))
            for d, p in near_plants
        ],
        projects=near_projects,
        proposals=proposals,
    )


# --- plain-language reading -------------------------------------------------------------------

_KIND_WORDS: list[tuple[OutageDisruption, str]] = [
    (
        "interconnector_outage",
        r"interconnect|\bnemo\b|alegro|britned|\bifa2?\b|eleclink|border (line|link|flow)",
    ),
    (
        "generation_trip",
        r"inverter|\b\d+(?:[.,]\d+)?\s?gw\b"
        r"|(solar|pv|wind|der|rooftop)\b.*\b(trip|hack|attack|disconnect|shut)"
        r"|(trip|hack|attack)\b.*\b(solar|pv|inverter)",
    ),
    ("line_derate", r"\b(derat|reduc|limit|halve|half|capacity (cut|drop))|\b\d{1,3}\s?%"),
    (
        "substation_outage",
        r"substation|umspannwerk|poste|hoogspanningsstation|\bstation\b|switchyard",
    ),
    ("plant_outage", r"\bplant\b|centrale|kraftwerk|reactor|unit\b|nuclear|wind ?farm"),
    ("line_outage", r"\bline\b|\blink\b|cable|leitung|lijn|ligne|circuit|pylon|tower|mast"),
]
DURATION = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(h|hours?|uur|stunden?|heures?|d|days?|dagen|tage|jours?"
    r"|w|weeks?|weken|wochen|semaines?|months?|maanden|monate|mois)\b",
    re.IGNORECASE,
)
UNIT_HOURS: dict[str, float] = {
    "h": 1,
    "hour": 1,
    "uur": 1,
    "stunde": 1,
    "heure": 1,
    "d": 24,
    "day": 24,
    "dag": 24,
    "tag": 24,
    "jour": 24,
    "w": 168,
    "week": 168,
    "wek": 168,
    "woche": 168,
    "semaine": 168,
    "month": 720,
    "maand": 720,
    "monat": 720,
    "mois": 720,
}
COUNTRY_WORDS: dict[str, str] = {
    "BE": r"belgi|belg",
    "DE": r"german|deutsch|duits|allemagne",
    "NL": r"netherlands|dutch|nederland",
    "FR": r"france|french|frankrijk",
}
CONDITION_WORDS: dict[Conditions, str] = {
    "low_wind": r"low wind|windstil|weinig wind|dunkelflaute|no wind",
    "high_wind": r"high wind|storm|strong wind|veel wind",
    "high_solar": r"sunny|high solar|heat ?wave",
    "high_demand": r"cold|winter peak|high demand|peak demand|koude",
    "low_demand": r"low demand|holiday|night",
}
_NEEDS: dict[OutageDisruption, str] = {
    "generation_trip": "mw",
    "substation_outage": "bus_id",
    "line_outage": "line_id",
    "line_derate": "line_id",
    "plant_outage": "plant_name",
    "interconnector_outage": "interconnector",
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def duration_hours(text: str) -> tuple[float, str] | None:
    """The first duration of a text in hours, with the words that gave it."""
    m = DURATION.search(text.lower())
    if not m:
        return None
    unit = m.group(2).lower().rstrip("s")
    unit = next((u for u in UNIT_HOURS if unit.startswith(u)), "h")
    return float(m.group(1).replace(",", ".")) * UNIT_HOURS[unit], m.group(0)


def conditions_in(text: str) -> Conditions | None:
    low = text.lower()
    return next((c for c, pattern in CONDITION_WORDS.items() if re.search(pattern, low)), None)


def _named_buses(text: str) -> list[int]:
    net = network()
    low = f" {_norm(text)} "
    out: list[int] = []
    for b in net.bus_ids:
        name = net.buses[b]["name"]
        if name.lower().startswith("near "):
            continue
        norm = _norm(name)
        if len(norm) >= 3 and f" {norm} " in low:
            out.append(b)
    return out


def _find_bus(text: str) -> int | None:
    """The substation that the text names: the longest name, then the highest voltage."""
    net = network()
    best: int | None = None
    for b in _named_buses(text):
        if (
            best is None
            or len(_norm(net.buses[b]["name"])) > len(_norm(net.buses[best]["name"]))
            or net.buses[b]["kv"] > net.buses[best]["kv"]
        ):
            best = b
    return best


def find_plant(text: str) -> str | None:
    """The full plant name in the text. If there is none: the largest plant whose first word
    (4 letters or more) is in the text ("Doel" gives DOEL 4)."""
    low = f" {_norm(text)} "
    plants = attached_plants()
    full = [p for p in plants if len(_norm(p.name)) >= 3 and f" {_norm(p.name)} " in low]
    if full:
        return max(full, key=lambda p: p.mw).name
    first = [
        p
        for p in plants
        if len((_norm(p.name).split() or [""])[0]) >= 4 and f" {_norm(p.name).split()[0]} " in low
    ]
    return max(first, key=lambda p: p.mw).name if first else None


def _find_line(text: str, bus: int | None) -> int | None:
    """A line between two named substations, or the line with the highest voltage at the one
    named substation."""
    net = network()
    named = set(_named_buses(text))
    for br in net.branches:
        if br.kind == "line" and br.b0 in named and br.b1 in named and br.b0 != br.b1:
            return br.id
    if bus is not None:
        candidates = [
            (br.kv or 0, br.id)
            for br in net.branches
            if br.kind == "line" and bus in (br.b0, br.b1)
        ]
        if candidates:
            return max(candidates)[1]
    return None


@dataclass
class ParsedOutage:
    """An outage request as inputs, with the source of each field and the field that is missing."""

    disruption: OutageDisruption
    duration_hours: float
    conditions: Conditions
    line_id: int | None = None
    bus_id: int | None = None
    plant_name: str | None = None
    capacity_reduction_pct: float | None = None
    country: str | None = None
    mw: float | None = None
    interconnector: str | None = None
    why: dict[str, str] = field(default_factory=dict)
    missing: str | None = None

    def params(self) -> OutageParams:
        return OutageParams(
            disruption=self.disruption,
            line_id=self.line_id,
            bus_id=self.bus_id,
            plant_name=self.plant_name,
            capacity_reduction_pct=self.capacity_reduction_pct,
            country=self.country,
            mw=self.mw,
            interconnector=self.interconnector,
        )


def parse(text: str) -> ParsedOutage:
    """Plain language as outage inputs. Check `missing` before a run."""
    low = text.lower()
    found = next((k for k, pattern in _KIND_WORDS if re.search(pattern, low)), None)
    kind: OutageDisruption = found or "substation_outage"
    duration = duration_hours(text)
    cond = conditions_in(text)
    out = ParsedOutage(
        disruption=kind,
        duration_hours=duration[0] if duration else 24.0,
        conditions=cond or "normal",
    )
    out.why["disruption"] = (
        f"keyword match ({kind.replace('_', ' ')})"
        if found
        else "default: no disruption keyword found"
    )
    out.why["duration_hours"] = f"'{duration[1]}' in the text" if duration else "default 24 h"
    out.why["conditions"] = "keyword in the text" if cond else "default: average conditions"

    bus = _find_bus(text)
    if kind == "substation_outage":
        if bus is not None:
            out.bus_id = bus
            out.why["bus_id"] = f"substation named in the text: {network().buses[bus]['name']}"
    elif kind in ("line_outage", "line_derate"):
        line = _find_line(text, bus)
        if line is not None:
            out.line_id = line
            out.why["line_id"] = (
                "line between the two substations named in the text, or the highest-voltage "
                "line at the one named"
            )
        if kind == "line_derate":
            m = re.search(r"(\d{1,3})\s?%", low)
            pct = float(m.group(1)) if m else 50.0
            out.capacity_reduction_pct = min(pct, 99.0)
            out.why["capacity_reduction_pct"] = "percentage in the text" if m else "default 50%"
    elif kind == "plant_outage":
        plant = find_plant(text)
        if plant:
            out.plant_name = plant
            out.why["plant_name"] = "plant named in the text"
    elif kind == "interconnector_outage":
        named = next(
            (
                key
                for word in re.findall(r"[a-z0-9-]+", low)
                if (key := physics.interconnector_key(word))
            ),
            None,
        )
        if named:
            out.interconnector = named
            out.why["interconnector"] = "interconnector named in the text"
    else:  # generation_trip
        m = re.search(r"(\d+(?:[.,]\d+)?)\s?(gw|mw)\b", low)
        if m:
            out.mw = float(m.group(1).replace(",", ".")) * (1000 if m.group(2) == "gw" else 1)
            out.why["mw"] = f"'{m.group(0)}' in the text"
        else:
            out.mw = 3000.0
            out.why["mw"] = "default 3,000 MW (the reference incident)"
        named = next((c for c, pattern in COUNTRY_WORDS.items() if re.search(pattern, low)), None)
        out.country = named or "BE"
        out.why["country"] = "country named in the text" if named else "default Belgium"
    needed = _NEEDS[kind]
    out.missing = needed if getattr(out, needed) is None else None
    return out
