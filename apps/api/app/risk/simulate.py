"""Baseline vs risk-scenario network simulation on the real 220-380 kV grid (``dcflow-gridkit-v1``).

Step 5 of the GRIDEYE workflow, fast path: two DC load flows on the GridKit model of the continental core
(Elia, 50Hertz and neighbours), one without and one with the chosen disruption. It answers in about a second,
so the user sees the effect straight away; the full PyPSA run (``apps/sim``) can follow for the same event.

Base case (stated assumptions, shown with every result):
* Generation: every reference power plant (WRI, 2021) is attached to the nearest modelled substation in its
  country within 60 km and runs at a typical availability for its fuel (``AVAILABILITY``), modified by the
  chosen conditions (low or high wind, low or high demand).
* Demand: each country's generation is balanced by its load, so there are no cross-border schedules in the base
  case. Where live total load is stored for BE, DE, NL or FR, that country's generation is scaled to it. The
  country's load is allocated to substations by ``infra.load_allocation`` (``load-allocation-v1``): known large
  loads at their substation, the rest by the population and economic activity each substation serves.
* Network: lines in service with typical ratings per voltage level (see ``infra.network``).

Disruptions: a coordinated trip of distributed inverter-based generation in one country (e.g. a cyber attack on
solar inverters; checked against the 3,000 MW reference incident and replaced pro rata by plants across the
synchronous area, as frequency reserves would), a line out of service, a whole substation out of service (every branch connected to it opens and
its plants and load are lost to the network), a plant out (its output is replaced pro rata by the other plants
of its country), or a line derated to a share of its rating. Islanded buses are reported with the load they
carried, so "unserved MW" is explicit. Results are model outputs for screening, never Elia measurements.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..core.models import MarketObservation
from ..infra import load_allocation
from ..infra.network import BASE_MVA, LIMITATIONS, _km, network, station_buses
from ..reference.plants import dataset as plant_dataset

ENGINE = "dcflow-gridkit-v1"

#: Typical share of installed capacity producing in an average hour (assumption, per fuel).
AVAILABILITY = {"Nuclear": 0.85, "Coal": 0.45, "Gas": 0.40, "Oil": 0.05, "Hydro": 0.35, "Wind": 0.30, "Solar": 0.10, "Biomass": 0.60, "Waste": 0.60,
                "Cogeneration": 0.50, "Storage": 0.0, "Wave and Tidal": 0.20, "Other": 0.30}
CONDITIONS = {
    "normal": {},
    "low_wind": {"Wind": 0.05},
    "high_wind": {"Wind": 0.70},
    "high_solar": {"Solar": 0.55},
    "high_demand": {"_demand": 1.15},
    "low_demand": {"_demand": 0.8},
}
LIVE_LOAD = ("BE", "DE", "NL", "FR")
PLANT_MAX_KM = 60.0
OVERLOAD_PCT = 100.0
#: Value of lost load (EUR/MWh) where an official figure exists: Belgium's VoLL in the draft Royal Decree assessed in
#: Commission Decision (EU) 2022/639 (https://eur-lex.europa.eu/eli/dec/2022/639/oj). Other countries: not set, no value shown.
VOLL_EUR_MWH = {"BE": {"value": 16033.0, "source": "Belgian VoLL, Commission Decision (EU) 2022/639", "url": "https://eur-lex.europa.eu/eli/dec/2022/639/oj"}}
#: Continental Europe dimensions its frequency containment reserve (FCR) for a 3,000 MW reference incident.
FCR_REFERENCE_MW = 3000.0

LIMITATIONS = [x for x in LIMITATIONS if not x.startswith("Results are the incremental")] + [
    "The base case is a stylised average hour, not today's actual dispatch, so some baseline overloads are artefacts; compare baseline and risk, not absolute values.",
]

ASSUMPTIONS = [
    "Plants run at a typical availability for their fuel (nuclear 85%, coal 45%, gas 40%, wind 30%, solar 10%, hydro 35%), changed by the chosen conditions.",
    "Each country's demand equals its modelled generation: no cross-border schedules in the base case.",
    "Demand is allocated to substations by load-allocation-v1: data centres with a mapped MW figure at their substation, the rest 40% by population and 60% by an economic-activity proxy in each substation's catchment (model estimate).",
    "Where live total load is stored (BE, DE, NL, FR), that country's generation is scaled to it.",
    "Plants come from the WRI database (data to 2021): closures since then, such as Belgian nuclear units retired in 2022-2025, are not reflected.",
    "Steady state only: frequency dynamics, inertia, voltage and oscillations (the mechanisms of the 2025 Iberian blackout) are not modelled.",
    "A lost plant's output is replaced pro rata by the other plants in its country; a lost substation's load is reported as unserved.",
]


@dataclass
class Plant:
    id: str
    name: str
    fuel: str
    mw: float
    bus: int
    country: str


@lru_cache(maxsize=1)
def _plants() -> list[Plant]:
    net = network()
    by_cc: dict[str, list[int]] = {}
    for b in net.bus_ids:
        by_cc.setdefault(net.buses[b].get("country") or "", []).append(b)
    out = []
    for p in plant_dataset()["plants"]:
        cands = by_cc.get(p["country"]) or []
        best, best_d = None, PLANT_MAX_KM
        for b in cands:
            bb = net.buses[b]
            d = _km(p["lat"], p["lon"], bb["lat"], bb["lon"])
            if d < best_d:
                best, best_d = b, d
        if best is not None:
            out.append(Plant(p["id"], p["name"], p["fuel"], float(p["capacity_mw"]), best, p["country"]))
    return out


def _live_load(db: Session | None) -> dict[str, float]:
    if db is None:
        return {}
    out = {}
    for cc in LIVE_LOAD:
        v = db.scalar(select(MarketObservation.value).where(MarketObservation.series_key == f"{cc.lower()}.load").order_by(desc(MarketObservation.observed_at)).limit(1))
        if v and v > 0:
            out[cc] = float(v)
    return out


def _injections(conditions: str, live: dict[str, float], lost_plants: set[str], lost_buses: set[int],
                point_loads: list[dict] | None = None, availability: dict[str, float] | None = None) -> tuple[np.ndarray, dict]:
    """Net injection per bus (MW) and a per-country summary. Lost plants are re-dispatched within their country.
    Each country's load is allocated to substations by ``load-allocation-v1`` (``point_loads`` placed first)."""
    net = network()
    # ``availability`` (e.g. {"Wind": 0.62, "Solar": 0.08} from a weather forecast) overrides the condition's factors per fuel.
    mod = {**CONDITIONS.get(conditions, {}), **{k: max(0.0, min(1.0, float(v))) for k, v in (availability or {}).items()}}
    demand_factor = mod.get("_demand", 1.0)
    gen = np.zeros(len(net.bus_ids))
    load = np.zeros(len(net.bus_ids))
    summary: dict[str, dict] = {}
    plants = _plants()
    by_cc: dict[str, list[Plant]] = {}
    for p in plants:
        by_cc.setdefault(p.country, []).append(p)
    for cc, ps in by_cc.items():
        avail = {id(p): p.mw * mod.get(p.fuel, AVAILABILITY.get(p.fuel, 0.3)) for p in ps}
        total = sum(avail.values())
        target = live.get(cc, total) * demand_factor if cc in live else total * demand_factor
        running = [p for p in ps if p.name not in lost_plants and p.bus not in lost_buses]
        run_total = sum(avail[id(p)] for p in running)
        if run_total <= 0:
            continue
        scale = target / run_total
        for p in running:
            gen[net.idx[p.bus]] += avail[id(p)] * scale
        bus_mw, alloc = load_allocation.allocate({cc: target}, point_loads)
        for b, mw in bus_mw.items():
            load[net.idx[b]] += mw
        summary[cc] = {"demand_mw": round(target), "generation_mw": round(target), "load_source": "live (latest stored hour)" if cc in live else "balanced to modelled generation",
                       "load_allocation": load_allocation.VERSION, "point_load_mw": (alloc.get(cc) or {}).get("point_load_mw", 0.0),
                       "plants_running": len(running), "plants_lost": len(ps) - len(running)}
    return gen - load, summary


