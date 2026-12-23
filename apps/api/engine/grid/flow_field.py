"""Every line of the grid model in one scenario, for the map (`flow-field-v2`).

`dcflow.run` gives the rows that a result shows: the 15 lines with the largest change, the new
overloads, the open branches. A map that plays a scenario needs more: the flow of each line
before and after, the substations that are cut off, the substations that take over their load,
and the plants that replace the lost power. This module gives them from the same two load flows
(`dcflow-gridkit-v5`): it reads the arrays of the run (`dcflow.FlowCapture`) and calculates no
new grid value. The state of a line uses the rules of the run: `materiality-v1` for a new
overload and `grid-risk-v1` for the N-1 watch list.

Geometry is not in the field: the caller has the lines and the substations of the grid model
(`data/grid.json`) and joins them by line ID and bus pair (one line ID of the file is not
unique). The flow of a line is positive from its first bus (`b0`) to its second bus (`b1`).

Results are model output for screening, never Elia measurements.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from engine.grid import dcflow, physics
from engine.grid.network import network

FLOW_FIELD_VERSION = "flow-field-v2"
#: A plant is in the list when its output changes by at least this many MW, or when it is lost.
PLANT_MIN_DELTA_MW = 1.0
#: The largest number of plants in the list. Lost plants are always in it.
PLANT_LIMIT = 60

LineState = Literal["none", "out", "derated", "overload", "watch"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FlowLines(_Model):
    """Every line of the synchronous model (no transformers), as columns: position `i` of each
    list is the same line. The lines are in the order of the grid file. One line ID of the grid
    file is not unique (5392: a line near Stuttgart and a cable at Zeebrugge), so the pair of
    buses is the key of a line together with its ID."""

    id: list[int] = Field(description="Line ID of the grid model. Join with from_bus and to_bus.")
    from_bus: list[int] = Field(description="Bus ID of the first bus (b0) of the line.")
    to_bus: list[int] = Field(description="Bus ID of the second bus (b1) of the line.")
    base_mw: list[float] = Field(
        description="Baseline flow in MW. Positive: from the first bus (b0) to the second (b1)."
    )
    risk_mw: list[float] = Field(description="Risk-case flow in MW. 0 for a line out of service.")
    base_loading_pct: list[float] = Field(description="Baseline loading, % of the rating.")
    risk_loading_pct: list[float] = Field(
        description="Risk-case loading, % of the rating of the risk case. 0 for a line out."
    )
    state: list[LineState] = Field(
        description=(
            "out: the scenario opens the line. overload: a new overload (materiality-v1). "
            "watch: a new line of the N-1 watch list (grid-risk-v1) that is not a new overload. "
            "derated: a derated line that is neither. none: every other line."
        )
    )


class CutOffSubstation(_Model):
    """A substation that the risk case cuts off from the grid: a substation that the scenario
    takes out, or one behind it whose load is cut off."""

    bus_id: int
    name: str
    country: str | None
    kv: int
    lat: float
    lon: float
    lost: bool = Field(description="True: the scenario takes this substation out.")
    cut_mw: float = Field(description="Load cut off at the substation, before backfeed (MW).")
    backfed_mw: float = Field(description="Moved to substations nearby by backfeed-v1 (MW).")
    unserved_mw: float = Field(description="cut_mw - backfed_mw.")


class BackfeedSubstation(_Model):
    """A live substation that takes over cut-off load through the lower-voltage network
    (`backfeed-v1`)."""

    bus_id: int
    name: str
    country: str | None
    kv: int
    lat: float
    lon: float
    mw: float = Field(description="Load that it takes over (MW).")


class PlantChange(_Model):
    """A plant whose output differs between the baseline and the risk case, or that is lost."""

    name: str
    fuel: str
    country: str
    lat: float = Field(description="Position of the plant in the plant list (WRI), not of its bus.")
    lon: float
    capacity_mw: float = Field(
        description=(
            "Capacity in service in 2026 (MW): the upper limit of its output, never above "
            "nominal_mw."
        )
    )
    base_mw: float
    risk_mw: float
    delta_mw: float = Field(description="risk_mw - base_mw.")
    lost: bool = Field(description="True: the scenario takes the plant or its substation out.")
    # flow-field-v2 (additive since engine-0.10.0)
    nominal_mw: float = Field(
        default=0.0, description="Nominal power of the plant in the plant list (MW)."
    )
    listed: bool = Field(
        default=True,
        description=(
            "False: the units of the 2026 fleet of this country and fuel that the plant list "
            "does not name. They are at the load substations of the country, so the row has no "
            "position (lat and lon are 0) and no mark on a map."
        ),
    )


class CountryDispatch(_Model):
    """How the plants of one country answer the scenario."""

    country: str
    up_mw: float = Field(description="Sum of the output rises of its plants (MW).")
    down_mw: float = Field(
        description="Sum of the output falls of its plants that are not lost (MW, positive)."
    )
    lost_mw: float = Field(
        description=(
            "Baseline output of its lost plants, plus the MW of a generation trip in the country."
        )
    )
    extra_import_mw: float = Field(
        description="MW more than in the baseline that the country takes from its neighbours."
    )


class LinkEnd(_Model):
    lat: float
    lon: float
    country: str
    substation: str | None = Field(description="The nearest 220-380 kV substation of the model.")


class LostLink(_Model):
    """The link or the border that an interconnector outage takes out."""

    key: str
    name: str
    kind: Literal["HVDC", "AC"]
    landing: LinkEnd | None = Field(
        description="HVDC: the end in the first country. Null for an AC border: see the lines out."
    )
    far: LinkEnd | None = Field(
        description="HVDC: the other end, when it is in the model (ALEGrO). Else null."
    )


class FlowFieldSummary(_Model):
    lines: int = Field(description="Lines in the field.")
    lines_out: int = Field(description="Lines with the state out.")
    new_overloads: int = Field(description="Lines with the state overload (materiality-v1).")
    new_watch: int = Field(
        description="Lines with the state watch: new on the N-1 watch list, and not an overload."
    )
    cut_off_mw: float = Field(description="Load cut off before backfeed (MW).")
    backfed_mw: float = Field(description="Load that backfeed-v1 moves (MW).")
    unserved_mw: float = Field(description="cut_off_mw - backfed_mw, as the run gives it.")


@dataclass(frozen=True)
class FlowField:
    """The parts of one field, and the load-flow result of the same two flows."""

    lines: FlowLines
    cut_off: list[CutOffSubstation]
    backfeed: list[BackfeedSubstation]
    plants: list[PlantChange]
    countries: list[CountryDispatch]
    lost_link: LostLink | None
    summary: FlowFieldSummary
    result: dcflow.LoadFlowResult


def _r1(value: float) -> float:
    """One decimal, and never a negative zero."""
    return round(float(value), 1) + 0.0


def _lines(cap: dcflow.FlowCapture) -> FlowLines:
    net = network()
    over = set(cap.new_over)
    watch = set(cap.new_watch)
    ids: list[int] = []
    from_bus: list[int] = []
    to_bus: list[int] = []
    base_mw: list[float] = []
    risk_mw: list[float] = []
    base_pct: list[float] = []
    risk_pct: list[float] = []
    states: list[LineState] = []
    for k in np.flatnonzero(net.is_line).tolist():
        out = k in cap.opened
        state: LineState = (
            "out"
            if out
            else "overload"
            if k in over
            else "watch"
            if k in watch
            else "derated"
            if k in cap.derate
            else "none"
        )
        branch = net.branches[k]
        ids.append(branch.id)
        from_bus.append(branch.b0)
        to_bus.append(branch.b1)
        base_mw.append(_r1(cap.f0[k]))
        risk_mw.append(0.0 if out else _r1(cap.f1[k]))
        base_pct.append(_r1(cap.load0[k]))
        risk_pct.append(0.0 if out else _r1(cap.load1[k]))
        states.append(state)
    return FlowLines(
        id=ids,
        from_bus=from_bus,
        to_bus=to_bus,
        base_mw=base_mw,
        risk_mw=risk_mw,
        base_loading_pct=base_pct,
        risk_loading_pct=risk_pct,
        state=states,
    )


def _substations(
    cap: dcflow.FlowCapture,
) -> tuple[list[CutOffSubstation], list[BackfeedSubstation]]:
    net = network()
    moved = cap.inj1 - cap.inj_cut  # > 0: load moved away; < 0: load taken over
    cut_off: list[CutOffSubstation] = []
    for i in np.flatnonzero(cap.island).tolist():
        bus_id = net.bus_ids[i]
        bus = net.buses[bus_id]
        lost = bus_id in cap.lost_buses
        cut = max(0.0, -float(cap.inj_cut[i]))
        backfed = max(0.0, float(moved[i]))
        if not lost and _r1(cut) <= 0:
            continue
        cut_off.append(
            CutOffSubstation(
                bus_id=bus_id,
                name=bus["name"],
                country=bus["country"],
                kv=bus["kv"],
                lat=bus["lat"],
                lon=bus["lon"],
                lost=lost,
                cut_mw=_r1(cut),
                backfed_mw=_r1(backfed),
                unserved_mw=_r1(max(0.0, cut - backfed)),
            )
        )
    cut_off.sort(key=lambda s: (-s.cut_mw, s.name))
    backfeed: list[BackfeedSubstation] = []
    for i in np.flatnonzero(~cap.island & (moved < 0)).tolist():
        bus_id = net.bus_ids[i]
        bus = net.buses[bus_id]
        mw = _r1(-float(moved[i]))
        if mw <= 0:
            continue
        backfeed.append(
            BackfeedSubstation(
                bus_id=bus_id,
                name=bus["name"],
                country=bus["country"],
                kv=bus["kv"],
                lat=bus["lat"],
                lon=bus["lon"],
                mw=mw,
            )
        )
    backfeed.sort(key=lambda s: (-s.mw, s.name))
    return cut_off, backfeed


def _dispatch(cap: dcflow.FlowCapture) -> tuple[list[PlantChange], list[CountryDispatch]]:
    plants = cap.d0.plants
    rows: list[PlantChange] = []
    by_cc: dict[str, list[float]] = {}  # country -> [up, down, lost]
    for i, p in enumerate(plants):
        base, risk = float(cap.d0.out[i]), float(cap.d1.out[i])
        delta = risk - base
        lost = p.name in cap.lost_plants or p.bus in cap.lost_buses
        acc = by_cc.setdefault(p.country, [0.0, 0.0, 0.0])
        # An entry that is not in the plant list loses only its part at a lost substation; the
        # rest of its change is its answer to the scenario.
        part_lost = cap.d1.rest_lost.get(i, 0.0)
        change = delta + part_lost
        if lost:
            acc[2] += base
        else:
            acc[2] += part_lost
            if change > 0:
                acc[0] += change
            else:
                acc[1] -= change
        if lost or abs(delta) >= PLANT_MIN_DELTA_MW:
            rows.append(
                PlantChange(
                    name=p.name,
                    fuel=p.fuel,
                    country=p.country,
                    lat=p.lat,
                    lon=p.lon,
                    capacity_mw=_r1(p.mw),
                    base_mw=_r1(base),
                    risk_mw=_r1(risk),
                    delta_mw=_r1(delta),
                    lost=lost,
                    nominal_mw=_r1(p.nominal_mw),
                    listed=p.listed,
                )
            )
    if cap.trip is not None:
        by_cc.setdefault(cap.trip.country, [0.0, 0.0, 0.0])[2] += cap.trip.mw
    rows.sort(key=lambda r: (-abs(r.delta_mw), r.name))
    lost_rows = [r for r in rows if r.lost]
    room = max(0, PLANT_LIMIT - len(lost_rows))
    kept = lost_rows + [r for r in rows if not r.lost][:room]
    kept.sort(key=lambda r: (-abs(r.delta_mw), r.name))

    countries: list[CountryDispatch] = []
    for cc in sorted(set(by_cc) | set(cap.d0.imports) | set(cap.d1.imports)):
        up, down, lost_mw = by_cc.get(cc, [0.0, 0.0, 0.0])
        row = CountryDispatch(
            country=cc,
            up_mw=_r1(up),
            down_mw=_r1(down),
            lost_mw=_r1(lost_mw),
            extra_import_mw=_r1(cap.d1.imports.get(cc, 0.0) - cap.d0.imports.get(cc, 0.0)),
        )
        if row.up_mw or row.down_mw or row.lost_mw or row.extra_import_mw:
            countries.append(row)
    countries.sort(key=lambda c: (-(c.lost_mw + c.up_mw + c.down_mw), c.country))
    return kept, countries


def _lost_link(result: dcflow.LoadFlowResult) -> LostLink | None:
    link = result.interconnector_outage
    if link is None:
        return None
    landing: LinkEnd | None = None
    far: LinkEnd | None = None
    if link.key in physics.HVDC_LINKS:
        net = network()
        _name, cc, lat, lon, far_cc, flat, flon, _cap = physics.HVDC_LINKS[link.key]

        def end(country: str, at_lat: float, at_lon: float) -> LinkEnd:
            bus = net.nearest_bus(at_lat, at_lon, min_kv=220)
            return LinkEnd(
                lat=at_lat,
                lon=at_lon,
                country=country,
                substation=net.buses[bus]["name"] if bus is not None else None,
            )

        landing = end(cc, lat, lon)
        if flat is not None and flon is not None:
            far = end(far_cc, flat, flon)
    return LostLink(key=link.key, name=link.name, kind=link.kind, landing=landing, far=far)


def build(case: dcflow.FlowCase) -> FlowField:
    """The field of one case: the two load flows of `dcflow.run`, with every line."""
    captured: list[dcflow.FlowCapture] = []
    result = dcflow.run(case, capture=captured)
    cap = captured[0]
    lines = _lines(cap)
    cut_off, backfeed = _substations(cap)
    plants, countries = _dispatch(cap)
    return FlowField(
        lines=lines,
        cut_off=cut_off,
        backfeed=backfeed,
        plants=plants,
        countries=countries,
        lost_link=_lost_link(result),
        summary=FlowFieldSummary(
            lines=len(lines.id),
            lines_out=lines.state.count("out"),
            new_overloads=lines.state.count("overload"),
            new_watch=lines.state.count("watch"),
            cut_off_mw=_r1(cap.cut_mw),
            backfed_mw=_r1(cap.moved_mw),
            unserved_mw=_r1(cap.unserved_mw),
        ),
        result=result,
    )
