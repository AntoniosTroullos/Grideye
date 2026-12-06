"""Translate a node-level risk scenario into the zonal PyPSA model's changes (``zonal-map-v1``).

The PyPSA confirmation run (apps/sim) has one node per country and the main interconnectors, so only part of a
node-level disruption can be expressed there. Each translation says what it kept and what it dropped:

* cross-border line out or derated -> the matching interconnector corridor loses that line's typical rating;
* substation out -> the plants attached to it are out (its local load cannot be represented zonally);
* plant out -> that plant is out;
* distributed generation trip -> the country loses that many MW of generation for the stated hours;
* a line inside one country -> not representable in a zonal model (the instant load flow covers it).
"""

from __future__ import annotations

from ..infra.network import network
from .simulate import _plants

VERSION = "zonal-map-v1"
#: Interconnector corridors of the zonal model (apps/sim/grideye_sim/config.py LINKS): country pair -> (key, MW).
CORRIDORS = {frozenset(("BE", "NL")): ("BE-NL", 2400), frozenset(("BE", "FR")): ("BE-FR", 2800), frozenset(("BE", "DE")): ("BE-DE", 1000),
             frozenset(("DE", "NL")): ("DE-NL", 4000), frozenset(("DE", "FR")): ("DE-FR", 3000)}
ZONES = ("BE", "DE", "NL", "FR")


class NotZonal(ValueError):
    pass


def to_zonal(params: dict) -> tuple[list[dict], str]:
    net = network()
    kind = params.get("disruption")
    hours = float(params.get("duration_hours", 24))
    if kind in ("line_outage", "line_derate"):
        k = net.line_pos.get(int(params.get("line_id") or -1))
        if k is None:
            raise NotZonal("Unknown line.")
        info = net.branch_info(k)
        pair = frozenset(info["countries"])
        if len(pair) != 2 or pair not in CORRIDORS:
            raise NotZonal(f"{info['name']} lies inside one country (or outside the zonal model's corridors): a zonal model cannot see it. The instant load flow covers it.")
        key, cap = CORRIDORS[pair]
        lost = float(info["rating_mw"] or 0) * (1.0 if kind == "line_outage" else float(params.get("capacity_reduction_pct", 50)) / 100)
        factor = max(0.0, round(1 - lost / cap, 3))
        return [{"type": "link_capacity", "link": key, "factor": factor}], f"{info['name']} is on the {key} corridor: its typical rating ({lost:.0f} MW) is removed from the corridor's {cap} MW for the modelled week."
    if kind == "substation_outage":
        bus = int(params.get("bus_id") or -1)
        ps = [p for p in _plants() if p.bus == bus]
        name = net.buses.get(bus, {}).get("name", str(bus))
        if not ps:
            raise NotZonal(f"No reference power plant is attached to {name}, and its local load cannot be represented in a zonal model. The instant load flow covers it.")
        return ([{"type": "plant_outage", "plant_ids": [p.id for p in ps], "names": [p.name for p in ps]}],
                f"{name} out: the plants attached to it ({', '.join(p.name for p in ps)}) are out for the modelled week; its local load cannot be represented zonally.")
    if kind == "plant_outage":
        p = next((p for p in _plants() if p.name == params.get("plant_name")), None)
        if p is None:
            raise NotZonal("Unknown plant.")
        return [{"type": "plant_outage", "plant_ids": [p.id], "names": [p.name]}], f"{p.name} is out for the modelled week."
    if kind == "generation_trip":
        cc = str(params.get("country") or "").upper()
        if cc not in ZONES:
            raise NotZonal(f"{cc} is not a zone of the PyPSA model ({', '.join(ZONES)}).")
        mw = float(params.get("mw") or 0)
        return ([{"type": "zone_generation_loss", "zone": cc, "mw": mw, "hours": hours}],
                f"{cc} loses {mw:,.0f} MW of generation for the first {hours:g} h of the modelled week; the market re-dispatches around it (no frequency dynamics).")
    raise NotZonal(f"Unknown disruption {kind}.")
