"""The content of a scenario report (`scenario-report-v1`): one 2-page A4 report for one stored run.

Port of the scenario path of the reference app (`apps/api/app/reports/incident.py`,
`incident-report-v1`, `from_scenario`), on the engine's own grid model and run response. This module
builds the content as a plain dict (also served as JSON); `pdf.py` draws it.

Every value comes from a rule or a model, never from free text:

* the run: the stored response of `POST /v1/scenario/run` (`scenario-engine-v3`,
  `dcflow-gridkit-v5`, `elia-cost-v3`, `actions-v2`);
* the level and the SOP: `sop.py` (`sop-v1`);
* the assets that the threat can reach next: `affected-v1` (the grid model `ptdf-gridkit-v1` and
  `load-allocation-v1`).

The two texts of "State and situation" are the only free text. The caller sends them
(Claude, `report-text-v1` in packages/ai, with its numbers checked against `facts`), or the
rule texts of this module are used. The report says who wrote them.
"""

from __future__ import annotations

import hashlib
import math
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from engine.grid import load_allocation
from engine.grid.network import km, network
from engine.report import sop

REPORT_VERSION = "scenario-report-v1"
AFFECTED_VERSION = "affected-v1"
BRUSSELS = ZoneInfo("Europe/Brussels")
LEVEL_COLOUR = {
    "Watch": "#6f767a",
    "Prepare": "#e8a317",
    "Act": "#f36410",
    "Emergency": "#d7261e",
}
EN_DASH = chr(0x2013)
ELLIPSIS = chr(0x2026)
TIMES = chr(0x00D7)

Json = dict[str, Any]

# Roles alerted at each level (escalation matrix of the rulebook), with their duty in the incident.
ROLES = {
    "analyst": ("Security analyst", "Monitor sources, log evidence, re-score every 4 h"),
    "sec_manager": ("Security manager", "Incident lead; calls the police zone"),
    "site": ("Site / asset manager", "Fencing, guards, CCTV, gates"),
    "grid_ops": (
        "Grid ops (control centre)",
        "N-1 study with the asset out, switching plan, reserves",
    ),
    "police": ("Police local zone", "Patrols, joint risk assessment"),
    "comms": ("Communications", "Holding statement on stand-by"),
    "dso": ("DSO + fire brigade", "Briefed on exposed feeds and site access"),
    "crisis": ("Crisis cell (management)", "Decide measures and budget"),
}
LEVEL_ROLES = {
    "Watch": ["analyst"],
    "Prepare": ["analyst", "sec_manager", "site"],
    "Act": ["analyst", "sec_manager", "site", "grid_ops", "police", "comms", "dso"],
    "Emergency": [
        "analyst",
        "sec_manager",
        "crisis",
        "site",
        "grid_ops",
        "police",
        "dso",
        "comms",
    ],
}
DEADLINES = {
    "Watch": "Within 24 h",
    "Prepare": "Ack 4 h, plan 24 h",
    "Act": "Ack 15 min",
    "Emergency": "Ack 5 min",
}
# The evidence status of GRIDEYE (evidence-v1) as a validation of the rulebook.
VALIDATION = {
    "confirmed": "confirmed",
    "corroborated": "reported",
    "unverified": "unconfirmed",
    "disputed": "unconfirmed",
}
KIND_LABEL = {
    "outage": "Outage",
    "large_load": "New large load",
    "price_policy": "Price or policy shock",
    "project_delay": "Project delay",
    "winter_stress": "Winter stress",
    "solar_surplus": "Solar surplus",
}
TIER_LABEL = {1: "official", 2: "media", 3: "aggregator"}


# ─── Small helpers ──────────────────────────────────────────────────────────────────────────────


def _local(dt: datetime) -> datetime:
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(BRUSSELS)


def _fmt(dt: datetime) -> str:
    return _local(dt).strftime("%d %b %H:%M")


def report_id(run_id: str, issued: datetime) -> str:
    """GE-<year>-S<4 digits>: stable for one run (S: scenario)."""
    digest = hashlib.sha256(f"scenario:{run_id}".encode()).hexdigest()
    return f"GE-{issued.year}-S{int(digest[:6], 16) % 10000:04d}"


