"""Scenario spec -> changes for the zonal PyPSA model (``zonal-map-v2``).

The zonal model (apps/sim, ``pypsa-zonal-v1``) has one node per country (BE, DE, NL, FR, GB external) and the main
interconnectors. Each translation returns the changes it can express and a note saying what it kept and what it
dropped. Outages reuse the Scenario lab's mapping (``risk.zonal``, ``zonal-map-v1``).
"""

from __future__ import annotations

from ..infra.network import islanded, network, station_buses
from ..risk import zonal as risk_zonal
from ..risk.simulate import _plants
from . import spec as S

VERSION = "zonal-map-v2"
ZONES = risk_zonal.ZONES
NotZonal = risk_zonal.NotZonal
#: Interconnector keys of the zonal model (apps/sim/grideye_sim/config.py LINKS).
LINK_KEYS = ("BE-NL", "BE-FR", "BE-DE", "BE-GB", "DE-NL", "DE-FR", "NL-GB", "FR-GB")


#: Weather/demand conditions as zonal changes. Same values as the scenario library (workstream C) so that confirmations
#: and precomputed results agree. Marked ``source: conditions`` so nothing adds them twice.
CONDITION_CHANGES: dict[str, list[dict]] = {
    "normal": [],
    "low_wind": [{"type": "renewables", "groups": ["wind_onshore", "wind_offshore"], "factor": 0.3, "source": "conditions"}],
    "high_wind": [{"type": "renewables", "groups": ["wind_onshore", "wind_offshore"], "factor": 1.6, "source": "conditions"}],
    "high_solar": [{"type": "renewables", "groups": ["solar"], "factor": 1.6, "source": "conditions"}],
    "high_demand": [{"type": "load", "factor": 1.1, "source": "conditions"}],
    "low_demand": [{"type": "load", "factor": 0.85, "source": "conditions"}],
}


def to_changes(spec: S.ScenarioSpec) -> tuple[list[dict], str]:
    """Changes for the spec, with its weather/demand condition. Winter stress and solar surplus carry the condition in
    their own parameters (demand, wind and solar factors), so those changes are the condition and are marked as such."""
    changes, note = _type_changes(spec)
    if spec.type in ("winter_stress", "solar_surplus"):
        return [c | {"source": "conditions"} if c["type"] in ("load", "renewables") else c for c in changes], note
    extra = CONDITION_CHANGES.get(spec.conditions, [])
    if extra:
        note += f" Conditions '{spec.conditions.replace('_', ' ')}' applied to the whole model."
    return list(changes) + [dict(c) for c in extra], note


def _offshore(cc: str) -> set[int]:
    """Offshore wind landing buses of a zone in the grid model. Belgium only for now: BE buses in the North Sea
    (north of 51.40 N, west of 3.4 E), without Borssele (Dutch wind farms, connected to the Dutch grid)."""
    if cc != "BE":
        return set()
    net = network()
    return {k for k, v in net.buses.items() if v.get("country") == "BE" and v["lat"] > 51.40 and v["lon"] < 3.4 and "borssele" not in (v["name"] or "").lower()}


def _substation(params: dict) -> tuple[list[dict], str]:
    """Whole substation out: its plants (risk.zonal) plus whatever it cuts off from the grid. Offshore wind landing
    buses that end up islanded take that share of the zone's offshore wind out. Topology from the GridKit model."""
    net = network()
    bus = int(params["bus_id"])
    site = station_buses(bus)
    cut = islanded(site)
    changes, parts = [], []
    try:
        ch, note = risk_zonal.to_zonal(params)
        changes += ch
        parts.append(note)
    except NotZonal:
        pass
    cc = (net.buses.get(bus) or {}).get("country")
    off = _offshore(cc or "")
    lost_off = off & (cut | site)
    if lost_off:
        factor = round(1 - len(lost_off) / len(off), 3)
        changes.append({"type": "renewables", "groups": ["wind_offshore"], "factor": factor, "zones": [cc]})
        names = sorted(net.buses[b]["name"] for b in lost_off)
        parts.append(f"{net.buses[bus]['name']} out (all {len(site)} voltage level{'s' if len(site) > 1 else ''}) cuts off "
                     f"{len(lost_off)} of {len(off)} {cc} offshore wind connections ({', '.join(names)}): {cc} offshore wind x{factor:g} for the modelled week.")
    if not changes:
        raise NotZonal(f"No plant, offshore wind or interconnector depends on {net.buses.get(bus, {}).get('name', bus)} in the grid model, and its local load "
                       "cannot be represented in a zonal model. The instant load flow covers it.")
    return changes, " ".join(parts)