def _solve(inj: np.ndarray, open_branches: set[int]) -> tuple[np.ndarray, np.ndarray]:
    """DC load flow with some branches open. Returns (flows MW per branch, islanded-bus mask). Each island is balanced at its own slack."""
    net = network()
    n = len(net.bus_ids)
    keep = np.array([k not in open_branches for k in range(net.m)])
    f, t, x = net.f[keep], net.t[keep], net.x[keep]
    # Islands after opening branches.
    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for a, b in zip(f, t, strict=True):
        ra, rb = find(int(a)), find(int(b))
        if ra != rb:
            parent[ra] = rb
    roots = np.array([find(i) for i in range(n)])
    main = np.bincount(roots).argmax()
    islanded = roots != main
    p = inj.copy() / BASE_MVA
    p[islanded] = 0.0
    p[~islanded] -= p[~islanded].mean()  # balance the main island (losses and rounding at the slack)
    B = np.zeros((n, n))
    bs = 1.0 / x
    np.add.at(B, (f, f), bs)
    np.add.at(B, (t, t), bs)
    np.add.at(B, (f, t), -bs)
    np.add.at(B, (t, f), -bs)
    live_idx = np.where(~islanded)[0]
    slack = live_idx[0]
    solve_idx = live_idx[live_idx != slack]
    theta = np.zeros(n)
    theta[solve_idx] = np.linalg.solve(B[np.ix_(solve_idx, solve_idx)], p[solve_idx])
    flows = np.zeros(net.m)
    flows[keep] = (theta[f] - theta[t]) / x * BASE_MVA
    return flows, islanded


