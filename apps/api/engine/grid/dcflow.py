"""Baseline against risk case on the 220-380 kV grid model (`dcflow-gridkit-v6`).

Port of the reference project's `risk/simulate.py` (`dcflow-gridkit-v1`, TASKS.md T5.7). Two DC
load flows: one without and one with the disruption. It answers in about a second.

v3 (2026-12-10) keeps the topology, the IDs and every output field of v2, and deepens the
physics (rules in `engine.grid.physics`, ported from the GridEye API model `redispatch-v2`):
* Plants: capacities calibrated to the 2026 fleet (`fleet-calibration-v1`): Doel 1-3, Tihange
  1-2 and the German nuclear units are gone. Availability = 2023-2024 capacity factors
  (`availability-2024-v1`).
* Dispatch (`merit-order-response-v1`): wind, solar and must-run units at their availability;
  dispatchable units meet the load of their country in merit order; a country that is short
  imports from the free capacity of its neighbours. A lost plant, a new load and (after the
  reserves) a generation trip are covered the same way, not pro rata.
* Load: `load-allocation-v1`, then `load-cap-v1` (no substation takes more than 70 % of the
  summed ratings of its branches).
* Generation trip: the lost units sit where the load is (load shares), and the frequency nadir
  and RoCoF of the trip come from one aggregated machine for Continental Europe
  (`freq-timeline-v1`, the same equation as the API).
* Lost or islanded substations: their load moves to live substations within 30 km through the
  150/70 kV or 110 kV network, up to half of their own load (`backfeed-v1`). The headline gives
  the upper bound without backfeed.
* Ratings: winter rating x1.10 when the case is a winter case (`seasonal-rating-v1`).
* New overloads only when material (`materiality-v1`): at least 105 %, +5 points and +10 MW.

v2 changes against the reference: the engine is stateless (the caller sends the live load), no
data-centre point loads, and `demand_factor` / `availability_factors` for stress cases.

Since engine-0.8.0 a case can carry the weather forecast of its hours (`weather-flow-v2`, rules in
`engine.grid.weather_flow`): wind and solar of the forecast countries run at the mean of the
forecast in place of the table, and the load of a country with no live load is its modelled
generation at the table availability plus the temperature change.

v4 (2026-12-10, user decision): the limits of each unit.
* The upper limit of the output of a plant is its nominal power (`fleet-calibration-v2`). v3 let
  a plant go to 90 % of a capacity that the calibration had multiplied (a 465 MW gas plant had
  823 MW). The 2026 fleet that the plant list does not name is one entry for each country and
  fuel, at the load substations of the country in proportion to the load.
* `merit-order-response-v2`: no unit goes above its nominal power. v1 raised every running unit
  pro rata when no unit had free capacity. Now that load is not supplied, and the result gives it
  as `shortage_mw`.

v6 (2026-12-24): fewer false overloads in the baseline.
* A large plant connects at 380 kV (`plant-connection-v1` in `fleet-calibration-v4`), and the closed
  nuclear plant Fessenheim is gone.
* `load-cap-v2`: the units that the plant list does not name sit at the load substations in
  proportion to the load after the cap. v5 used the shares before the cap, so a substation with a
  capped load could still get more generation than its lines can carry.

Results are model output for screening, never Elia measurements.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from engine.grid import load_allocation, physics
from engine.grid.network import (
    BASE_MVA,
    LIMITATIONS,
    LINE_TYPE_SOURCE,
    RATING_MVA,
    X_OHM_KM,
    BoolArray,
    BranchRef,
    FloatArray,
    dataset,
    km,
    network,
    station_buses,
)
from engine.grid.plants import (
    BATTERY_FUEL,
    BATTERY_UNITS,
    FLEET_CALIBRATION_VERSION,
    FLEET_SOURCE,
    HYDRO_STORAGE_VERSION,
    PLANT_MAX_KM,
    PLANTS_SOURCE,
    REST_BUS,
    REST_SOURCE,
    Plant,
    attached_plants,
    battery_hours,
    fleet_plants,
)
from engine.models import ILLUSTRATIVE_SCREENING_DEFAULT, SOURCE_REQUEST, Assumption

#: v5 (engine-0.11.0): hydro and batteries from ENTSO-E (fleet-calibration-v3) and the battery
#: response of merit-order-response-v3.
#: v6 (engine-0.12.0): plant-connection-v1 (fleet-calibration-v4) and load-cap-v2.
DCFLOW_VERSION = "dcflow-gridkit-v6"
#: The weather forecast of the hours of a scenario in the load flow (engine.grid.weather_flow).
WEATHER_FLOW_VERSION = "weather-flow-v2"
WEATHER_FLOW_LIMITATION = (
    "Weather (weather-flow-v2): wind, solar and the temperature effect on the load are the mean of "
    "the forecast over the hours of the scenario, so the flows are one average hour of those "
    "hours, not the peak hour. Countries outside the forecast keep the annual table."
)

Conditions = Literal["normal", "low_wind", "high_wind", "high_solar", "high_demand", "low_demand"]
Disruption = Literal[
    "none",
    "line_outage",
    "line_derate",
    "substation_outage",
    "plant_outage",
    "generation_trip",
    "interconnector_outage",
]

#: Typical share of the installed capacity that produces in an average hour: rounded annual
#: capacity factors of 2023-2024 in the Elia Group area and its neighbours (Energy-Charts,
#: ENTSO-E statistics; `availability-2024-v1`). v2 used older, higher values, which made the
#: balanced German load about 74 GW against a real average of about 52 GW.
AVAILABILITY_VERSION = "availability-2024-v1"
AVAILABILITY_SOURCE = (
    "Rounded annual capacity factors 2023-2024 (Energy-Charts, ENTSO-E statistics), "
    "availability-2024-v1"
)
AVAILABILITY: dict[str, float] = {
    "Nuclear": 0.75,
    "Coal": 0.30,
    "Gas": 0.25,
    "Oil": 0.05,
    "Hydro": 0.35,
    "Wind": 0.22,
    "Solar": 0.11,
    "Biomass": 0.60,
    "Waste": 0.60,
    "Cogeneration": 0.50,
    "Storage": 0.0,
    #: A battery charges and discharges within the day: its mean output in an average hour is 0.
    BATTERY_FUEL: 0.0,
    "Wave and Tidal": 0.20,
    "Other": 0.30,
}
DEFAULT_AVAILABILITY = 0.3
CONDITION_AVAILABILITY: dict[Conditions, dict[str, float]] = {
    "normal": {},
    "low_wind": {"Wind": 0.05},
    "high_wind": {"Wind": 0.70},
    "high_solar": {"Solar": 0.55},
    "high_demand": {},
    "low_demand": {},
}
CONDITION_DEMAND: dict[Conditions, float] = {
    "normal": 1.0,
    "low_wind": 1.0,
    "high_wind": 1.0,
    "high_solar": 1.0,
    "high_demand": 1.15,
    "low_demand": 0.8,
}
OVERLOAD_PCT = 100.0
#: Value of lost load, only where an official value exists (TASKS.md D4). Belgium: the VoLL of
#: the draft Royal Decree that Commission Decision (EU) 2022/639 assessed.
VOLL_EUR_MWH: dict[str, tuple[float, str, str]] = {
    "BE": (
        16033.0,
        "Belgian VoLL, Commission Decision (EU) 2022/639",
        "https://eur-lex.europa.eu/eli/dec/2022/639/oj",
    ),
}
#: Continental Europe sizes its frequency containment reserve for a 3,000 MW reference incident.
FCR_REFERENCE_MW = 3000.0
FCR_SOURCE = "ENTSO-E Continental Europe: reference incident for the frequency containment reserve"

FLOW_LIMITATIONS = [
    *LIMITATIONS,
    "The base case is a stylised average hour, not the actual dispatch of today. Some baseline "
    "overloads are artefacts: compare the baseline with the risk case, not absolute values. "
    "A new overload counts only at 105 % or more, +5 points and +10 MW (materiality-v1).",
    "Plants come from the WRI list (data to 2021). The upper limit of a plant is its nominal "
    "power (fleet-calibration-v4). Closures such as Doel 1-3, Tihange 1-2, Fessenheim and the "
    "German nuclear exit are in the model. The list does not name all of the 2026 fleet: the rest of each "
    "country and fuel (most of the wind and solar, new gas units) has no known place, so it is "
    "at the load substations of its country in proportion to the load.",
    "Hydro and pumped storage are one fuel from ENTSO-E (hydro-storage-v1). ENTSO-E gives no "
    "stored energy for a hydro plant, so a pumped-storage plant has no energy limit in the model. "
    "Batteries have one (merit-order-response-v3); ENTSO-E reports none for FR and NL.",
    "Frequency: one aggregated machine for Continental Europe (freq-timeline-v1). No voltage, "
    "rotor angles, protection or oscillations; the flows are steady state after the reserves.",
    "Backfeed through the 150/70 kV and 110 kV networks is a rule (30 km, up to half of the "
    "receiving substation's load), not a model of those networks.",
]
METHOD = (
    "Two DC load flows on the GridKit model: the baseline without the disruption and the risk "
    "case with it. Dispatch in merit order with imports from neighbours, each unit up to its "
    "nominal power, load capped by the branch ratings, backfeed of cut-off load within 30 km, "
    "winter ratings in winter cases. "
    "Loading = |flow| / typical thermal rating. Model output for screening: real ratings, "
    "topology changes and remedial actions of the control room are not modelled."
)
VOLL_NOTE = (
    "Unserved energy x the official value of lost load (EUR/MWh) of its country, where one is "
    "published. A cost for society, not a forecast of the costs of Elia."
)


@dataclass(frozen=True)
class FlowWeather:
    """The weather forecast of the hours of a scenario for one load flow (`weather-flow-v2`).
    `engine.grid.weather_flow.flow_weather` makes it from the hourly forecast."""

    #: Provider, model run and the hours that the means cover.
    source: str
    hours: int
    #: Country -> fuel ("Wind", "Solar") -> mean share of the installed capacity over the hours.
    availability: Mapping[str, Mapping[str, float]]
    #: Country -> load change in MW from the mean temperature (countries with no live load).
    load_change_mw: Mapping[str, float]
    #: Country -> mean temperature over the hours (degC).
    mean_temperature_c: Mapping[str, float]


@dataclass(frozen=True)
class FlowCase:
    """Inputs of one baseline-against-risk run."""

    disruption: Disruption = "none"
    duration_hours: float = 24.0
    conditions: Conditions = "normal"
    line_id: int | None = None
    bus_id: int | None = None
    plant_name: str | None = None
    capacity_reduction_pct: float = 50.0
    country: str | None = None
    mw: float | None = None
    #: New loads of the risk case: (bus ID, MW).
    extra_loads: tuple[tuple[int, float], ...] = ()
    #: More plants out of service in the risk case (winter stress).
    lost_plant_names: tuple[str, ...] = ()
    #: When set, it replaces the demand factor of the conditions.
    demand_factor: float | None = None
    #: Fuel -> multiplier of its availability (after the conditions), with a maximum of 100 %.
    availability_factors: Mapping[str, float] = field(default_factory=dict)
    #: Country -> live total load in MW, when the caller has one.
    live_load_mw: Mapping[str, float] = field(default_factory=dict)
    #: "winter" raises every line rating by the winter factor (`seasonal-rating-v1`).
    season: Literal["typical", "winter"] = "typical"
    #: Move the load of a lost or islanded substation to live substations nearby
    #: (`backfeed-v1`). False gives the upper bound of the unserved load.
    backfeed: bool = True
    #: For interconnector_outage: an HVDC link or AC border by key ("BE-GB") or name ("Nemo").
    interconnector: str | None = None
    #: The weather forecast of the hours of the case (`weather-flow-v2`), or None: the table.
    weather: FlowWeather | None = None


class LineFlow(BranchRef):
    """One line with its flow in the baseline and in the risk case."""

    coords: list[list[float]]
    base_mw: float
    risk_mw: float
    delta_mw: float
    base_loading_pct: float
    risk_loading_pct: float
    out_of_service: bool


class OpenBranch(BranchRef):
    coords: list[list[float]]


class DeratedLine(BranchRef):
    remaining_rating_pct: float


class LostSubstation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bus_id: int
    name: str
    kv: int
    lat: float
    lon: float


class CountryBalance(BaseModel):
    """Demand and generation of one country in the risk case."""

    model_config = ConfigDict(extra="forbid")

    country: str
    demand_mw: float
    load_source: Literal["live_total_from_request", "balanced_to_modelled_generation"]
    plants_running: int
    plants_lost: int


class GenerationTrip(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country: str
    mw: float
    fcr_reference_mw: float
    exceeds_reference_incident: bool
    reason: str


class LostLoadValue(BaseModel):
    """Unserved energy of one country at its official value of lost load."""

    model_config = ConfigDict(extra="forbid")

    country: str
    unserved_mwh: float
    voll_eur_mwh: float
    eur: float
    source: str
    url: str


class FrequencyPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    t_s: float
    hz: float


class FrequencyResult(BaseModel):
    """Frequency of Continental Europe after a sudden loss of infeed (`freq-timeline-v1`)."""

    model_config = ConfigDict(extra="forbid")

    model_version: str = physics.FREQUENCY_VERSION
    loss_mw: float = Field(description="Infeed lost at once (MW).")
    cause: str
    nadir_hz: float = Field(description="Lowest frequency (Hz).")
    nadir_at_s: float = Field(description="Seconds after the loss.")
    rocof_hz_s: float = Field(description="Initial rate of change of frequency (Hz/s).")
    system_inertia_h_s: float = Field(description="Inertia constant of the system (s).")
    load_shedding: bool = Field(
        description=f"True when the nadir reaches {physics.UFLS_HZ} Hz (automatic load shedding)."
    )
    timeline: list[FrequencyPoint] = Field(description="Frequency over the first 15 minutes.")


class UnservedRange(BaseModel):
    """Unserved load with and without the 150/70 kV (110 kV) backfeed (`backfeed-v1`)."""

    model_config = ConfigDict(extra="forbid")

    low_mw: float = Field(description="With backfeed to substations within 30 km.")
    high_mw: float = Field(description="Without backfeed: all load of the cut-off substations.")
    low_mwh: float
    high_mwh: float
    moved_by_backfeed_mw: float


class TsoRedispatch(BaseModel):
    """Redispatch to remove the new overloads, in the control area of one TSO."""

    model_config = ConfigDict(extra="forbid")

    tso: str
    lines: int
    mw: float = Field(description="Flow above rating on its newly overloaded lines (MW).")
    mwh: float
    eur: float
    eur_mwh: float = Field(description="Average redispatch cost used (EUR/MWh).")


class N1Line(BranchRef):
    base_loading_pct: float
    risk_loading_pct: float


class N1Watch(BaseModel):
    """Lines at 70 % or more of their rating in the risk case (N-1 proxy, `grid-risk-v1`)."""

    model_config = ConfigDict(extra="forbid")

    threshold_pct: float = physics.N1_WATCH_PCT
    lines_above: int = Field(description="Lines at or above the threshold in the risk case.")
    baseline_lines_above: int
    new_lines: list[N1Line] = Field(
        description="Lines that cross the threshold in the risk case (rise of 5 points or more)."
    )


class InterconnectorOutage(BaseModel):
    """The loss of an HVDC link or an AC border (`interconnector-outage-v1`)."""

    model_config = ConfigDict(extra="forbid")

    model_version: str = physics.INTERCONNECTOR_VERSION
    key: str
    name: str
    kind: Literal["HVDC", "AC"]
    countries: list[str]
    capacity_mw: float | None
    lost_import_mw: float = Field(
        description=(
            "Import into the first country that stops (HVDC) or must reroute (AC); "
            "negative: export."
        )
    )
    import_source: str
    landing_substation: str | None
    replaced_in_country_mw: float
    replaced_from_abroad_mw: float
    opened_lines: int
    frequency_event: bool = Field(
        description="True when the link connects another synchronous area (Great Britain)."
    )


class LoadFlowResult(BaseModel):
    """Result of `dcflow-gridkit-v4`: the baseline against the risk case."""

    model_config = ConfigDict(extra="forbid")

    model_version: str = DCFLOW_VERSION
    duration_hours: float
    conditions: Conditions
    open_branches: list[OpenBranch]
    lost_plants: list[str]
    lost_substations: list[LostSubstation]
    derated_lines: list[DeratedLine]
    generation_trip: GenerationTrip | None
    baseline_overloaded_lines: int
    risk_overloaded_lines: int
    countries: list[CountryBalance]
    islanded_substations: int
    unserved_mw: float
    unserved_mwh: float
    value_of_lost_load: list[LostLoadValue]
    value_of_lost_load_note: str = VOLL_NOTE
    new_overloads: list[LineFlow]
    largest_flow_changes: list[LineFlow]
    flow_change_by_country_mw: dict[str, int]
    headline: str
    method: str = METHOD
    limitations: list[str]
    # grid-risk-v1 (additive since engine-0.6.0)
    frequency: FrequencyResult | None = None
    unserved_range: UnservedRange | None = None
    redispatch_by_tso: list[TsoRedispatch] = Field(default_factory=list)
    n1_watch: N1Watch | None = None
    interconnector_outage: InterconnectorOutage | None = None
    # weather-flow-v1 (additive since engine-0.8.0)
    weather: str | None = Field(
        default=None,
        description=(
            "The weather forecast that set wind, solar and the temperature effect on the load "
            "(weather-flow-v2), or null: the annual table and the conditions."
        ),
    )
    # dcflow-gridkit-v4 (additive since engine-0.10.0)
    shortage_mw: float = Field(
        default=0.0,
        description=(
            "Load of the risk case that no unit of the model can supply, because every unit is "
            "at its nominal power (MW). It is not in unserved_mw, which is the cut-off load."
        ),
    )
    baseline_shortage_mw: float = Field(default=0.0, description="The same for the baseline (MW).")


@dataclass(frozen=True)
class FlowCapture:
    """The arrays of one `run`, for a caller that needs every line and every bus and not only
    the rows of `LoadFlowResult` (`engine.grid.flow_field`, `flow-field-v2`). The arrays are in
    the order of the network: branches (`Network.branches`) or buses (`Network.bus_ids`)."""

    #: Flow of each branch in MW: baseline and risk case. Positive: from its first bus.
    f0: FloatArray
    f1: FloatArray
    #: Loading of each branch in % of its rating: baseline and risk case.
    load0: FloatArray
    load1: FloatArray
    #: Rating of each branch in the risk case (MW), after the season and a derate.
    rating1: FloatArray
    #: The buses that the risk case cuts off from the main island.
    island: BoolArray
    #: Branch positions that the case opens, and the remaining rating share of a derated one.
    opened: frozenset[int]
    derate: Mapping[int, float]
    lost_plants: frozenset[str]
    lost_buses: frozenset[int]
    #: Branch positions of every new overload (`materiality-v1`) and of every new line of the
    #: N-1 watch list (`grid-risk-v1`), the most loaded first. Not cut to the `top` rows.
    new_over: tuple[int, ...]
    new_watch: tuple[int, ...]
    #: Dispatch of the baseline and of the risk case (same plant order as `fleet_plants()`).
    d0: _Dispatch
    d1: _Dispatch
    #: Injection of each bus in the risk case (MW), before and after `backfeed-v1`.
    inj_cut: FloatArray
    inj1: FloatArray
    cut_mw: float
    moved_mw: float
    unserved_mw: float
    trip: GenerationTrip | None


def _modifiers(case: FlowCase) -> tuple[dict[str, float], float]:
    """Availability of each fuel and the demand factor of one case."""
    avail = AVAILABILITY | CONDITION_AVAILABILITY[case.conditions]
    for fuel, factor in case.availability_factors.items():
        avail[fuel] = min(1.0, avail.get(fuel, DEFAULT_AVAILABILITY) * factor)
    demand = (
        case.demand_factor if case.demand_factor is not None else CONDITION_DEMAND[case.conditions]
    )
    return avail, demand


@dataclass
class _Dispatch:
    """Output and free capacity of each entry of the fleet (same order as `fleet_plants()`).
    The output of an entry is never above its capacity in service, which is never above its
    nominal power: `out + head <= mw`."""

    plants: tuple[Plant, ...]
    out: FloatArray
    head: FloatArray
    load: FloatArray
    summary: list[CountryBalance]
    #: MW that each country takes from its neighbours (market response and imports).
    imports: dict[str, float] = field(default_factory=dict)
    #: Entry position -> its share at each bus, for the entries that are not in the plant list
    #: (`fleet-calibration-v2`). The shares of one entry add up to 1.
    spread: dict[int, FloatArray] = field(default_factory=dict)
    #: Country -> load that no unit of the model can supply (MW): every unit is at its limit.
    shortage: dict[str, float] = field(default_factory=dict)
    #: Entry position -> the output that it loses with a lost substation (MW), for the entries
    #: that are not in the plant list: only their part at that substation is lost.
    rest_lost: dict[int, float] = field(default_factory=dict)

    def _order(self, cc: str | None, abroad: bool) -> list[int]:
        idx = [
            i
            for i, p in enumerate(self.plants)
            if self.head[i] > 0 and ((p.country != cc) if abroad else (p.country == cc))
        ]
        return sorted(idx, key=lambda i: physics.MARGINAL_COST_EUR_MWH[self.plants[i].fuel])

    def supply(self, mw: float, cc: str | None) -> None:
        """Raise output by `mw`: units of `cc` with free capacity in merit order, then the free
        capacity abroad pro rata. No unit goes above its nominal power: when no free capacity is
        left, the rest is load that is not supplied (`shortage`)."""
        rem = mw
        for i in self._order(cc, abroad=False):
            take = min(self.head[i], rem)
            self.out[i] += take
            self.head[i] -= take
            rem -= take
            if rem <= 1e-9:
                return
        abroad = self._order(cc, abroad=True)
        free = float(self.head[abroad].sum()) if abroad else 0.0
        if free > 0:
            take = min(free, rem)
            share = self.head[abroad] / free * take
            self.out[abroad] += share
            self.head[abroad] -= share
            rem -= take
            if cc:
                self.imports[cc] = self.imports.get(cc, 0.0) + take
        if rem > 1e-9:
            self._shed(rem, cc)

    def _shed(self, mw: float, cc: str | None) -> None:
        """Take `mw` off the load of `cc`, pro rata over its substations; what is more than the
        load of `cc` comes off the load of the other countries."""
        net = network()
        own: BoolArray = np.array([bool(cc) and c == cc for c in net.country], dtype=np.bool_)
        rem = mw
        for mask in (own, ~own):
            total = float(self.load[mask].sum())
            take = min(rem, total)
            if take <= 0:
                continue
            self.load[mask] *= 1 - take / total
            rem -= take
        key = cc or ""
        self.shortage[key] = self.shortage.get(key, 0.0) + (mw - rem)

    def reduce(self, mw: float, idx: list[int]) -> None:
        """Lower output by `mw` among `idx`: dispatchable units from the most expensive, then the
        rest (curtailment) pro rata."""
        rem = mw
        disp = [i for i in idx if self.plants[i].fuel in physics.MARGINAL_COST_EUR_MWH]
        for i in sorted(disp, key=lambda i: -physics.MARGINAL_COST_EUR_MWH[self.plants[i].fuel]):
            take = min(float(self.out[i]), rem)
            self.out[i] -= take
            self.head[i] += take
            rem -= take
            if rem <= 1e-9:
                return
        rest = [i for i in idx if self.out[i] > 0]
        total = float(self.out[rest].sum()) if rest else 0.0
        if total > 0:
            self.out[rest] *= max(0.0, 1 - rem / total)

    def generation(self) -> FloatArray:
        """Output at each bus (MW). An entry that is not in the plant list is at the load
        substations of its country (`spread`)."""
        net = network()
        gen: FloatArray = np.zeros(len(net.bus_ids))
        at = [i for i, p in enumerate(self.plants) if p.bus != REST_BUS]
        np.add.at(
            gen, np.array([net.idx[self.plants[i].bus] for i in at], dtype=np.intp), self.out[at]
        )
        for i, share in self.spread.items():
            gen += float(self.out[i]) * share
        return gen

    def injections(self) -> FloatArray:
        return self.generation() - self.load


def _rest_share(
    cc: str, load: Mapping[int, float], lost_buses: frozenset[int] = frozenset()
) -> FloatArray:
    """Share at each bus of an entry of `cc` that is not in the plant list: the load of the bus
    after the cap (`load-cap-v2`), without the lost substations. `load` is empty for a country with
    no demand: then the uncapped shares (`load-allocation-v1`). All zero when the country has no
    live load bus."""
    net = network()
    share: FloatArray = np.zeros(len(net.bus_ids))
    for b, w in (load or load_allocation.shares(cc)).items():
        if b not in lost_buses:
            share[net.idx[b]] = w
    total = float(share.sum())
    return share / total if total > 0 else share


def _bus_capacity() -> FloatArray:
    """`load-cap-v2`: the most load that each bus can take (MW), LOAD_CAP_SHARE x the summed
    ratings of its branches. Infinity where no branch has a rating."""
    net = network()
    rated = np.nan_to_num(net.rating, nan=0.0)
    cap: FloatArray = np.zeros(len(net.bus_ids))
    np.add.at(cap, net.f, rated)
    np.add.at(cap, net.t, rated)
    cap *= physics.LOAD_CAP_SHARE
    cap[cap <= 0] = np.inf
    return cap


def _allocate_capped(cc: str, total: float) -> dict[int, float]:
    """`load-allocation-v1`, then `load-cap-v2`: load above the cap of a bus moves to the other
    load buses of its country, pro rata to their shares."""
    net = network()
    share = load_allocation.shares(cc)
    if not share or total <= 0:
        return load_allocation.allocate(cc, total)
    cap = _bus_capacity()
    out = {b: total * w for b, w in share.items()}
    for _ in range(10):
        over = {b: mw - cap[net.idx[b]] for b, mw in out.items() if mw > cap[net.idx[b]]}
        if not over:
            break
        for b in over:
            out[b] = float(cap[net.idx[b]])
        free = {b: share[b] for b in out if out[b] < cap[net.idx[b]]}
        weight = sum(free.values())
        if weight <= 0:
            break
        excess = sum(over.values())
        for b, w in free.items():
            out[b] += excess * w / weight
    return out


def _plant_share(case: FlowCase, plant: Plant, avail_by_fuel: Mapping[str, float]) -> float:
    """Availability of one plant: the forecast mean of its country and fuel (`weather-flow-v2`)
    times the scenario factor of the fuel, with a maximum of 100 %; else the table value."""
    forecast = case.weather.availability.get(plant.country, {}) if case.weather else {}
    share = forecast.get(plant.fuel)
    if share is None:
        return avail_by_fuel.get(plant.fuel, DEFAULT_AVAILABILITY)
    return min(1.0, share * case.availability_factors.get(plant.fuel, 1.0))


def _dispatch(
    case: FlowCase,
    lost_plants: set[str],
    lost_buses: set[int],
    cut_buses: frozenset[int] = frozenset(),
) -> _Dispatch:
    """`merit-order-response-v2`: wind, solar and the other units run at their availability; the
    dispatchable units of each country then meet its load in merit order, and a country that
    cannot cover its load imports from the free capacity of its neighbours. Lost plants are
    replaced in the same way. Without a live load, the load of a country equals its modelled
    generation (no schedules), as in v2."""
    net = network()
    plants = fleet_plants()
    avail_by_fuel, demand_factor = _modifiers(case)
    typical = np.array([p.mw * avail_by_fuel.get(p.fuel, DEFAULT_AVAILABILITY) for p in plants])
    avail = (
        typical
        if case.weather is None
        else np.array([p.mw * _plant_share(case, p, avail_by_fuel) for p in plants])
    )
    # The upper limit of a unit is its capacity in service, at most its nominal power
    # (fleet-calibration-v2, merit-order-response-v2). Wind and solar give what the weather gives.
    cap = np.array([p.mw if p.fuel in physics.MARGINAL_COST_EUR_MWH else 0.0 for p in plants])
    battery = [i for i, p in enumerate(plants) if p.fuel == BATTERY_FUEL]
    d = _Dispatch(
        plants=plants,
        out=avail.copy(),
        head=np.maximum(cap - avail, 0.0),
        load=np.zeros(len(net.bus_ids)),
        summary=[],
        spread={},
    )
    # merit-order-response-v3: a battery does not balance the average hour; it answers the event.
    d.head[battery] = 0.0
    by_cc: dict[str, list[int]] = {}
    for i, p in enumerate(plants):
        by_cc.setdefault(p.country, []).append(i)
    # The load of each country by bus, after the cap: the place of its units with no known place.
    loads: dict[str, dict[int, float]] = {}
    short: dict[str, float] = {}
    for cc, idx in by_cc.items():
        total_avail = float(avail[idx].sum())
        typical_avail = float(typical[idx].sum())
        if max(total_avail, typical_avail) <= 0:
            continue
        live = case.live_load_mw.get(cc)
        if live is not None and live > 0:
            target = live * demand_factor
        else:
            # The modelled generation at the table availability. The weather of the forecast
            # changes the wind and solar output, not the load: the load moves only with the
            # temperature (weather-flow-v2). With no forecast, typical_avail == total_avail (v3).
            target = typical_avail * demand_factor
            if case.weather is not None:
                target = max(0.0, target + case.weather.load_change_mw.get(cc, 0.0))
        gap = target - total_avail
        if gap > 0:
            for i in d._order(cc, abroad=False):
                take = min(float(d.head[i]), gap)
                d.out[i] += take
                d.head[i] -= take
                gap -= take
            if gap > 1e-9:
                short[cc] = gap
        elif gap < 0:
            d.reduce(-gap, idx)
        loads[cc] = _allocate_capped(cc, target)
        for b, mw in loads[cc].items():
            d.load[net.idx[b]] += mw
        listed = [i for i in idx if plants[i].listed]
        running = [
            i
            for i in listed
            if plants[i].name not in lost_plants and plants[i].bus not in lost_buses
        ]
        d.summary.append(
            CountryBalance(
                country=cc,
                demand_mw=round(target),
                load_source=(
                    "live_total_from_request"
                    if live is not None and live > 0
                    else "balanced_to_modelled_generation"
                ),
                plants_running=len(running),
                plants_lost=len(listed) - len(running),
            )
        )
    d.spread = {
        i: _rest_share(p.country, loads.get(p.country, {}))
        for i, p in enumerate(plants)
        if p.bus == REST_BUS
    }
    for cc, gap in short.items():  # imports, once every country has its own dispatch
        d.supply(gap, cc)
    # merit-order-response-v3: from here on a battery can answer the event, from full, with a
    # mean output over the hours of the scenario that its stored energy can hold.
    hours = max(1.0, min(case.duration_hours, 24.0 * 365))
    for i in battery:
        d.head[i] = min(plants[i].mw, plants[i].energy_mwh / hours)
    # Lost plants: their output is replaced in merit order, first in their own country.
    lost = [i for i, p in enumerate(plants) if p.name in lost_plants or p.bus in lost_buses]
    by_lost: dict[str, float] = {}
    for i in lost:
        by_lost[plants[i].country] = by_lost.get(plants[i].country, 0.0) + float(d.out[i])
        d.out[i] = 0.0
        d.head[i] = 0.0
    gone_buses = frozenset(lost_buses) | cut_buses
    if gone_buses:
        # The units that the plant list does not name are at the load substations: the part at
        # a substation that is lost or cut off from the grid is lost with it. So the load of a
        # cut-off substation stays its whole load, with nothing taken off for these units.
        gone_at = np.array([net.idx[b] for b in gone_buses if b in net.idx], dtype=np.intp)
        for i in list(d.spread):
            gone = float(d.spread[i][gone_at].sum())
            if gone <= 0:
                continue
            cc = plants[i].country
            d.rest_lost[i] = float(d.out[i]) * gone
            by_lost[cc] = by_lost.get(cc, 0.0) + d.rest_lost[i]
            d.out[i] *= 1 - gone
            d.head[i] *= 1 - gone
            d.spread[i] = _rest_share(cc, loads.get(cc, {}), gone_buses)
    for cc, mw in by_lost.items():
        if mw > 0:
            d.supply(mw, cc)
    return d


def _islands(open_branches: set[int]) -> tuple[BoolArray, BoolArray]:
    """Mask of the branches in service and mask of the buses cut off from the main island."""
    net = network()
    n = len(net.bus_ids)
    keep: BoolArray = np.ones(net.m, dtype=np.bool_)
    if open_branches:
        keep[sorted(open_branches)] = False
    f, t = net.f[keep], net.t[keep]

    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for a, b in zip(f.tolist(), t.tolist(), strict=True):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    roots = np.array([find(i) for i in range(n)], dtype=np.intp)
    main = int(np.bincount(roots).argmax())
    islanded: BoolArray = roots != main
    return keep, islanded


def _solve(inj: FloatArray, open_branches: set[int]) -> tuple[FloatArray, BoolArray]:
    """DC load flow with some branches open. It returns the flow of each branch (MW) and the
    mask of the islanded buses. The main island is balanced at its slack."""
    net = network()
    n = len(net.bus_ids)
    keep, islanded = _islands(open_branches)
    f, t, x = net.f[keep], net.t[keep], net.x[keep]
    p: FloatArray = inj / BASE_MVA
    p[islanded] = 0.0
    p[~islanded] -= p[~islanded].mean()  # losses and rounding go to the slack
    b_mat = net.susceptance(keep)
    solve_idx = np.flatnonzero(~islanded)[1:]  # the first live bus is the slack
    theta: FloatArray = np.zeros(n)
    theta[solve_idx] = np.linalg.solve(b_mat[np.ix_(solve_idx, solve_idx)], p[solve_idx])
    flows: FloatArray = np.zeros(net.m)
    flows[keep] = (theta[f] - theta[t]) / x * BASE_MVA
    return flows, islanded


def _targets(case: FlowCase) -> tuple[set[int], set[str], set[int], dict[int, float]]:
    """A disruption as: open branch positions, lost plant names, lost bus IDs, and the remaining
    rating share of each derated branch position."""
    net = network()
    names = {p.name for p in attached_plants()}
    opened: set[int] = set()
    lost_plants: set[str] = set()
    lost_buses: set[int] = set()
    derate: dict[int, float] = {}
    if case.disruption in ("line_outage", "line_derate"):
        k = net.line_pos.get(case.line_id if case.line_id is not None else -1)
        if k is None:
            msg = "Unknown line, or the line is not part of the modelled synchronous network."
            raise ValueError(msg)
        if case.disruption == "line_outage":
            opened.add(k)
        else:
            share = min(1.0, 1.0 - case.capacity_reduction_pct / 100.0)
            if share <= 0:
                msg = "A capacity reduction of 100 % is a line outage. Use line_outage."
                raise ValueError(msg)
            derate[k] = share
    elif case.disruption == "substation_outage":
        if case.bus_id is None or case.bus_id not in net.idx:
            msg = "Unknown substation, or it is not part of the modelled synchronous network."
            raise ValueError(msg)
        site = {b for b in station_buses(case.bus_id) if b in net.idx}
        lost_buses |= site
        opened |= {k for k, br in enumerate(net.branches) if br.b0 in site or br.b1 in site}
    elif case.disruption == "plant_outage":
        if case.plant_name not in names:
            msg = "Unknown plant, or it is not attached to the modelled network."
            raise ValueError(msg)
        lost_plants.add(case.plant_name)
    elif case.disruption == "interconnector_outage":
        key = physics.interconnector_key(case.interconnector)
        if key is None:
            raise ValueError(INTERCONNECTOR_NEEDS)
        if key in physics.AC_BORDERS:
            pair = set(physics.AC_BORDERS[key][1:])
            opened |= set(_border_lines(pair))
            if not opened:
                msg = f"The grid model has no line on the {physics.AC_BORDERS[key][0]}."
                raise ValueError(msg)
    lost_plants |= {name for name in case.lost_plant_names if name in names}
    return opened, lost_plants, lost_buses, derate


INTERCONNECTOR_NEEDS = (
    "An interconnector outage needs a link or border: "
    + ", ".join([*physics.HVDC_LINKS, *physics.AC_BORDERS])
    + " (or Nemo, ALEGrO, BritNed, IFA)."
)


def _border_lines(pair: set[str]) -> list[int]:
    """Positions of the lines between the two countries."""
    net = network()
    return [
        k for k in np.flatnonzero(net.is_line).tolist() if set(net.branch_ref(k).countries) == pair
    ]


GENERATION_TRIP_NEEDS = (
    "A generation trip needs a modelled country (BE, DE, NL, FR, ...) and a MW > 0."
)


def check_targets(case: FlowCase) -> None:
    """`ValueError` when the case names an asset that the grid model does not have.

    `run` makes the same checks. This function is for a caller that must refuse a draft before
    a person sees it (POST /v1/scenario/check). An unknown name in `lost_plant_names` is also an
    error here: `run` ignores it, and the result would then not agree with the draft.
    """
    _targets(case)
    names = {p.name for p in attached_plants()}
    unknown = [name for name in case.lost_plant_names if name not in names]
    if unknown:
        msg = f"Unknown plant, or it is not attached to the modelled network: {unknown[0]}"
        raise ValueError(msg)
    if case.disruption == "generation_trip":
        cc = (case.country or "BE").upper()
        if cc not in network().country or (case.mw or 0.0) <= 0:
            raise ValueError(GENERATION_TRIP_NEEDS)


def run(case: FlowCase, top: int = 15, capture: list[FlowCapture] | None = None) -> LoadFlowResult:
    """Baseline and risk-case flows for one disruption. With `capture`, the arrays of the run
    are added to that list (`FlowCapture`); the result is the same with and without it."""
    net = network()
    hours = max(1.0, min(case.duration_hours, 24.0 * 365))
    opened, lost_plants, lost_buses, derate = _targets(case)

    d0 = _dispatch(case, set(), set())
    inj0 = d0.injections()
    f0, _ = _solve(inj0, set())
    _, cut = _islands(opened)
    cut_buses = frozenset(net.bus_ids[i] for i in np.flatnonzero(cut).tolist())
    d1 = _dispatch(case, lost_plants, lost_buses, cut_buses)
    summary = d1.summary

    trip: GenerationTrip | None = None
    trip_text = ""
    if case.disruption == "generation_trip":
        cc = (case.country or "BE").upper()
        mw = case.mw or 0.0
        share = load_allocation.shares(cc)
        if cc not in net.country or mw <= 0:
            raise ValueError(GENERATION_TRIP_NEEDS)
        # Distributed units sit where the load is: the trip follows the load shares. After the
        # frequency reserves (minutes), the country's own reserves and then its neighbours
        # replace the output in merit order.
        d1.supply(mw, cc)
        trip_at = share or {
            b: 1.0 / net.country.count(cc)
            for b, c in zip(net.bus_ids, net.country, strict=True)
            if c == cc
        }
        trip_inj: FloatArray = np.zeros(len(net.bus_ids))
        for b, w in trip_at.items():
            trip_inj[net.idx[b]] -= mw * w
        ek = physics.kinetic_energy_mws([p.fuel for p in d0.plants], d0.out)
        freq = physics.frequency(mw, ek, float(d0.load.sum()))
        trip_text = (
            f"{mw:,.0f} MW lost at once against the {FCR_REFERENCE_MW:,.0f} MW reference "
            "incident that the frequency containment reserve of Continental Europe is sized for"
        )
        trip = GenerationTrip(
            country=cc,
            mw=mw,
            fcr_reference_mw=FCR_REFERENCE_MW,
            exceeds_reference_incident=mw > FCR_REFERENCE_MW,
            reason=(
                f"{trip_text}. Modelled frequency ({physics.FREQUENCY_VERSION}): lowest point "
                f"{freq['nadir_hz']:.3f} Hz after {freq['nadir_at_s']:.0f} s, initial rate of "
                f"change {freq['rocof_hz_s']:.3f} Hz/s, system inertia "
                f"{freq['system_inertia_h_s']:.1f} s"
                + (
                    f"; below {physics.UFLS_HZ:.1f} Hz, automatic load shedding would start"
                    if freq["nadir_hz"] <= physics.UFLS_HZ
                    else ""
                )
            ),
        )
    else:
        trip_inj = np.zeros(len(net.bus_ids))

    # interconnector-outage-v1: an HVDC link stops its import at the landing substation; the
    # landing country replaces it in merit order. An AC border only opens its lines (above).
    link: InterconnectorOutage | None = None
    freq_loss, freq_cause = 0.0, ""
    if case.disruption == "interconnector_outage":
        key = physics.interconnector_key(case.interconnector) or ""
        if key in physics.HVDC_LINKS:
            name, cc, lat, lon, far_cc, flat, flon, cap = physics.HVDC_LINKS[key]
            mw = case.mw if case.mw else cap * physics.HVDC_TYPICAL_IMPORT_SHARE
            land = net.nearest_bus(lat, lon, min_kv=220)
            before = d1.imports.get(cc, 0.0)
            d1.supply(mw, cc)
            abroad = d1.imports.get(cc, 0.0) - before
            if land is not None:
                trip_inj[net.idx[land]] -= mw
            if flat is not None and flon is not None:
                # The far end is in the model: its country no longer exports, its units go down.
                far = net.nearest_bus(flat, flon, min_kv=220)
                if far is not None:
                    trip_inj[net.idx[far]] += mw
                    d1.reduce(mw, [i for i, p in enumerate(d1.plants) if p.country == far_cc])
            else:
                freq_loss, freq_cause = mw, f"loss of the import over {name}"
            link = InterconnectorOutage(
                key=key,
                name=name,
                kind="HVDC",
                countries=[cc, far_cc],
                capacity_mw=cap,
                lost_import_mw=round(mw, 1),
                import_source="request" if case.mw else physics.INTERCONNECTOR_SOURCE,
                landing_substation=net.buses[land]["name"] if land is not None else None,
                replaced_in_country_mw=round(mw - abroad, 1),
                replaced_from_abroad_mw=round(abroad, 1),
                opened_lines=0,
                frequency_event=flat is None,
            )
        else:
            name, cc, other = physics.AC_BORDERS[key]
            into = 0.0
            for k in opened:
                br = net.branches[k]
                sign = 1.0 if net.buses[br.b1]["country"] == cc else -1.0
                into += sign * float(f0[k])
            link = InterconnectorOutage(
                key=key,
                name=name,
                kind="AC",
                countries=[cc, other],
                capacity_mw=None,
                lost_import_mw=round(into, 1),
                import_source="baseline flow on the border lines of the model",
                landing_substation=None,
                replaced_in_country_mw=0.0,
                replaced_from_abroad_mw=0.0,
                opened_lines=len(opened),
                frequency_event=False,
            )
    elif trip is not None:
        freq_loss, freq_cause = trip.mw, f"generation trip in {trip.country}"
    else:
        lost_idx = [
            i for i, p in enumerate(d0.plants) if p.name in lost_plants or p.bus in lost_buses
        ]
        freq_loss = float(d0.out[lost_idx].sum()) if lost_idx else 0.0
        freq_cause = (
            "trip of " + ", ".join(sorted({d0.plants[i].name for i in lost_idx})[:3])
            if lost_idx
            else ""
        )
    frequency_result: FrequencyResult | None = None
    if freq_loss >= 1.0:
        ek = physics.kinetic_energy_mws([p.fuel for p in d0.plants], d0.out)
        model_load = float(d0.load.sum())
        fq = physics.frequency(freq_loss, ek, model_load)
        frequency_result = FrequencyResult(
            loss_mw=round(freq_loss, 1),
            cause=freq_cause,
            nadir_hz=round(fq["nadir_hz"], 4),
            nadir_at_s=fq["nadir_at_s"],
            rocof_hz_s=round(fq["rocof_hz_s"], 5),
            system_inertia_h_s=round(fq["system_inertia_h_s"], 2),
            load_shedding=fq["nadir_hz"] <= physics.UFLS_HZ,
            timeline=[
                FrequencyPoint(t_s=t, hz=hz)
                for t, hz in physics.frequency_timeline(freq_loss, ek, model_load)
            ],
        )
    # New large loads: taken at their substation, supplied in merit order by the units of their
    # country with free capacity, then by imports.
    for bus_id, mw in case.extra_loads:
        if bus_id not in net.idx or mw <= 0:
            continue
        d1.load[net.idx[bus_id]] += mw
        d1.supply(mw, net.buses[bus_id]["country"] or None)
    inj1: FloatArray = d1.injections() + trip_inj
    _, island = _islands(opened)
    cut_mw = float(-np.minimum(inj1, 0)[island].sum()) if island.any() else 0.0
    moved_mw = 0.0
    inj_cut = inj1  # before backfeed; `_backfeed` gives a new array
    if case.backfeed and cut_mw > 0:
        inj1, moved_mw = _backfeed(inj1, island, d1.load)
    f1, island = _solve(inj1, opened)

    factor = physics.WINTER_RATING_FACTOR if case.season == "winter" else 1.0
    rating0 = net.rating * factor
    rating1 = rating0.copy()
    for k, share_k in derate.items():
        rating1[k] = rating0[k] * share_k
    lines = np.flatnonzero(net.is_line)
    load0 = np.abs(f0) / rating0 * 100
    load1 = np.abs(f1) / rating1 * 100

    unserved = max(0.0, cut_mw - moved_mw)
    lost_by_cc: dict[str, float] = {}
    for i in np.flatnonzero(island).tolist():
        cc = net.country[i]
        lost_by_cc[cc] = lost_by_cc.get(cc, 0.0) + max(0.0, -float(inj1[i]))
    value_at_risk = [
        LostLoadValue(
            country=cc,
            unserved_mwh=round(mw * hours, 1),
            voll_eur_mwh=VOLL_EUR_MWH[cc][0],
            eur=round(mw * hours * VOLL_EUR_MWH[cc][0]),
            source=VOLL_EUR_MWH[cc][1],
            url=VOLL_EUR_MWH[cc][2],
        )
        for cc, mw in lost_by_cc.items()
        if cc in VOLL_EUR_MWH and mw > 0
    ]
    delta = np.abs(f1) - np.abs(f0)
    order = lines[np.argsort(-np.abs(delta[lines]))][:top].tolist()

    def row(k: int) -> LineFlow:
        return LineFlow(
            **net.branch_ref(k).model_dump(),
            coords=net.branch_coords(k),
            base_mw=round(float(f0[k]), 1),
            risk_mw=round(float(f1[k]), 1),
            delta_mw=round(float(delta[k]), 1),
            base_loading_pct=round(float(load0[k]), 1),
            risk_loading_pct=round(float(load1[k]), 1),
            out_of_service=k in opened,
        )

    over0 = {k for k in lines.tolist() if load0[k] > OVERLOAD_PCT}
    over1 = {k for k in lines.tolist() if k not in opened and load1[k] > OVERLOAD_PCT}
    # materiality-v1: a new overload must be clear of the noise of the stylised base case.
    new_over = sorted(
        (
            k
            for k in over1 - over0
            if load1[k] >= physics.NEW_OVERLOAD_MIN_PCT
            and load1[k] - load0[k] >= physics.NEW_OVERLOAD_MIN_RISE_PTS
            and abs(float(delta[k])) >= physics.NEW_OVERLOAD_MIN_DELTA_MW
        ),
        key=lambda k: -float(load1[k]),
    )
    by_cc_delta: dict[str, float] = {}
    for k in lines.tolist():
        for cc in net.branch_ref(k).countries:
            by_cc_delta[cc] = by_cc_delta.get(cc, 0.0) + abs(float(delta[k]))

    largest = [row(k) for k in order]
    headline = _headline(
        len(new_over),
        unserved,
        hours,
        [r for r, k in zip(largest[:1], order[:1], strict=True) if abs(float(delta[k])) >= 1.0],
        [row(k) for k in derate],
        moved_mw,
    )
    short = float(sum(d1.shortage.values()))
    if short >= 0.05:
        headline += (
            f" {short:,.0f} MW of load is not supplied: every unit of the model is at its "
            "nominal power."
        )
    if trip is not None:
        scale = "above" if trip.exceeds_reference_incident else "within"
        headline = f"{trip_text}: {scale} the reserve sizing. {headline}"
    if link is not None:
        headline = (
            f"{link.name} out: {abs(link.lost_import_mw):,.0f} MW of "
            + ("import lost. " if link.kind == "HVDC" else "border flow rerouted. ")
            + headline
        )

    # grid-risk-v1: redispatch by TSO for the new overloads (same MW as elia-cost-v3).
    by_tso: dict[str, list[float]] = {}
    for k in new_over:
        over = abs(float(f1[k])) - float(rating1[k])
        if over <= 0:
            continue
        br = net.branches[k]
        ba, bb = net.buses[br.b0], net.buses[br.b1]
        lat, lon = (ba["lat"] + bb["lat"]) / 2, (ba["lon"] + bb["lon"]) / 2
        tso = physics.tso_of(ba["country"] or bb["country"], lat, lon)
        acc = by_tso.setdefault(tso, [0.0, 0.0])
        acc[0] += 1
        acc[1] += over
    redispatch_by_tso = [
        TsoRedispatch(
            tso=tso,
            lines=int(n),
            mw=round(mw, 1),
            mwh=round(mw * hours, 1),
            eur=round(mw * hours * physics.REDISPATCH_EUR_MWH),
            eur_mwh=round(physics.REDISPATCH_EUR_MWH, 2),
        )
        for tso, (n, mw) in sorted(by_tso.items(), key=lambda kv: -kv[1][1])
    ]
    live = [k for k in lines.tolist() if k not in opened]
    above1 = [k for k in live if load1[k] >= physics.N1_WATCH_PCT]
    new_watch = sorted(
        (
            k
            for k in above1
            if load0[k] < physics.N1_WATCH_PCT
            and load1[k] - load0[k] >= physics.N1_WATCH_MIN_RISE_PTS
        ),
        key=lambda k: -float(load1[k]),
    )
    n1 = N1Watch(
        lines_above=len(above1),
        baseline_lines_above=sum(1 for k in lines.tolist() if load0[k] >= physics.N1_WATCH_PCT),
        new_lines=[
            N1Line(
                **net.branch_ref(k).model_dump(),
                base_loading_pct=round(float(load0[k]), 1),
                risk_loading_pct=round(float(load1[k]), 1),
            )
            for k in new_watch[:20]
        ],
    )
    unserved_range = (
        UnservedRange(
            low_mw=round(unserved, 1),
            high_mw=round(cut_mw, 1),
            low_mwh=round(unserved * hours, 1),
            high_mwh=round(cut_mw * hours, 1),
            moved_by_backfeed_mw=round(moved_mw, 1),
        )
        if cut_mw > 0
        else None
    )
    if capture is not None:
        capture.append(
            FlowCapture(
                f0=f0,
                f1=f1,
                load0=load0,
                load1=load1,
                rating1=rating1,
                island=island,
                opened=frozenset(opened),
                derate=dict(derate),
                lost_plants=frozenset(lost_plants),
                lost_buses=frozenset(lost_buses),
                new_over=tuple(new_over),
                new_watch=tuple(new_watch),
                d0=d0,
                d1=d1,
                inj_cut=inj_cut,
                inj1=inj1,
                cut_mw=cut_mw,
                moved_mw=moved_mw,
                unserved_mw=unserved,
                trip=trip,
            )
        )
    return LoadFlowResult(
        duration_hours=hours,
        conditions=case.conditions,
        weather=case.weather.source if case.weather else None,
        open_branches=[
            OpenBranch(**net.branch_ref(k).model_dump(), coords=net.branch_coords(k))
            for k in sorted(opened)
        ],
        lost_plants=sorted(lost_plants),
        lost_substations=[
            LostSubstation(
                bus_id=b,
                name=net.buses[b]["name"],
                kv=net.buses[b]["kv"],
                lat=net.buses[b]["lat"],
                lon=net.buses[b]["lon"],
            )
            for b in sorted(lost_buses)
        ],
        derated_lines=[
            DeratedLine(**net.branch_ref(k).model_dump(), remaining_rating_pct=round(share * 100))
            for k, share in derate.items()
        ],
        generation_trip=trip,
        baseline_overloaded_lines=len(over0),
        risk_overloaded_lines=len(over1),
        countries=summary,
        islanded_substations=int(island.sum()),
        unserved_mw=round(unserved, 1),
        unserved_mwh=round(unserved * hours, 1),
        value_of_lost_load=value_at_risk,
        new_overloads=[row(k) for k in new_over[:top]],
        largest_flow_changes=largest,
        flow_change_by_country_mw={
            cc: round(v) for cc, v in sorted(by_cc_delta.items(), key=lambda kv: -kv[1])
        },
        headline=headline,
        shortage_mw=round(sum(d1.shortage.values()), 1),
        baseline_shortage_mw=round(sum(d0.shortage.values()), 1),
        limitations=(
            [*FLOW_LIMITATIONS, WEATHER_FLOW_LIMITATION] if case.weather else FLOW_LIMITATIONS
        ),
        frequency=frequency_result,
        unserved_range=unserved_range,
        redispatch_by_tso=redispatch_by_tso,
        n1_watch=n1,
        interconnector_outage=link,
    )


def battery_assumptions() -> list[Assumption]:
    """The battery fleet of each country (`hydro-storage-v1`): MW, MWh and the source of each."""
    hours = battery_hours()
    out: list[Assumption] = []
    by_cc: dict[str, list[Plant]] = {}
    for p in fleet_plants():
        if p.fuel == BATTERY_FUEL:
            by_cc.setdefault(p.country, []).append(p)
    for cc, group in sorted(by_cc.items()):
        mw = sum(p.mw for p in group)
        mwh = sum(p.energy_mwh for p in group)
        parts = [
            f"{p.name} {p.mw:,.0f} MW / {p.energy_mwh:,.0f} MWh ({BATTERY_UNITS[p.id[7:]][1]})"
            for p in group
            if p.listed and p.id.startswith("entsoe-") and p.id[7:] in BATTERY_UNITS
        ]
        rest = [p for p in group if not p.listed]
        if rest and cc in hours:
            rest_mw = sum(p.mw for p in rest)
            parts.append(f"the other {rest_mw:,.0f} MW at {hours[cc][0]:.2f} h ({hours[cc][1]})")
        out.append(
            Assumption(
                name=f"batteries_{cc.lower()}",
                value=f"{mw:,.0f} MW / {mwh:,.0f} MWh",
                source=(
                    f"{HYDRO_STORAGE_VERSION}: ENTSO-E installed capacity per production type 2026 "
                    f"(B25 energy storage); " + "; ".join(parts)
                ),
            )
        )
    out.append(
        Assumption(
            name="battery_response",
            value=physics.MERIT_ORDER_VERSION,
            source=(
                "A battery gives 0 MW in the average hour. After the event it is the first unit "
                "of its country to answer, from full, with a mean output over the hours of the "
                "scenario of at most its stored energy / those hours. The load flow does not "
                "charge a battery. ENTSO-E reports no batteries for FR and NL."
            ),
        )
    )
    return out


def _backfeed(inj: FloatArray, island: BoolArray, load: FloatArray) -> tuple[FloatArray, float]:
    """`backfeed-v1`: the load cut off at an islanded bus moves through the sub-transmission
    network to live load buses of its country within BACKFEED_KM, nearest first, each up to
    BACKFEED_SHARE x its own load. It returns the new injections and the MW moved."""
    net = network()
    out = inj.copy()
    room = np.where(~island, load * physics.BACKFEED_SHARE, 0.0)
    moved = 0.0
    for i in np.flatnonzero(island & (inj < 0)).tolist():
        bi = net.buses[net.bus_ids[i]]
        cands = sorted(
            (
                (km(bi["lat"], bi["lon"], bj["lat"], bj["lon"]), j)
                for j, bj in ((j, net.buses[net.bus_ids[j]]) for j in np.flatnonzero(room > 0))
                if net.country[j] == net.country[i]
            ),
            key=lambda c: c[0],
        )
        need = -float(out[i])
        for dist, j in cands:
            if dist > physics.BACKFEED_KM or need <= 1e-9:
                break
            take = min(float(room[j]), need)
            room[j] -= take
            out[j] -= take
            out[i] += take
            need -= take
            moved += take
    return out, moved


def _headline(
    new_over: int,
    unserved: float,
    hours: float,
    top: list[LineFlow],
    derated: list[LineFlow],
    moved: float = 0.0,
) -> str:
    parts = [
        f"{d.name} would run at {d.risk_loading_pct:.0f}% of its reduced rating "
        f"(was {d.base_loading_pct:.0f}% of the full rating)"
        for d in derated
    ]
    if unserved > 0:
        parts.append(
            f"{unserved:,.0f} MW of load is cut off from the modelled grid "
            f"({unserved * hours:,.0f} MWh over {hours:g} h)"
        )
    if moved > 0:
        parts.append(
            f"{moved:,.0f} MW of the cut-off load can be fed from substations within "
            f"{physics.BACKFEED_KM:g} km through the lower-voltage network "
            f"(without it, {unserved + moved:,.0f} MW would be unserved)"
        )
    if new_over == 1:
        parts.append("1 line goes over its typical rating")
    elif new_over:
        parts.append(f"{new_over} lines go over their typical rating")
    else:
        parts.append("no modelled line goes over its typical rating")
    if top:
        t = top[0]
        parts.append(f"the largest change is {t.name} ({t.base_mw:+.0f} to {t.risk_mw:+.0f} MW)")
    text = "; ".join(parts)
    return text[:1].upper() + text[1:] + "."


def assumptions(case: FlowCase) -> list[Assumption]:
    """Each input value of a run, with its source."""
    avail, demand = _modifiers(case)
    changed = set(CONDITION_AVAILABILITY[case.conditions]) | set(case.availability_factors)
    weather_cc: dict[str, list[str]] = {}
    if case.weather is not None:
        for cc, shares in sorted(case.weather.availability.items()):
            for fuel in shares:
                weather_cc.setdefault(fuel, []).append(cc)
    grid = dataset()
    out = [
        Assumption(
            name="grid_topology",
            value=f"{grid['dataset']}, 220-380 kV",
            source=str(grid["attribution"]),
        ),
        Assumption(name="plant_list", value=PLANTS_SOURCE, source=PLANTS_SOURCE),
        Assumption(
            name="load_allocation",
            value=load_allocation.LOAD_ALLOCATION_VERSION,
            source=load_allocation.DEFINITION,
        ),
        Assumption(
            name="plant_max_distance_to_substation",
            value=PLANT_MAX_KM,
            unit="km",
            source=ILLUSTRATIVE_SCREENING_DEFAULT,
        ),
        Assumption(
            name="demand_factor",
            value=demand,
            unit="x the base load",
            source=(
                SOURCE_REQUEST
                if case.demand_factor is not None
                else f"conditions: {case.conditions}"
            ),
        ),
    ]
    for fuel, value in avail.items():
        out.append(
            Assumption(
                name=f"availability_{fuel.lower().replace(' ', '_')}",
                value=round(value, 4),
                unit="share of the installed capacity",
                source=(
                    f"conditions: {case.conditions}"
                    + (
                        ", changed by the scenario factor"
                        if fuel in case.availability_factors
                        else ""
                    )
                    if fuel in changed
                    else ILLUSTRATIVE_SCREENING_DEFAULT
                )
                + (
                    f"; the weather forecast replaces it in {', '.join(weather_cc[fuel])} "
                    f"({WEATHER_FLOW_VERSION})"
                    if fuel in weather_cc
                    else ""
                ),
            )
        )
    for kv in X_OHM_KM:
        out.append(
            Assumption(
                name=f"line_reactance_{kv}_kv",
                value=X_OHM_KM[kv],
                unit="ohm/km for each circuit",
                source=LINE_TYPE_SOURCE,
            )
        )
        out.append(
            Assumption(
                name=f"line_rating_{kv}_kv",
                value=RATING_MVA[kv],
                unit="MVA for each circuit",
                source=LINE_TYPE_SOURCE,
            )
        )
    for cc, mw in case.live_load_mw.items():
        if mw > 0:
            out.append(
                Assumption(
                    name=f"live_load_{cc.lower()}", value=mw, unit="MW", source=SOURCE_REQUEST
                )
            )
    for cc, (value, source, _url) in VOLL_EUR_MWH.items():
        out.append(
            Assumption(
                name=f"value_of_lost_load_{cc.lower()}", value=value, unit="EUR/MWh", source=source
            )
        )
    out += [
        Assumption(name="fleet_2026", value=FLEET_CALIBRATION_VERSION, source=FLEET_SOURCE),
        Assumption(name="availability", value=AVAILABILITY_VERSION, source=AVAILABILITY_SOURCE),
        Assumption(
            name="dispatch",
            value=physics.MERIT_ORDER_VERSION,
            source=physics.MERIT_ORDER_SOURCE,
        ),
        Assumption(
            name="unit_upper_limit",
            value="nominal power",
            source=(
                f"{FLEET_CALIBRATION_VERSION}, {physics.MERIT_ORDER_VERSION}: the output of a "
                "plant is never above its nominal power (the capacity of the plant list); user "
                "decision of 2026-12-10"
            ),
        ),
        Assumption(name="fleet_not_in_plant_list", value="at the load", source=REST_SOURCE),
        *battery_assumptions(),
        Assumption(
            name="load_cap_share",
            value=physics.LOAD_CAP_SHARE,
            unit="share of the summed branch ratings of a substation",
            source=f"{physics.LOAD_CAP_VERSION}; {ILLUSTRATIVE_SCREENING_DEFAULT}",
        ),
        Assumption(
            name="rating_factor",
            value=physics.WINTER_RATING_FACTOR if case.season == "winter" else 1.0,
            unit="x the typical rating",
            source=(
                f"{physics.SEASONAL_RATING_VERSION}: winter rating of overhead lines "
                "(CIGRE TB 601; ENTSO-E seasonal ratings)"
                if case.season == "winter"
                else "typical rating of the voltage level"
            ),
        ),
        Assumption(
            name="new_overload_rule",
            value=(
                f">= {physics.NEW_OVERLOAD_MIN_PCT:g} %, +{physics.NEW_OVERLOAD_MIN_RISE_PTS:g} "
                f"points, +{physics.NEW_OVERLOAD_MIN_DELTA_MW:g} MW"
            ),
            source=f"{physics.MATERIALITY_VERSION}; {ILLUSTRATIVE_SCREENING_DEFAULT}",
        ),
    ]
    if case.backfeed:
        out += [
            Assumption(
                name="backfeed_range",
                value=physics.BACKFEED_KM,
                unit="km",
                source=f"{physics.BACKFEED_VERSION}; {ILLUSTRATIVE_SCREENING_DEFAULT}",
            ),
            Assumption(
                name="backfeed_share",
                value=physics.BACKFEED_SHARE,
                unit="share of the receiving substation's own load",
                source=f"{physics.BACKFEED_VERSION}; {ILLUSTRATIVE_SCREENING_DEFAULT}",
            ),
        ]
    if case.disruption == "generation_trip":
        out += [
            Assumption(
                name="fcr_reference_incident", value=FCR_REFERENCE_MW, unit="MW", source=FCR_SOURCE
            ),
            Assumption(
                name="frequency_model",
                value=physics.FREQUENCY_VERSION,
                source=physics.FREQUENCY_SOURCE,
            ),
        ]
    return out