def _short(text: str, n: int = 70) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + ELLIPSIS


def eur(value: float | None) -> str:
    """Euro amount as the report writes it: € 91.1 M, € 14 k, € 463."""
    if value is None:
        return EN_DASH
    a = abs(value)
    if a >= 1e6:
        return f"€ {value / 1e6:,.1f} M"
    if a >= 1e3:
        return f"€ {value / 1e3:,.0f} k"
    return f"€ {value:,.0f}"


def _num(value: float) -> str:
    return f"{value:,.0f}" if abs(value) >= 10 else f"{value:,.1f}".rstrip("0").rstrip(".")


def _dict(value: Any) -> Json:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _float(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


# ─── Severity, teams and actions ────────────────────────────────────────────────────────────────


def scenario_ics(outputs: Json) -> tuple[int, str]:
    """ICS 0-3 of a what-if: unserved energy of 10,000 MWh or more is 3, any unserved energy 2,
    overloads only 1, nothing 0 (the rule of the reference app, `_scenario_ics`)."""
    unserved = _float(_dict(outputs.get("unserved_mwh")).get("value")) or 0.0
    over = _list(_dict(outputs.get("overloaded_lines")).get("value"))
    if unserved >= 10000:
        return 3, f"{unserved:,.0f} MWh unserved: wide-area impact"
    if unserved > 0:
        return 2, f"{unserved:,.0f} MWh unserved in the model"
    if over:
        return 1, f"{len(over)} line(s) pushed over their rating, no load lost"
    return 0, "no unserved energy and no new overload in the model"


def teams(level: str) -> list[Json]:
    """The roles of the escalation matrix for the level. A what-if has no routing and no clock."""
    out: list[Json] = []
    for key in LEVEL_ROLES[level]:
        name, duty = ROLES[key]
        channel = "Email + dashboard"
        deadline = DEADLINES[level]
        if key == "analyst":
            channel, deadline = "Dashboard + email", "Continuous"
        elif key == "police":
            emergency = level == "Emergency"
            channel = "Direct voice call (112 / 101)" if emergency else "Auto call + message"
            deadline = "Now" if emergency else "Today"
        elif key == "crisis":
            deadline = "Within 30 min"
        elif key in ("site", "grid_ops", "dso"):
            deadline = "Before the event"
        out.append({"team": name, "role": duty, "channel": channel, "deadline": deadline})
    return out


def columns(
    rule: sop.Rule | None, own: list[tuple[str, str]], cap: int = 4
) -> dict[str, list[str]]:
    """Now / Next 24 h / Before it happens: the engine's actions first, then the SOP rule's."""
    cols: dict[str, list[str]] = {"now": [], "next": [], "before": []}
    for col, text in own:
        if text not in cols[col]:
            cols[col].append(text)
    if rule:
        for col, items in sop.split_actions(rule).items():
            cols[col].extend(sop.clean(item) for item in items)
    return {k: [_short(x, 130) for x in v[:cap]] for k, v in cols.items()}


HORIZON_COLUMN = {"now": "now", "24h": "next", "weeks": "before", "months": "before"}


# ─── Affected assets (affected-v1) ──────────────────────────────────────────────────────────────

FIRE_SPREAD_KMH = 2.0  # planning assumption: wind-driven vegetation fire front, km per hour
FIRE_WORDS = ("fire", "arson", "molotov", "incendiary", "burn", "brand", "wildfire")
SPREAD_RULE = {
    "human": (
        "Sabotage by people: the next likely targets are the critical substations near the "
        "target (same group, same area, within 30 km)."
    ),
    "fire": (
        f"Fire: assets inside the spread rings ({FIRE_SPREAD_KMH:g} km/h front, planning "
        "assumption) and lines crossing them."
    ),
    "cyber": (
        "Cyber: outside GridEye's physical scope; the CSIRT (NIS2) leads. Listed: substations in "
        "the same control area within 50 km (assumption: shared control systems)."
    ),
    "weather": (
        "Weather: lines and substations in the same hazard region, exposed to the same icing, "
        "wind or heat."
    ),
    "grid": "Grid cascade: substations cut off or taking rerouted flow in the model.",
}
SPREAD_RADIUS_KM = {
    "human": 30.0,
    "fire": 3 * FIRE_SPREAD_KMH * 6,
    "cyber": 50.0,
    "weather": 40.0,
    "grid": 60.0,
}


def threat_mode(threat: str | None, text: str) -> str:
    """How the threat spreads: people, fire, cyber, weather or the grid."""
    low = text.lower()
    fire_types = ("Sabotage / arson", "Accidents / dig-ins / equipment failure", "Extreme weather")
    if threat in fire_types and any(w in low for w in FIRE_WORDS):
        return "fire"
    if threat == "Cyber (out of scope)":
        return "cyber"
    if threat in ("Extreme weather", "Space weather"):
        return "weather"
    if threat == "Cascading events" or threat is None:
        return "grid"
    return "human"


def nearby_assets(
    lat: float, lon: float, exclude: set[str], n: int = 3, max_km: float = 30.0
) -> list[Json]:
    """The nearest substations of the grid model, one row for each station name."""
    net = network()
    rows: list[tuple[float, int]] = []
    for bus_id in net.bus_ids:
        bus = net.buses[bus_id]
        d = km(lat, lon, bus["lat"], bus["lon"])
        # Skip the busbars of the target itself (the same site, another voltage).
        if 0.3 <= d <= max_km and bus["name"] not in exclude:
            rows.append((d, bus_id))
    rows.sort()
    seen: set[str] = set()
    out: list[Json] = []
    for d, bus_id in rows:
        bus = net.buses[bus_id]
        if bus["name"] in seen:
            continue
        seen.add(bus["name"])
        out.append(
            {
                "bus_id": bus_id,
                "name": bus["name"],
                "kv": bus["kv"],
                "lat": bus["lat"],
                "lon": bus["lon"],
                "km": round(d, 1),
            }
        )
        if len(out) == n:
            break
    return out


def _bus_loads(country: str | None, demand_mw: float | None) -> dict[int, float]:
    """MW for each substation: the modelled demand of the country times the bus share."""
    if not country or not demand_mw:
        return {}
    return load_allocation.allocate(country, demand_mw)


def grid_roles(load_flow: Json) -> dict[str, Json]:
    """What the load flow did to each substation, by station name: cut off, or rerouted flow."""
    net = network()
    roles: dict[str, Json] = {}
    for sub in _list(load_flow.get("lost_substations")):
        name = str(_dict(sub).get("name", ""))
        if name:
            roles[name] = {"role": "cut off in the model", "kv": _dict(sub).get("kv")}
    for line in _list(load_flow.get("largest_flow_changes")):
        flow = _dict(line)
        delta = _float(flow.get("delta_mw")) or 0.0
        loading = _float(flow.get("risk_loading_pct"))
        if flow.get("out_of_service") or delta <= 0 or loading is None:
            continue
        for end in (flow.get("from_bus"), flow.get("to_bus")):
            bus = net.buses.get(end) if isinstance(end, int) else None
            if bus is None or bus["name"] in roles:
                continue
            roles[bus["name"]] = {
                "role": f"takes rerouted flow ({loading:.0f}% loading)",
                "kv": bus["kv"],
                "loading": loading,
            }
    return roles


def affected_assets(
    mode: str,
    centre: Json | None,
    *,
    exclude: set[str],
    roles: dict[str, Json],
    country: str | None,
    demand_mw: float | None,
    n: int = 6,
) -> Json:
    """Short list of the assets the threat can reach next, with distance, load and why."""
    out: Json = {
        "version": AFFECTED_VERSION,
        "mode": mode,
        "rule": SPREAD_RULE[mode],
        "items": [],
        "note": (
            "Load = modelled demand spread by population (load-allocation-v1), a model "
            "estimate, not Elia metering."
        ),
    }
    if centre is None:
        return out
    near = nearby_assets(centre["lat"], centre["lon"], exclude, n=12, max_km=SPREAD_RADIUS_KM[mode])
    loads = _bus_loads(country, demand_mw)
    rows: list[Json] = []
    for asset in near:
        mw = loads.get(asset["bus_id"])
        role = str(roles.get(asset["name"], {}).get("role", ""))
        critical = (asset["kv"] or 0) >= 380 or (mw or 0) >= 150 or "cut off" in role
        why: list[str] = []
        if mode == "fire":
            why.append(f"fire front in ~{max(asset['km'] / FIRE_SPREAD_KMH, 0.5):.0f} h")
        if role:
            why.append(role)
        if mode == "cyber":
            why.append("same control area (assumption)")
        if critical and mode != "cyber":
            why.append("critical")
        rows.append(
            {
                "name": asset["name"],
                "kv": asset["kv"],
                "km": asset["km"],
                "load_mw": round(mw) if mw else None,
                "why": why,
                "critical": critical,
            }
        )
    rows.sort(key=lambda r: (not r["critical"], r["km"]))
    shown = {r["name"] for r in rows}
    for name, info in roles.items():
        if "cut off" in str(info.get("role")) and name not in shown and name not in exclude:
            rows.insert(
                0,
                {
                    "name": name,
                    "kv": info.get("kv"),
                    "km": None,
                    "load_mw": None,
                    "why": ["cut off in the model"],
                    "critical": True,
                },
            )
    out["items"] = rows[:n]
    return out


# ─── Map ────────────────────────────────────────────────────────────────────────────────────────

BE_OVERVIEW: Json = {
    "country": "BE",
    "box": (2.5, 49.45, 6.45, 51.55),
    "cities": [
        ("Brussels", 4.352, 50.846),
        ("Antwerp", 4.402, 51.219),
        ("Ghent", 3.722, 51.054),
        ("Liège", 5.571, 50.633),
        ("Charleroi", 4.444, 50.411),
        ("Namur", 4.867, 50.467),
    ],
}
DE_OVERVIEW: Json = {
    "country": "DE",
    "box": (5.6, 47.2, 15.3, 55.1),
    "cities": [
        ("Berlin", 13.405, 52.52),
        ("Hamburg", 9.99, 53.55),
        ("Munich", 11.58, 48.14),
        ("Cologne", 6.96, 50.94),
        ("Leipzig", 12.37, 51.34),
        ("Rostock", 12.10, 54.09),
    ],
}


def zoom_box(points: list[Json], min_km: float = 6.0) -> tuple[float, float, float, float]:
    lats = [p["lat"] for p in points]
    lons = [p["lon"] for p in points]
    clat = (min(lats) + max(lats)) / 2
    k = math.cos(math.radians(clat))
    half_lat = max((max(lats) - min(lats)) / 2 * 1.25, min_km / 111.32)
    half_lon = max((max(lons) - min(lons)) / 2 * 1.25, min_km / (111.32 * k))
    clon = (min(lons) + max(lons)) / 2
    return (clon - half_lon, clat - half_lat, clon + half_lon, clat + half_lat)


def _rekey(points: list[Json]) -> None:
    """Target T, event P, nearby assets A1, A2, ... in order (the keys of map and legend)."""
    n = 0
    for p in points:
        if p["kind"] == "asset":
            n += 1
            p["key"] = f"A{n}"
        else:
            p["key"] = "T" if p["kind"] == "target" else "P"


def _midpoint(coords: list[Any]) -> tuple[float, float] | None:
    if not coords:
        return None
    lon, lat = coords[len(coords) // 2][:2]
    return float(lon), float(lat)


def map_content(run: Json, event: Json | None) -> tuple[Json, Json | None, str | None, set[str]]:
    """(map, centre, country of the centre, names of the target station)."""
    load_flow = _dict(run.get("load_flow"))
    outputs = _dict(run.get("outputs"))
    points: list[Json] = []
    lines: list[Json] = []
    target_names: set[str] = set()

    for site in _list(run.get("sites")):
        s = _dict(site)
        if _float(s.get("lat")) is None or _float(s.get("lon")) is None:
            continue
        kind = "target" if not points else "asset"
        mw = _float(s.get("mw")) or 0.0
        points.append(
            {
                "label": f"New load: {s.get('name')} ({mw:,.0f} MW)",
                "lon": float(s["lon"]),
                "lat": float(s["lat"]),
                "kind": kind,
            }
        )
    for sub in _list(load_flow.get("lost_substations"))[:1]:
        s = _dict(sub)
        if points or _float(s.get("lat")) is None:
            continue
        target_names.add(str(s.get("name")))
        points.append(
            {
                "label": f"Target: substation {s.get('name')} ({s.get('kv')} kV) out",
                "lon": float(s["lon"]),
                "lat": float(s["lat"]),
                "kind": "target",
            }
        )
    for branch in _list(load_flow.get("open_branches"))[:8]:
        b = _dict(branch)
        coords = _list(b.get("coords"))
        if coords:
            lines.append({"coords": coords, "kind": "out"})
        mid = _midpoint(coords)
        if not points and mid:
            points.append(
                {
                    "label": f"Target: line {b.get('name')} ({b.get('kv') or '?'} kV) out",
                    "lon": mid[0],
                    "lat": mid[1],
                    "kind": "target",
                }
            )
    over = _list(load_flow.get("new_overloads")) or _list(
        _dict(outputs.get("overloaded_lines")).get("value")
    )
    for line in over[:8]:
        coords = _list(_dict(line).get("coords"))
        if coords:
            lines.append({"coords": coords, "kind": "overload"})
    if not points and over:
        first = _dict(over[0])
        mid = _midpoint(_list(first.get("coords")))
        if mid:
            points.append(
                {
                    "label": f"Most loaded line: {first.get('name')} ({first.get('kv') or '?'} kV)",
                    "lon": mid[0],
                    "lat": mid[1],
                    "kind": "target",
                }
            )
    if event and _float(event.get("lat")) is not None and _float(event.get("lon")) is not None:
        points.append(
            {
                "label": f"Event place: {_short(str(event.get('headline', '')), 44)}",
                "lon": float(event["lon"]),
                "lat": float(event["lat"]),
                "kind": "event",
            }
        )
    centre = points[0] if points else None
    country: str | None = None
    if centre:
        net = network()
        bus = net.nearest_bus(centre["lat"], centre["lon"])
        country = net.buses[bus]["country"] if bus is not None else None
        if len([p for p in points if p["kind"] == "asset"]) < 2:
            exclude = target_names | {
                str(_dict(s).get("substation")) for s in _list(run.get("sites"))
            }
            for asset in nearby_assets(centre["lat"], centre["lon"], exclude, n=2):
                points.append(
                    {
                        "label": (
                            f"Nearby asset: {asset['name']} ({asset['kv']} kV, {asset['km']} km)"
                        ),
                        "lon": asset["lon"],
                        "lat": asset["lat"],
                        "kind": "asset",
                    }
                )
    _rekey(points)
    near = [
        p
        for p in points
        if p["kind"] != "event"
        or (centre and km(p["lat"], p["lon"], centre["lat"], centre["lon"]) < 40)
    ]
    by_key = {p["key"]: p for p in near}
    arrow = (
        "T" in by_key
        and "P" in by_key
        and km(by_key["P"]["lat"], by_key["P"]["lon"], by_key["T"]["lat"], by_key["T"]["lon"]) > 0.5
    )
    overview = DE_OVERVIEW if country == "DE" else BE_OVERVIEW
    content: Json = {
        "overview": overview,
        "zoom_box": zoom_box(near) if near else None,
        "points": points,
        "lines": lines,
        "arrow": arrow,
        "focus": centre,
    }
    return content, centre, country, target_names


# ─── Numbers of page 2 ──────────────────────────────────────────────────────────────────────────


def kpis(run: Json) -> tuple[list[Json], str]:
    """At most four numbers of the run, each with its label, and the note under them."""
    outputs = _dict(run.get("outputs"))
    load_flow = _dict(run.get("load_flow"))
    spec = _dict(run.get("spec"))
    items: list[Json] = []
    hours = _float(load_flow.get("duration_hours")) or _float(spec.get("duration_hours"))

    if load_flow:
        mw = _float(load_flow.get("unserved_mw")) or 0.0
        mwh = _float(load_flow.get("unserved_mwh")) or 0.0
        label = "load cut off (model)"
        if mwh > 0 and hours:
            label = f"load cut off (model): {mwh:,.0f} MWh over {hours:,.0f} h"
        items.append({"value": f"{mw:,.0f} MW", "label": label})
        out = _list(load_flow.get("open_branches"))
        over = _list(load_flow.get("new_overloads"))
        by_kv: dict[str, int] = {}
        for line in out:
            kv = _dict(line).get("kv")
            by_kv[f"{kv} kV" if kv else "trafo"] = by_kv.get(f"{kv} kV" if kv else "trafo", 0) + 1
        out_text = ", ".join(f"{n} {TIMES} {kv}" for kv, n in by_kv.items()) or "none out"
        items.append(
            {
                "value": f"{len(out) + len(over)} lines",
                "label": f"out of service: {out_text}; newly over their rating: {len(over)}",
            }
        )
    cost = _dict(outputs.get("elia_cost_eur"))
    cost_value = _float(cost.get("value"))
    if cost_value is not None:
        period = _float(cost.get("period_hours")) or hours
        items.append(
            {
                "value": eur(cost_value),
                "label": "cost for Elia"
                + (f" over {period:,.0f} h" if period else "")
                + " (operating, model)",
            }
        )
    voll = sum(
        _float(_dict(v).get("eur")) or 0.0 for v in _list(load_flow.get("value_of_lost_load"))
    )
    if voll > 0:
        items.append({"value": eur(voll), "label": "value of lost load (societal, separate)"})
    price = _dict(outputs.get("price_change_eur_mwh")).get("value")
    price_be = _float(_dict(price).get("BE")) if isinstance(price, dict) else _float(price)
    if price_be is not None:
        items.append(
            {"value": f"{price_be:+.1f} €/MWh", "label": "day-ahead price change in BE (model)"}
        )
    tariff = _float(_dict(outputs.get("tariff_eur_mwh")).get("value"))
    if tariff is not None:
        items.append(
            {"value": f"{tariff:+.2f} €/MWh", "label": "effect on the Belgian transmission tariff"}
        )
    finance = _dict(run.get("delay_finance"))
    npv = _float(finance.get("npv_loss_m_eur"))
    if npv is not None:
        items.append({"value": f"€ {npv:,.1f} M", "label": "NPV loss of the project delay"})
    sites_mw = sum(_float(_dict(s).get("mw")) or 0.0 for s in _list(run.get("sites")))
    if sites_mw > 0:
        items.append({"value": f"{sites_mw:,.0f} MW", "label": "new load in the scenario"})

    engines = ", ".join(str(e) for e in _list(run.get("engines"))) or "the scenario engine"
    note = f"What-if model output ({engines}), not Elia measurements."
    if cost_value is not None and voll > 0:
        note += " Company and societal costs are separate views of the same outage: never add them."
    if voll > 0:
        note += " " + str(load_flow.get("value_of_lost_load_note") or "").strip()
    if cost.get("definition"):
        note += " " + str(cost["definition"]).strip()
    return items[:4], note.strip()


# ─── The report ─────────────────────────────────────────────────────────────────────────────────


def rule_texts(
    run: Json, event: Json | None, level: str, ics: int, ics_why: str, rule_id: str | None
) -> Json:
    """The two texts of "State and situation", written by rules (when no other writer is used)."""
    kind = KIND_LABEL.get(str(run.get("type")), str(run.get("type_label") or run.get("type")))
    happened = f"What-if scenario ({kind}): {run.get('title')}."
    if event:
        happened += f" Made from the event “{_short(str(event.get('headline', '')), 90)}”."
    headline = str(run.get("headline") or "")
    flow = str(_dict(run.get("load_flow")).get("headline") or "")
    meaning = headline
    if flow and flow not in headline:
        meaning += f" Load flow: {flow}"
    meaning += f" Severity ICS {ics}: {ics_why}. The escalation rules give {level}"
    meaning += f" ({rule_id})." if rule_id else "."
    return {"what_happened": happened.strip(), "what_it_means": meaning.strip()}


def build(
    *,
    run_id: str,
    run: Json,
    event: Json | None,
    calculated_at: datetime,
    issued_at: datetime,
    texts: Json | None,
) -> tuple[Json, list[str], Json]:
    """(report content, facts for a text writer, rule texts)."""
    if run.get("type") not in KIND_LABEL or not run.get("title") or not run.get("headline"):
        raise ValueError("the run is not a response of POST /v1/scenario/run")
    outputs = _dict(run.get("outputs"))
    spec = _dict(run.get("spec"))
    load_flow = _dict(run.get("load_flow"))
    ics, ics_why = scenario_ics(outputs)
    evidence_status = str(event.get("evidence_status") or "") if event else ""
    validation = VALIDATION.get(evidence_status, "what-if")
    text = " ".join(
        [
            str(run.get("title") or ""),
            str(event.get("headline") or "") if event else "",
            str(run.get("headline") or ""),
        ]
    )
    esc = sop.escalation(None, ics, validation, None, text)
    level = str(esc["level"])
    threat, threat_why = sop.threat_type(text, scenario_type=str(run.get("type") or ""))
    matched = sop.match(
        threat, hours=None, likelihood=None, ics=ics, validation=validation, level=level, text=text
    )
    rule = matched["rule"] if matched else None

    map_, centre, country, target_names = map_content(run, event)
    demand = None
    for balance in _list(load_flow.get("countries")):
        b = _dict(balance)
        if b.get("country") == country:
            demand = _float(b.get("demand_mw"))
    affected = affected_assets(
        threat_mode(threat, text),
        centre,
        exclude=target_names,
        roles=grid_roles(load_flow),
        country=country,
        demand_mw=demand,
    )

    timeline: list[tuple[str, str]] = []
    first_seen = event.get("first_seen_at") if event else None
    if isinstance(first_seen, datetime):
        timeline.append((_fmt(first_seen), "Event first seen by GridEye"))
    timeline.append(
        (_fmt(calculated_at), f"Scenario calculated ({run.get('model_version', 'engine')})")
    )
    # A window only for a scenario on the grid: a price shock or a delay has no window of hours.
    duration = _float(spec.get("duration_hours")) if load_flow else None
    if duration:
        conditions = str(spec.get("conditions") or "normal").replace("_", " ")
        timeline.append(("Window", f"{duration:,.0f} h of the scenario, {conditions} conditions"))
    timeline.append((_fmt(issued_at), f"Report issued at {level}"))

    evidence: list[Json] = []
    if event:
        evidence.append(
            {
                "source": "GridEye event",
                "finding": _short(str(event.get("headline", "")), 120),
                "label": evidence_status or "unverified",
            }
        )
        for src in _list(event.get("sources"))[:4]:
            s = _dict(src)
            tier = s.get("tier")
            label = TIER_LABEL.get(tier, "source") if isinstance(tier, int) else "source"
            if s.get("syndicated_copy"):
                label = "copy"
            evidence.append(
                {
                    "source": _short(str(s.get("outlet", "")), 40),
                    "finding": _short(str(s.get("title", "")), 140),
                    "label": label,
                }
            )
    evidence.append(
        {
            "source": "GridEye scenario engine",
            "finding": _short(str(run.get("headline") or ""), 140),
            "label": "model",
        }
    )
    for note in _list(run.get("notes"))[:2]:
        evidence.append(
            {"source": "Engine note", "finding": _short(str(note), 140), "label": "model"}
        )

    numbers, kpi_note = kpis(run)
    own: list[tuple[str, str]] = []
    for action in _list(_dict(run.get("actions")).get("actions")):
        a = _dict(action)
        col = HORIZON_COLUMN.get(str(a.get("horizon")), "before")
        own.append((col, sop.clean(str(a.get("action", "")))))

    rules = rule_texts(run, event, level, ics, ics_why, rule["id"] if rule else None)
    situation = texts if texts else {**rules, "written_by": "rules"}
    issued_id = report_id(run_id, issued_at)
    content: Json = {
        "version": REPORT_VERSION,
        "sop_version": sop.VERSION,
        "kind": "scenario",
        "ref": f"scenario run {run_id}",
        "id": issued_id,
        "issued": _fmt(issued_at),
        "issued_iso": issued_at.isoformat(),
        "title": str(run.get("title") or "Scenario"),
        "data_origin": "model",
        "banner": f"WHAT-IF SCENARIO {EN_DASH} model output, not a real event",
        "level": level,
        "level_colour": LEVEL_COLOUR[level],
        "levels": list(sop.LEVELS),
        "escalation": esc,
        "ics": ics,
        "ics_why": ics_why,
        "likelihood": "n/a",
        "likelihood_note": "what-if: assumed to happen",
        "validation": evidence_status or "what-if",
        "threat_type": threat,
        "threat_why": threat_why,
        "map": map_,
        "situation": {
            "what_happened": situation["what_happened"],
            "what_it_means": situation["what_it_means"],
            "written_by": situation["written_by"],
            "note": situation.get("note"),
        },
        "timeline": [{"when": a, "what": b} for a, b in timeline],
        "evidence": evidence,
        "kpis": numbers,
        "kpi_note": kpi_note,
        "teams": teams(level),
        "affected": affected,
        "actions": columns(rule, own),
        "before_label": "Before it happens",
        "sop": None
        if not (rule and matched)
        else {
            "id": rule["id"],
            "threat_type": rule["threat_type"],
            "situation": rule["situation"],
            "written_for": rule["level"],
            "fit": matched["fit"],
            "criteria": matched["criteria"],
            "note": matched["note"],
            "steps": rule["steps"][:7],
            "stand_down": rule["stand_down"],
            "who": rule["who"],
        },
        "stand_down": (
            rule["stand_down"].rstrip(". ")
            if rule
            else "Scenario window passed + 24 h with no incident; or credible de-escalation"
        )
        + ". Then downgrade one level at a time. Log each step.",
        "footer": (
            "Prepared for Elia Group security • Restricted, internal use • "
            "Thresholds are starting assumptions"
        ),
        "filename": f"{issued_id}_scenario_report.pdf",
    }
    facts = writer_facts(content, run)
    return content, facts, rules


def writer_facts(content: Json, run: Json) -> list[str]:
    """The facts that a text writer may use: each number as the report writes it."""
    spec = _dict(run.get("spec"))
    load_flow = _dict(run.get("load_flow"))
    facts = [
        f"Scenario: {content['title']} ({run.get('type_label') or run.get('type')})",
        f"Engine headline: {run.get('headline')}",
    ]
    if load_flow.get("headline"):
        facts.append(f"Load flow: {load_flow['headline']}")
    if load_flow and spec.get("duration_hours"):
        facts.append(
            f"Duration: {_num(float(spec['duration_hours']))} h; conditions: "
            f"{str(spec.get('conditions') or 'normal').replace('_', ' ')}"
        )
    facts.extend(f"{k['value']}: {k['label']}" for k in content["kpis"])
    facts.append(f"Severity: ICS {content['ics']} ({content['ics_why']})")
    facts.append(f"Escalation level ({sop.VERSION}): {content['level']}")
    facts.append(f"Threat type: {content['threat_type'] or 'none of the rulebook'}")
    if content["sop"]:
        facts.append(f"Matched procedure: {content['sop']['id']} ({content['sop']['situation']})")
    for point in content["map"]["points"][:4]:
        facts.append(f"Map {point['key']}: {point['label']}")
    for item in content["affected"]["items"][:3]:
        parts = [f"{item['name']} ({item['kv']} kV)"]
        if item.get("km") is not None:
            parts.append(f"{item['km']:g} km")
        if item.get("load_mw"):
            parts.append(f"~{item['load_mw']:,} MW load")
        facts.append("Affected asset: " + ", ".join(parts))
    return facts