def _branch_geo(k: int) -> dict:
    net = network()
    _, bid, a, b, *_ = net.branches[k]
    ba, bb = net.buses[a], net.buses[b]
    return {"coords": [[ba["lon"], ba["lat"]], [bb["lon"], bb["lat"]]]}


def disruption_targets(params: dict) -> tuple[set[int], set[str], set[int], dict]:
    """Resolve a disruption into (open branch positions, lost plant names, lost bus ids, rating overrides by branch position)."""
    net = network()
    kind = params.get("disruption", "line_outage")
    opened: set[int] = set()
    lost_plants: set[str] = set()
    lost_buses: set[int] = set()
    derate: dict[int, float] = {}
    if kind in ("line_outage", "line_derate"):
        k = net.line_pos.get(int(params.get("line_id") or -1))
        if k is None:
            raise ValueError("Unknown line, or the line is not part of the modelled synchronous network.")
        if kind == "line_outage":
            opened.add(k)
        else:
            derate[k] = max(0.0, min(1.0, 1.0 - float(params.get("capacity_reduction_pct", 50)) / 100.0))
    elif kind == "substation_outage":
        bus = int(params.get("bus_id") or -1)
        if bus not in net.idx:
            raise ValueError("Unknown substation, or it is not part of the modelled synchronous network.")
        site = {b for b in station_buses(bus) if b in net.idx}  # every voltage level of the substation
        lost_buses |= site
        opened |= {k for k, br in enumerate(net.branches) if br[2] in site or br[3] in site}
    elif kind in ("generation_trip", "none"):
        pass  # generation_trip is handled in run(); "none" = no disruption (large loads and stress cases add their own changes)
    elif kind == "plant_outage":
        name = str(params.get("plant_name") or "")
        if not any(p.name == name for p in _plants()):
            raise ValueError("Unknown plant, or it is not attached to the modelled network.")
        lost_plants.add(name)
    else:
        raise ValueError(f"Unknown disruption type {kind}.")
    for name in params.get("lost_plant_names") or []:  # extra plants out (winter stress)
        if any(p.name == name for p in _plants()):
            lost_plants.add(name)
    return opened, lost_plants, lost_buses, derate


