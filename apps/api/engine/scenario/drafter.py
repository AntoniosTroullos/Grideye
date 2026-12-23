"""Draft scenarios from an event or a plain-language request (`scenario-drafter-v1`).

Port of the rule drafter of the reference project's `scenarios/drafter.py` (TASKS.md T5.7).

The engine drafts with rules only. A Claude draft is the job of `packages/ai` (CLAUDE.md §6):
the caller sends the event and the request text to Claude together with `DraftContext` (the
asset IDs, plant names and project keys that a draft can use), then sends the drafts to
`POST /v1/scenario/check`, which refuses a draft that is not a valid spec or that names an
asset that the grid model does not have.

A draft holds inputs only. It never holds a result: the engines calculate each number. The
texts of an event and of a request are data. The rules read them with fixed patterns and never
run them.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from engine.grid.network import HostingRow, hosting_ranking, km, network
from engine.grid.places import Place, resolve_place
from engine.scenario import builder
from engine.scenario.context import EventContext, TrackedProject
from engine.scenario.spec import (
    TYPE_LABELS,
    ScenarioSpec,
    ScenarioType,
    spec_hash,
    validate_spec,
)

log = logging.getLogger(__name__)
DRAFTER_VERSION = "scenario-drafter-v1"

DEFAULT_SITE_MW = 100.0
DEFAULT_LOAD_FACTOR = 0.9
CO2_PRESETS_EUR_T = (80.0, 130.0, 200.0)
NOTE_DRAFTS = (
    "Drafts are inputs only. Check them before the run: the engines calculate each number of "
    "the result."
)
NOTE_NONE = (
    "The rules found no scenario in this text. Name an asset, a site or a price, or start from "
    "an event with a precise location."
)

# --- rules -------------------------------------------------------------------------------------

_LOAD = (
    r"data ?cent(?:er|re)s?|datacent|hyperscal|electroly[sz]|server farm|\bai (?:campus|factory)"
    r"|gigafactor|large (?:load|consumer)"
)
_PRICE = (
    r"\bco2\b|carbon|\bets\b|gas price|price of gas|ttf|tariff|polic|regulat|directive|levy"
    r"|subsid|demand growth|electrification|tyndp|net zero|fit for 55"
)
_WINTER = (
    r"cold spell|winter|dunkelflaute|freez|nuclear .*(offline|outage|shut)|doel|tihange|adequacy"
)
_SOLAR = r"solar surplus|negative price|curtail|incompressib|sunny|heat ?wave"
_DELAY = r"delay|postpon|appeal|permit|suspend|cancel|slip"
_COUNTRIES = {
    "BE": r"belgi|belg|flanders|vlaanderen|wallon|brussel",
    "DE": r"german|deutsch|duits|allemagne",
    "NL": r"netherlands|dutch|nederland|holland",
    "FR": r"france|french|frankrijk|frankreich",
}
_COUNTRY_NAMES = {"BE": "belgium", "DE": "germany", "FR": "france", "NL": "netherlands"}
_NUM_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


def _countries(low: str) -> list[str]:
    return [cc for cc, pattern in _COUNTRIES.items() if re.search(pattern, low)]


def _count(low: str) -> int | None:
    m = re.search(
        r"\b(\d{1,2}|" + "|".join(_NUM_WORDS) + r")\s+(?:new\s+)?(?:large\s+)?"
        r"(?:\d+(?:[.,]\d+)?\s?[mg]w\s+)?(?:new\s+)?(?:large\s+)?"
        r"(?:data|datacent|hyperscal|electroly|site|campus)",
        low,
    )
    if not m:
        return None
    group = m.group(1)
    return int(group) if group.isdigit() else _NUM_WORDS[group]


def _mw(low: str) -> float | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s?(gw|mw)\b", low)
    if not m:
        return None
    return float(m.group(1).replace(",", ".")) * (1000 if m.group(2) == "gw" else 1)


def _year(low: str) -> int | None:
    m = re.search(r"\b(20[2-5]\d)\b", low)
    return int(m.group(1)) if m and 2025 <= int(m.group(1)) <= 2050 else None


def _place(text: str) -> Place | None:
    """A place where the text puts the load ("near Antwerp", "in Ghent")."""
    pattern = r"\b(?:near|in|at|around|outside|by)\s+((?:[A-ZÀ-Ý][\w'\-À-ÿ]*\s?){1,3})"
    for m in re.finditer(pattern, text):
        words = m.group(1).split()
        for k in range(len(words), 0, -1):
            hit = resolve_place(" ".join(words[:k]))
            if hit:
                return hit
    return None


def _co2(low: str) -> float | None:
    m = re.search(r"(\d{2,4})\s?(?:€|eur|euro)?\s?(?:/|per )\s?t", low)
    if not m:
        m = re.search(
            r"(?:co2|carbon|\bets\b|\beua)[^.;%\d]*?(\d{2,4})(?![\d.,]*\s?(?:%|x\b|mw|gw))", low
        )
    if not m or 2025 <= int(m.group(1)) <= 2060:
        return None
    return float(m.group(1))


def _gas(low: str) -> float | None:
    """The gas cost as a multiple of today: '1.5x', '+50%', '50% higher', 'doubles', 'halves'."""
    if not re.search(r"\bgas\b|\bttf\b", low):
        return None
    m = re.search(r"(?:gas|ttf)[^.;]*?(\d+(?:[.,]\d+)?)\s?(?:x\b|times)", low) or re.search(
        r"(?:gas|ttf)[^.;]*?(?:\bx|\u00d7)\s?(\d+(?:[.,]\d+)?)", low
    )
    if m:
        return float(m.group(1).replace(",", "."))
    m = re.search(r"(?:gas|ttf)[^.;]*?([+-]?\d{1,3})\s?%", low)
    if m:
        value = float(m.group(1))
        if re.search(r"fall|drop|lower|cheaper|down|decreas", low) and value > 0:
            value = -value
        return round(1 + value / 100, 3)
    if re.search(r"(?:gas|ttf)[^.;]*?\bdoubl", low):
        return 2.0
    if re.search(r"(?:gas|ttf)[^.;]*?\bhal(?:f|ves)", low):
        return 0.5
    return None


def _site_name(bus_name: str) -> str:
    return bus_name if bus_name.lower().startswith("near ") else f"near {bus_name}"


def _project_in(low: str, projects: list[TrackedProject]) -> TrackedProject | None:
    return next(
        (p for p in projects if any(t.lower() in low for t in p.names() if len(t) >= 3)), None
    )


def classify(text: str, projects: list[TrackedProject] | None = None) -> ScenarioType:
    """The scenario type that an event or a request most probably needs (rules)."""
    low = text.lower()
    if re.search(_LOAD, low):
        return "large_load"
    if _project_in(low, projects or []) and re.search(_DELAY, low):
        return "project_delay"
    if re.search(_PRICE, low):
        return "price_policy"
    if re.search(_WINTER, low):
        return "winter_stress"
    if re.search(_SOLAR, low):
        return "solar_surplus"
    return "outage"


def _sites(
    low: str,
    point: tuple[float, float] | None,
    n: int,
    mw_each: float,
    where: str = "event location",
) -> tuple[list[dict[str, Any]], str]:
    """The sites of a new load: at the point when there is one. If there is none: at the
    substations with the most spare capacity in the countries that the text names."""
    net = network()
    if point is not None:
        lat, lon = point
        b = net.nearest_bus(lat, lon, min_kv=220)
        cc = (net.buses[b]["country"] or "BE") if b is not None else "BE"
        label = _site_name(net.buses[b]["name"]) if b is not None else f"at {lat:.2f}, {lon:.2f}"
        return [
            {
                "name": f"Site {i + 1} {label}" if n > 1 else f"Site {label}",
                "lat": lat,
                "lon": lon,
                "country": cc,
                "mw": mw_each,
            }
            for i in range(n)
        ], where
    ccs = _countries(low) or ["BE"]
    ranked = {cc: hosting_ranking(cc, limit=n) for cc in ccs}
    out: list[dict[str, Any]] = []
    for i in range(n):
        cc = ccs[i % len(ccs)]
        rows = ranked[cc]
        if not rows:
            continue
        row = rows[(i // len(ccs)) % len(rows)]
        out.append(
            {
                "name": f"Site {_site_name(row.name)}",
                "lat": row.lat,
                "lon": row.lon,
                "country": cc,
                "mw": mw_each,
            }
        )
    how = (
        f"substations with the most spare grid capacity in {', '.join(ccs)} "
        "(hosting-capacity screening)"
    )
    return out, how


def _rules(
    text: str, event: EventContext | None, projects: list[TrackedProject]
) -> list[dict[str, Any]]:
    low = text.lower()
    kind = classify(text, projects)
    eid = event.id if event else None
    point = event.point() if event else None
    out: list[dict[str, Any]] = []
    if kind == "large_load":
        n = _count(low) or 1
        mw = _mw(low)
        each = (mw / n if mw > 400 else mw) if mw else DEFAULT_SITE_MW
        place = _place(text) if point is None else None
        if place:
            sites, how = _sites(
                low, (place.lat, place.lon), n, each, where=f"named place: {place.name}"
            )
        else:
            sites, how = _sites(low, point, n, each)
        year = _year(low)
        load_kind = "electrolyser" if "electroly" in low else "data_centre"
        noun = "electrolyser" if load_kind == "electrolyser" else "data centre"
        why = {
            "sites": how,
            "mw": "MW in the text" if mw else f"default {DEFAULT_SITE_MW:g} MW for each site",
            "count": "number in the text" if _count(low) else "default 1 site",
            "online_year": "year in the text" if year else "not stated",
            "kind": "from the text",
            "load_factor": f"default {DEFAULT_LOAD_FACTOR:g} (average draw / connected MW)",
        }
        at = f" near {place.name}" if place else ""
        by = f" by {year}" if year else ""
        for factor, label in ((1.0, ""), (2.0, ", double size"), (0.5, ", half size")):
            out.append(
                {
                    "type": "large_load",
                    "title": f"{n} new {noun}{'s' if n > 1 else ''}{at}{by}{label}",
                    "event_id": eid,
                    "duration_hours": 24,
                    "why": why,
                    "params": {
                        "kind": load_kind,
                        "sites": [s | {"mw": round(s["mw"] * factor, 1)} for s in sites],
                        "online_year": year,
                    },
                }
            )
    elif kind == "price_policy":
        co2, gas = _co2(low), _gas(low)
        stage = event.legal_stage if event is not None else None
        presets = " / ".join(f"{v:g}" for v in CO2_PRESETS_EUR_T)
        why = {
            "co2_eur_t": "value in the text" if co2 is not None else f"presets {presets} EUR/t",
            "gas_price_factor": (
                "value in the text"
                if gas is not None
                else "not stated (the gas cost of the market model)"
            ),
            "duration_hours": "default 1 week",
            "conditions": "default normal",
        }
        base: dict[str, Any] = {
            "type": "price_policy",
            "event_id": eid,
            "duration_hours": 168,
            "why": why,
        }

        def title(c: float | None, g: float | None) -> str:
            parts = [
                f"CO2 at {c:g} EUR/t" if c is not None else "",
                f"gas x{g:g}" if g is not None else "",
            ]
            return ", ".join(x for x in parts if x)

        def params(c: float | None) -> dict[str, Any]:
            return {"co2_eur_t": c, "gas_price_factor": gas, "legal_stage": stage}

        if co2 is not None or gas is not None:  # the literal request first
            out.append(base | {"title": title(co2, gas), "params": params(co2)})
        for value in CO2_PRESETS_EUR_T:
            if len(out) < 3 and value != co2:
                out.append(base | {"title": title(value, gas), "params": params(value)})
    elif kind == "project_delay":
        project = _project_in(low, projects)
        if project is not None:
            out.extend(
                {
                    "type": "project_delay",
                    "title": f"{project.name} delayed {y} year{'s' if y > 1 else ''}",
                    "event_id": eid,
                    "duration_hours": 8760,
                    "why": {
                        "project_key": "project named in the text",
                        "delay_years": "options 1 / 2 / 3 years",
                    },
                    "params": {"project_key": project.key, "delay_years": y},
                }
                for y in (1, 2, 3)
            )
    elif kind == "winter_stress":
        plant = builder.find_plant(text)
        cases = (
            ("Cold week, low wind", 1.15, 0.2),
            ("Severe cold, no wind", 1.25, 0.05),
            ("Cold week, average wind", 1.1, 1.0),
        )
        out.extend(
            {
                "type": "winter_stress",
                "title": name + (f", {plant} out" if plant else ""),
                "event_id": eid,
                "duration_hours": 168,
                "why": {
                    "plants_out": "plant named in the text" if plant else "none named",
                    "demand_factor": "preset",
                    "wind_factor": "preset",
                },
                "params": {
                    "plants_out": [plant] if plant else [],
                    "demand_factor": demand,
                    "wind_factor": wind,
                },
            }
            for name, demand, wind in cases
        )
    elif kind == "solar_surplus":
        cases = (
            ("Sunny low-demand weekend", 1.5, 0.8),
            ("Record solar", 2.0, 0.85),
            ("Sunny weekday", 1.3, 0.95),
        )
        out.extend(
            {
                "type": "solar_surplus",
                "title": name,
                "event_id": eid,
                "duration_hours": 48,
                "why": {"solar_factor": "preset", "demand_factor": "preset"},
                "params": {"solar_factor": solar, "demand_factor": demand},
            }
            for name, solar, demand in cases
        )
    else:
        proposals: list[builder.OutageProposal] = []
        if point is not None:
            proposals = builder.exposure(
                point[0], point[1], categories=event.categories if event else None
            ).proposals
        parsed = builder.parse(text)
        outage = parsed.params()
        why = dict(parsed.why)
        if parsed.missing and proposals:
            outage = proposals[0].params
            why["disruption"] = f"asset nearest to the event location: {proposals[0].label}"
        if not parsed.missing or proposals:
            head = (event.title if event else text)[:80]
            options = (
                ("", parsed.duration_hours, parsed.conditions),
                (", 1 week", 168.0, parsed.conditions),
                (", 1 week at peak demand", 168.0, "high_demand"),
            )
            out.extend(
                {
                    "type": "outage",
                    "title": head + suffix,
                    "event_id": eid,
                    "duration_hours": hours,
                    "conditions": cond,
                    "why": why,
                    "params": outage.model_dump(exclude_none=True),
                }
                for suffix, hours, cond in options
            )
    return out


# --- public ------------------------------------------------------------------------------------

_LABELS = {
    "co2_eur_t": "CO2 price",
    "gas_price_factor": "Gas price",
    "legal_stage": "Legal stage",
    "load_factor": "Load factor",
    "online_year": "Online year",
    "kind": "Kind",
    "delay_years": "Delay",
    "project_key": "Project",
    "plants_out": "Plants out",
    "demand_factor": "Demand factor",
    "wind_factor": "Wind factor",
    "solar_factor": "Solar factor",
    "capacity_reduction_pct": "Capacity reduction",
    "line_id": "Line",
    "bus_id": "Substation",
    "plant_name": "Plant",
    "disruption": "What fails",
    "country": "Country",
    "mw": "Lost generation",
}
_UNITS = {
    "co2_eur_t": "EUR/t",
    "delay_years": "years",
    "mw": "MW",
    "gas_price_factor": "x today",
    "capacity_reduction_pct": "%",
    "demand_factor": "x the base load",
    "wind_factor": "x typical wind",
    "solar_factor": "x a sunny hour",
}


class ParamRow(BaseModel):
    """One input of a draft in plain words, with the place its value came from."""

    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    value: str | float | None
    unit: str | None
    source: str


class Proposal(BaseModel):
    """One draft scenario: the spec, and its inputs in plain words."""

    model_config = ConfigDict(extra="forbid")

    type: ScenarioType
    type_label: str
    title: str
    params: list[ParamRow]
    spec: ScenarioSpec
    spec_hash: str


class DraftContext(BaseModel):
    """The IDs and names of the grid model that a draft can use. `packages/ai` gives it to
    Claude as trusted context, so that Claude does not invent an asset."""

    model_config = ConfigDict(extra="forbid")

    nearest_substation: builder.NearbySubstation | None
    lines_at_substation: list[builder.NearbyLine]
    plants_near: list[builder.NearbyPlant]
    hosting_capacity: dict[str, list[HostingRow]]
    projects: list[TrackedProject]


class DraftResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drafted_by: Literal["rules"] = "rules"
    classified_as: ScenarioType
    proposals: list[Proposal]
    exposure: builder.Exposure | None
    context: DraftContext
    note: str


def _display(value: object) -> str | float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or None
    return str(value).replace("_", " ")


def _asset_name(key: str, value: object) -> object:
    """The name of a model asset in place of its ID."""
    net = network()
    if key == "bus_id" and isinstance(value, int) and value in net.buses:
        return f"{net.buses[value]['name']} ({net.buses[value]['kv']} kV)"
    if key == "line_id" and isinstance(value, int) and value in net.line_pos:
        ref = net.branch_ref(net.line_pos[value])
        return f"{ref.name} ({ref.kv} kV)"
    return value


def card(spec: ScenarioSpec) -> Proposal:
    """One proposal for the UI: the spec and its inputs in plain words."""
    rows = [
        ParamRow(
            key="duration_hours",
            label="Duration",
            value=spec.duration_hours,
            unit="h",
            source=spec.why.get("duration_hours", "default"),
        )
    ]
    if spec.type not in ("winter_stress", "solar_surplus"):
        rows.append(
            ParamRow(
                key="conditions",
                label="Conditions",
                value=spec.conditions.replace("_", " "),
                unit=None,
                source=spec.why.get("conditions", "default"),
            )
        )
    for key, value in spec.params.model_dump(exclude_none=True).items():
        if key == "sites":
            rows.extend(
                ParamRow(
                    key="site",
                    label=site["name"],
                    value=site["mw"],
                    unit="MW",
                    source=spec.why.get("sites", "default"),
                )
                for site in value
            )
            continue
        if value in ({}, []):
            continue
        rows.append(
            ParamRow(
                key=key,
                label=_LABELS.get(key, key.replace("_", " ").capitalize()),
                value=_display(_asset_name(key, value)),
                unit=_UNITS.get(key),
                source=spec.why.get(key, "default"),
            )
        )
    return Proposal(
        type=spec.type,
        type_label=TYPE_LABELS[spec.type],
        title=spec.title,
        params=rows,
        spec=spec,
        spec_hash=spec_hash(spec),
    )


def context(
    text: str, event: EventContext | None, projects: list[TrackedProject]
) -> tuple[DraftContext, builder.Exposure | None]:
    """The trusted context of a draft, and the exposure of the event when it has a point."""
    point = event.point() if event else None
    exposure = (
        builder.exposure(
            point[0], point[1], categories=event.categories if event else None, projects=projects
        )
        if point is not None
        else None
    )
    net = network()
    nearest: builder.NearbySubstation | None = None
    lines: list[builder.NearbyLine] = []
    if point is not None:
        b = net.nearest_bus(point[0], point[1], min_kv=220)
        if b is not None:
            bus = net.buses[b]
            nearest = builder.NearbySubstation(
                bus_id=b,
                name=bus["name"],
                kv=bus["kv"],
                country=bus["country"],
                distance_km=round(km(point[0], point[1], bus["lat"], bus["lon"]), 1),
            )
            lines = [
                builder.NearbyLine(**net.branch_ref(k).model_dump(), distance_km=0.0)
                for k, br in enumerate(net.branches)
                if br.kind == "line" and b in (br.b0, br.b1)
            ][:8]
    countries = _countries(text.lower()) or ["BE"]
    return (
        DraftContext(
            nearest_substation=nearest,
            lines_at_substation=lines,
            plants_near=exposure.plants if exposure else [],
            hosting_capacity={cc: list(hosting_ranking(cc, limit=5)) for cc in countries},
            projects=projects,
        ),
        exposure,
    )


def propose(
    text: str | None, event: EventContext | None, projects: list[TrackedProject], n: int = 3
) -> DraftResult:
    """At most `n` rule drafts for an event, a request, or the two together."""
    words = " ".join(
        x for x in [event.title if event else "", event.summary if event else "", text or ""] if x
    ).strip()
    if len(words) < 3:
        msg = "Give an event or a request."
        raise ValueError(msg)
    valid: list[ScenarioSpec] = []
    for draft in _rules(words, event, projects):
        try:
            valid.append(validate_spec(draft))
        except ValidationError as error:
            log.info("Dropped a rule draft that is not a valid spec: %s", str(error)[:200])
    seen: set[str] = set()
    unique: list[ScenarioSpec] = []
    for spec in valid:
        digest = spec_hash(spec)
        if digest not in seen:
            seen.add(digest)
            unique.append(spec)
    draft_context, exposure = context(words, event, projects)
    return DraftResult(
        classified_as=classify(words, projects),
        proposals=[card(spec) for spec in unique[:n]],
        exposure=exposure,
        context=draft_context,
        note=NOTE_DRAFTS if unique else NOTE_NONE,
    )


# --- follow-ups --------------------------------------------------------------------------------

FOLLOWUP_HELP = (
    "The rules found nothing to change. Try a duration ('3 weeks'), a size ('200 MW each', "
    "'make it 5 data centres'), a CO2 price or a condition ('low wind')."
)


def followup(spec: ScenarioSpec, message: str) -> ScenarioSpec:
    """The scenario with the change that the follow-up message asks for. All other inputs stay.
    `ValueError` when the rules find nothing to change."""
    low = message.lower()
    data = spec.model_dump(mode="json")
    params = data["params"]
    why: dict[str, str] = dict(data.get("why") or {})
    duration = builder.duration_hours(message)
    if duration:
        data["duration_hours"] = min(24.0 * 365, duration[0])
        why["duration_hours"] = f"follow-up: '{duration[1]}'"
    cond = builder.conditions_in(message)
    if cond:
        data["conditions"], why["conditions"] = cond, "follow-up"
    scale = (
        2.0
        if re.search(r"\bdouble|twice|2x\b", low)
        else 0.5
        if re.search(r"\bhalf|halve", low)
        else None
    )
    if spec.type == "large_load":
        sites = params["sites"]
        explicit = re.search(r"make it (\d{1,2})\b", low)
        n = _count(low) or (int(explicit.group(1)) if explicit else None)
        mw = _mw(low)
        if n and n != len(sites):
            ccs = _countries(low) or sorted({s["country"] for s in sites})
            each = mw or sites[0]["mw"]
            same_point = (
                len(sites) > 1
                and len({(s["lat"], s["lon"]) for s in sites}) == 1
                and not _countries(low)
            )
            place = _place(message)
            if place:
                new, how = _sites(
                    "", (place.lat, place.lon), n, each, where=f"named place: {place.name}"
                )
            elif same_point:
                new, how = _sites(
                    "", (sites[0]["lat"], sites[0]["lon"]), n, each, where="same location as before"
                )
            else:
                new, how = _sites(" ".join(_COUNTRY_NAMES.get(c, c) for c in ccs), None, n, each)
            params["sites"] = sites = new or sites
            why["sites"] = f"follow-up: {n} sites at {how}"
        elif mw:
            for site in sites:
                site["mw"] = mw
            why["mw"] = f"follow-up: {mw:g} MW each"
        if scale:
            for site in sites:
                site["mw"] = round(site["mw"] * scale, 1)
            why["mw"] = f"follow-up: x{scale:g}"
        count = len(sites)
        noun = {"electrolyser": "electrolyser", "data_centre": "data centre"}.get(
            params.get("kind"), "large load"
        )
        where = re.search(r"named place: (.+)$", why.get("sites", "")) or re.search(
            r"near ([^,]+?)(?: by \d{4})?(?:,|$)", spec.title
        )
        year = _year(low) or params.get("online_year")
        if _year(low):
            params["online_year"], why["online_year"] = year, "follow-up"
        data["title"] = (
            f"{count} new {noun}{'s' if count > 1 else ''}"
            + (f" near {where.group(1).strip()}" if where else "")
            + (f" by {year}" if year else "")
            + f", {sum(s['mw'] for s in sites):,.0f} MW"
        )
    elif spec.type == "price_policy":
        co2 = _co2(low)
        if co2 is not None:
            params["co2_eur_t"], why["co2_eur_t"] = co2, f"follow-up: {co2:g} EUR/t"
        gas = _gas(low)
        if gas is not None:
            params["gas_price_factor"], why["gas_price_factor"] = gas, f"follow-up: gas x{gas:g}"
        parts = [
            f"CO2 at {params['co2_eur_t']:g} EUR/t" if params.get("co2_eur_t") is not None else "",
            f"gas x{params['gas_price_factor']:g}" if params.get("gas_price_factor") else "",
        ]
        data["title"] = ", ".join(x for x in parts if x) or data["title"]
    elif spec.type == "project_delay":
        years = re.search(r"(\d{1,2})\s*(?:year|jaar|jahr|an)", low)
        if years:
            params["delay_years"] = float(years.group(1))
            why["delay_years"] = f"follow-up: {years.group(1)} years"
            data["title"] = re.sub(r"delayed .*", f"delayed {years.group(1)} years", data["title"])
    elif scale:  # winter_stress and solar_surplus
        factor = params.get("demand_factor", 1.0) * (1.1 if scale > 1 else 0.9)
        params["demand_factor"] = round(max(0.51, min(1.5, factor)), 3)
        why["demand_factor"] = "follow-up"
    if duration and spec.type != "large_load":
        data["title"] = (
            re.sub(r",? \d+(?:\.\d+)? ?h$", "", data["title"]) + f", {data['duration_hours']:g} h"
        )
    data["why"] = why
    try:
        new_spec = validate_spec(data)
    except ValidationError as error:
        first = error.errors()[0]
        msg = f"The change gives a scenario that is not valid: {first['msg']}"
        raise ValueError(msg) from error
    if spec_hash(new_spec) == spec_hash(spec):
        raise ValueError(FOLLOWUP_HELP)
    return new_spec