def _type_changes(spec: S.ScenarioSpec) -> tuple[list[dict], str]:
    t = spec.type
    p = spec.params
    if t == "outage":
        params = p.model_dump(exclude_none=True) | {"duration_hours": spec.duration_hours}
        if p.disruption == "substation_outage" and p.bus_id is not None:
            return _substation(params)
        return risk_zonal.to_zonal(params)
    if t == "large_load":
        by_zone: dict[str, float] = {}
        dropped = []
        for s in p.sites:
            cc = s.country.upper()
            if cc in ZONES:
                by_zone[cc] = by_zone.get(cc, 0.0) + s.mw * p.load_factor
            else:
                dropped.append(f"{s.name} ({cc})")
        if not by_zone:
            raise NotZonal(f"None of the sites is in a zone of the PyPSA model ({', '.join(ZONES)}).")
        changes = [{"type": "zone_load_add", "zone": z, "mw": round(mw, 1)} for z, mw in by_zone.items()]
        note = "New constant demand per zone (connected MW x load factor " + f"{p.load_factor:g}): " + ", ".join(f"{z} +{mw:,.0f} MW" for z, mw in by_zone.items()) + "."
        if dropped:
            note += f" Outside the model's zones, left out: {', '.join(dropped)}."
        return changes, note
    if t == "price_policy":
        changes, parts = [], []
        if p.co2_eur_t is not None:
            changes.append({"type": "co2_price", "eur_t": p.co2_eur_t})
            parts.append(f"CO2 at {p.co2_eur_t:g} EUR/t")
        if p.gas_price_factor is not None:
            changes.append({"type": "fuel_cost", "fuel": "gas", "factor": p.gas_price_factor})
            parts.append(f"gas cost x{p.gas_price_factor:g}")
        for z, pct in p.demand_growth_pct.items():
            if z.upper() in ZONES:
                changes.append({"type": "load", "factor": round(1 + pct / 100, 4), "zones": [z.upper()]})
                parts.append(f"{z.upper()} demand {pct:+g}%")
        if p.tyndp_scenario:
            parts.append(f"TYNDP preset '{p.tyndp_scenario}' is applied by the scenario library where its data is available")
        if not changes:
            raise NotZonal("No price, CO2 or demand change to model.")
        return changes, "; ".join(parts) + ". Thermal costs move with the calibrated base case; GB stays an external market."
    if t == "winter_stress":
        names = set(p.plants_out)
        ids = [pl.id for pl in _plants() if pl.name in names]
        changes = [{"type": "load", "factor": p.demand_factor}, {"type": "renewables", "groups": ["wind_onshore", "wind_offshore"], "factor": p.wind_factor}]
        if ids:
            changes.append({"type": "plant_outage", "plant_ids": ids, "names": sorted(names)})
        return changes, f"Demand x{p.demand_factor:g}, wind output x{p.wind_factor:g}" + (f", {len(ids)} plant(s) out" if ids else "") + " over the modelled week."
    if t == "solar_surplus":
        changes = [{"type": "renewables", "groups": ["solar"], "factor": p.solar_factor}, {"type": "load", "factor": p.demand_factor}]
        if p.export_limit_factor != 1.0:
            changes += [{"type": "link_capacity", "link": k, "factor": p.export_limit_factor} for k in LINK_KEYS]
        return changes, f"Solar output x{p.solar_factor:g}, demand x{p.demand_factor:g}, interconnectors x{p.export_limit_factor:g}."
    if t == "project_delay":
        raise NotZonal("A delayed project adds no capacity the zonal model already has: its effect is shown with the grid load flow and the cost engine.")
    raise NotZonal("Asset economics reuses the prices of a solved scenario; it needs no new PyPSA run.")