def run(params: dict, db: Session | None = None, top: int = 15) -> dict:
    """Baseline and risk-scenario flows for one disruption. ``params`` comes from the scenario builder."""
    net = network()
    conditions = params.get("conditions", "normal")
    hours = max(1.0, min(float(params.get("duration_hours", 24)), 24 * 365))
    opened, lost_plants, lost_buses, derate = disruption_targets(params)
    live = _live_load(db)
    point_loads = load_allocation.data_centre_loads(load_allocation.data_centre_rows(db))

    avail = params.get("availability") or None
    inj0, summ0 = _injections(conditions, live, set(), set(), point_loads, avail)
    f0, _ = _solve(inj0, set())
    inj1, summ1 = _injections(conditions, live, lost_plants, lost_buses, point_loads, avail)
    trip = None
    if params.get("disruption") == "generation_trip":
        cc = str(params.get("country") or "BE").upper()
        mw = float(params.get("mw") or 0)
        cc_idx = np.array([i for i, b in enumerate(net.bus_ids) if (net.buses[b].get("country") or "") == cc])
        if not len(cc_idx) or mw <= 0:
            raise ValueError("A generation trip needs a modelled country (BE, DE, NL, FR, ...) and a positive MW.")
        inj1[cc_idx] -= mw / len(cc_idx)  # distributed resources: spread over the country's substations
        gen_buses = np.array([net.idx[p.bus] for p in _plants() if p.name not in lost_plants])
        weights = np.array([p.mw for p in _plants() if p.name not in lost_plants])
        np.add.at(inj1, gen_buses, mw * weights / weights.sum())  # reserves across the synchronous area pick it up pro rata
        trip = {"country": cc, "mw": mw, "fuel": params.get("fuel", "solar and wind (inverter-based)"), "fcr_reference_mw": FCR_REFERENCE_MW,
                "exceeds_reference_incident": mw > FCR_REFERENCE_MW,
                "reason": f"{mw:,.0f} MW lost at once vs the {FCR_REFERENCE_MW:,.0f} MW reference incident Continental Europe's FCR is sized for"}
    # New large loads (scenario engine): withdrawn at their substation, supplied pro rata by the running plants of their country.
    for el in params.get("extra_loads") or []:
        b, mw = int(el["bus_id"]), float(el["mw"])
        if b not in net.idx or mw <= 0:
            continue
        inj1[net.idx[b]] -= mw
        cc = net.buses[b].get("country") or ""
        ps = [p for p in _plants() if p.country == cc and p.name not in lost_plants and p.bus not in lost_buses] or [p for p in _plants() if p.name not in lost_plants]
        w = np.array([p.mw for p in ps])
        np.add.at(inj1, np.array([net.idx[p.bus] for p in ps]), mw * w / w.sum())
    # A lost substation also loses its load: keep it out of the injection so the rest of the grid is balanced.
    f1, island = _solve(inj1, opened)

    rating0 = net.rating.copy()
    rating1 = rating0.copy()
    for k, share in derate.items():
        rating1[k] = rating0[k] * share
    lines = np.where(net.is_line)[0]
    load0 = np.abs(f0) / rating0 * 100
    load1 = np.abs(f1) / rating1 * 100

    unserved = float(-np.minimum(inj1, 0)[island].sum()) if island.any() else 0.0
    # Unserved energy valued at the official VoLL of the country it is in (only where one is published).
    lost_by_cc: dict[str, float] = {}
    for i in np.where(island)[0]:
        cc = net.buses[net.bus_ids[i]].get("country") or ""
        lost_by_cc[cc] = lost_by_cc.get(cc, 0.0) + float(max(0.0, -inj1[i]))
    value_at_risk = [{"country": cc, "unserved_mwh": round(mw * hours, 1), "voll_eur_mwh": VOLL_EUR_MWH[cc]["value"], "eur": round(mw * hours * VOLL_EUR_MWH[cc]["value"]),
                      "source": VOLL_EUR_MWH[cc]["source"], "url": VOLL_EUR_MWH[cc]["url"]} for cc, mw in lost_by_cc.items() if cc in VOLL_EUR_MWH and mw > 0]
    delta = np.abs(f1) - np.abs(f0)
    order = lines[np.argsort(-np.abs(delta[lines]))][:top]

    def row(k: int) -> dict:
        return {**net.branch_info(int(k)), **_branch_geo(int(k)), "base_mw": round(float(f0[k]), 1), "risk_mw": round(float(f1[k]), 1),
                "delta_mw": round(float(delta[k]), 1), "base_loading_pct": round(float(load0[k]), 1), "risk_loading_pct": round(float(load1[k]), 1),
                "out_of_service": int(k) in opened}

    over0 = {int(k) for k in lines if load0[k] > OVERLOAD_PCT}
    over1 = {int(k) for k in lines if k not in opened and load1[k] > OVERLOAD_PCT}
    new_over = sorted(over1 - over0, key=lambda k: -load1[k])
    by_cc_delta: dict[str, float] = {}
    for k in lines:
        for cc in net.branch_info(int(k))["countries"]:
            by_cc_delta[cc] = by_cc_delta.get(cc, 0.0) + abs(float(delta[k]))

    return {
        "engine": ENGINE, "load_model": {"version": load_allocation.VERSION, "definition": load_allocation.DEFINITION, "point_loads": point_loads,
                                          "source": load_allocation.SOURCE},
        "data_origin": "model", "params": params | {"duration_hours": hours, "conditions": conditions},
        "disruption": {"open_branches": [net.branch_info(k) | _branch_geo(k) for k in sorted(opened)], "lost_plants": sorted(lost_plants),
                       "lost_substations": [{"bus_id": b, "name": net.buses[b]["name"], "kv": net.buses[b]["kv"], "lat": net.buses[b]["lat"], "lon": net.buses[b]["lon"],
                                             "net_load_mw": round(float(-inj0[net.idx[b]]), 1)} for b in lost_buses],
                       "derated": [net.branch_info(k) | {"remaining_rating_pct": round(s * 100)} for k, s in derate.items()]},
        "baseline": {"overloaded_lines": len(over0), "countries": summ0},
        "generation_trip": trip,
        "risk": {"overloaded_lines": len(over1), "countries": summ1, "islanded_substations": int(island.sum()),
                 "islanded": [{"bus_id": int(net.bus_ids[i]), "name": net.buses[net.bus_ids[i]]["name"], "kv": net.buses[net.bus_ids[i]]["kv"],
                               "lat": net.buses[net.bus_ids[i]]["lat"], "lon": net.buses[net.bus_ids[i]]["lon"], "net_load_mw": round(float(-inj1[i]), 1)}
                              for i in np.where(island)[0][:40]], "unserved_mw": round(unserved, 1),
                 "unserved_mwh": round(unserved * hours, 1),
                 "value_of_lost_load": value_at_risk,
                 "value_of_lost_load_note": "Unserved energy x the official value of lost load (EUR/MWh) of its country, where one is published. A societal cost estimate, not a forecast of Elia's costs."},
        "impact": {
            "new_overloads": [row(k) for k in new_over[:top]],
            "largest_flow_changes": [row(k) for k in order],
            "flow_change_by_country_mw": {cc: round(v) for cc, v in sorted(by_cc_delta.items(), key=lambda kv: -kv[1])},
            "headline": (f"{trip['reason']}: {'above' if trip['exceeds_reference_incident'] else 'within'} the reserve sizing. " if trip else "") + _headline(len(new_over), unserved, hours, [row(k) for k in order[:1] if abs(delta[k]) >= 1.0],
                                  [row(k) for k in derate]),
        },
        "assumptions": ASSUMPTIONS, "limitations": LIMITATIONS,
        "definition": "Two DC load flows on the GridKit model: baseline without and risk scenario with the disruption. Loading = |flow| / typical thermal rating. "
                      "Model output for screening; real ratings, topology changes and remedial actions by Elia's control room are not modelled.",
    }


def _headline(new_over: int, unserved: float, hours: float, top: list[dict], derated: list[dict] | None = None) -> str:
    parts = []
    for d in derated or []:
        parts.append(f"{d['name']} would run at {d['risk_loading_pct']:.0f}% of its reduced rating (was {d['base_loading_pct']:.0f}% of the full rating)")
    if unserved > 0:
        parts.append(f"{unserved:,.0f} MW of load is cut off from the modelled grid ({unserved * hours:,.0f} MWh over {hours:g} h)")
    parts.append((f"{new_over} lines go over their typical rating" if new_over != 1 else "1 line goes over its typical rating") if new_over else "no modelled line goes over its typical rating")
    if top:
        t = top[0]
        parts.append(f"the largest change is {t['name']} ({t['base_mw']:+.0f} to {t['risk_mw']:+.0f} MW)")
    text = "; ".join(parts)
    return text[:1].upper() + text[1:] + "."
