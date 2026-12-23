"""Grid model for screening on a public 220-380 kV topology (`ptdf-gridkit-v1`).

Port of the reference project's `infra/network.py` (TASKS.md T5.7).

Network: the GridKit extract of the ENTSO-E map (`data/grid.json`, March 2022, CC BY 4.0), the
continental core around Elia and 50Hertz. Method: lossless DC load flow on the largest
synchronous component, with a typical reactance and thermal rating for each voltage level.

What the model answers reliably: how a change moves power. What it does not know: the actual
flows of today. The hosting capacity is therefore a screening value under a stated assumption
about the free share of each line rating. All results are model output, never Elia data.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any, Literal, TypedDict, cast

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict

GRID_MODEL_VERSION = "ptdf-gridkit-v1"
DATA_DIR = Path(__file__).parent / "data"
GRID_FILE = DATA_DIR / "grid.json"

FloatArray = NDArray[np.floating[Any]]
IndexArray = NDArray[np.intp]
BoolArray = NDArray[np.bool_]

#: Typical overhead-line values for each circuit (PyPSA line types): reactance in ohm/km and
#: thermal rating in MVA.
LINE_TYPE_SOURCE = "PyPSA standard line types (typical value for the voltage level)"
X_OHM_KM: dict[int, float] = {220: 0.301, 300: 0.27, 380: 0.25}
RATING_MVA: dict[int, float] = {220: 490.0, 300: 1000.0, 380: 1700.0}
X_TRAFO_PU = 0.02  # on the 100 MVA base
BASE_MVA = 100.0
#: Free share of each line rating that the hosting-capacity screening assumes.
FREE_HEADROOM_PCT = 30.0

LIMITATIONS = [
    "Topology from an unofficial 2022 extract of the ENTSO-E map (220-380 kV). The 150 kV grid "
    "and the lower voltage levels of Elia and 50Hertz are not in the model.",
    "Lossless DC load flow with typical line values (reactance and thermal rating for each "
    "voltage level). Real ratings, phase shifters and HVDC set-points are not modelled.",
    "Screening output of a model. It is not a connection study, a capacity offer or an "
    "operating instruction.",
]


class Bus(TypedDict):
    """One bus of `grid.json`."""

    id: int
    station: int
    kv: int
    dc: bool
    symbol: str
    uc: bool
    lon: float
    lat: float
    country: str | None
    name: str


@dataclass(frozen=True, slots=True)
class Branch:
    """One line or transformer of the synchronous model."""

    kind: Literal["line", "trafo"]
    id: int
    b0: int
    b1: int
    x: float
    rating: float | None
    kv: int | None


class BranchRef(BaseModel):
    """A line or a transformer of the grid model, as a result shows it."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["line", "trafo"]
    id: int
    name: str
    kv: int | None
    rating_mw: float | None
    countries: list[str]
    from_bus: int
    to_bus: int


class HostingRow(BaseModel):
    """Screening hosting capacity of one substation (all lines in service)."""

    model_config = ConfigDict(extra="forbid")

    bus_id: int
    name: str
    country: str | None
    kv: int
    lat: float
    lon: float
    hosting_capacity_n0_mw: int
    limiting_line: str


@lru_cache(maxsize=1)
def dataset() -> dict[str, Any]:
    """The grid file. Read once for each process."""
    return cast(dict[str, Any], json.loads(GRID_FILE.read_text(encoding="utf-8")))


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km (haversine)."""
    p = math.pi / 180
    a = (
        0.5
        - math.cos((lat2 - lat1) * p) / 2
        + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    )
    return 12742 * math.asin(math.sqrt(a))


def _largest_component(branches: list[Branch]) -> set[int]:
    adj: dict[int, list[int]] = {}
    for br in branches:
        adj.setdefault(br.b0, []).append(br.b1)
        adj.setdefault(br.b1, []).append(br.b0)
    seen: set[int] = set()
    best: set[int] = set()
    for start in adj:
        if start in seen:
            continue
        comp, stack = {start}, [start]
        while stack:
            for v in adj[stack.pop()]:
                if v not in comp:
                    comp.add(v)
                    stack.append(v)
        seen |= comp
        if len(comp) > len(best):
            best = comp
    return best


class Network:
    """Largest synchronous AC component of the grid file."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.buses: dict[int, Bus] = {
            b["id"]: b for b in cast(list[Bus], data["buses"]) if not b["dc"]
        }
        branches: list[Branch] = []
        for ln in data["lines"]:
            b0, b1 = int(ln["b0"]), int(ln["b1"])
            if ln["uc"] or b0 not in self.buses or b1 not in self.buses or b0 == b1:
                continue
            kv = int(ln["kv"]) if ln["kv"] in X_OHM_KM else 380
            circuits = int(ln["circuits"])
            x = X_OHM_KM[kv] * max(float(ln["km"]), 0.5) / circuits / (kv**2 / BASE_MVA)
            branches.append(Branch("line", int(ln["id"]), b0, b1, x, RATING_MVA[kv] * circuits, kv))
        for tr in data["transformers"]:
            b0, b1 = int(tr["b0"]), int(tr["b1"])
            if b0 in self.buses and b1 in self.buses and b0 != b1:
                branches.append(Branch("trafo", int(tr["id"]), b0, b1, X_TRAFO_PU, None, None))

        keep = _largest_component(branches)
        self.bus_ids: list[int] = sorted(keep)
        self.idx: dict[int, int] = {b: i for i, b in enumerate(self.bus_ids)}
        self.branches: list[Branch] = [br for br in branches if br.b0 in keep and br.b1 in keep]
        self.m = len(self.branches)
        self.f: IndexArray = np.array([self.idx[br.b0] for br in self.branches], dtype=np.intp)
        self.t: IndexArray = np.array([self.idx[br.b1] for br in self.branches], dtype=np.intp)
        self.x: FloatArray = np.array([br.x for br in self.branches], dtype=np.float64)
        self.rating: FloatArray = np.array(
            [br.rating if br.rating else np.nan for br in self.branches], dtype=np.float64
        )
        self.is_line: BoolArray = np.array(
            [br.kind == "line" for br in self.branches], dtype=np.bool_
        )
        self.line_pos: dict[int, int] = {
            br.id: k for k, br in enumerate(self.branches) if br.kind == "line"
        }
        self.country: list[str] = [self.buses[b]["country"] or "" for b in self.bus_ids]
        self._country_sum: dict[str, tuple[FloatArray, int]] = {}

    def susceptance(self, keep: BoolArray) -> FloatArray:
        """Bus susceptance matrix (per unit) with only the branches of `keep` in service."""
        n = len(self.bus_ids)
        f, t, bsus = self.f[keep], self.t[keep], 1.0 / self.x[keep]
        b_mat: FloatArray = np.zeros((n, n))
        np.add.at(b_mat, (f, f), bsus)
        np.add.at(b_mat, (t, t), bsus)
        np.add.at(b_mat, (f, t), -bsus)
        np.add.at(b_mat, (t, f), -bsus)
        return b_mat

    @cached_property
    def ptdf(self) -> FloatArray:
        """MW on each branch for 1 MW injected at each bus and withdrawn at the slack (bus 0)."""
        n = len(self.bus_ids)
        b_mat = self.susceptance(np.ones(self.m, dtype=np.bool_))
        x_mat: FloatArray = np.zeros((n, n))
        x_mat[1:, 1:] = np.linalg.inv(b_mat[1:, 1:])
        ptdf: FloatArray = (x_mat[self.f, :] - x_mat[self.t, :]) / self.x[:, None]
        return ptdf

    def nearest_bus(self, lat: float, lon: float, min_kv: int = 0) -> int | None:
        best, best_d = None, 1e9
        for b in self.bus_ids:
            bus = self.buses[b]
            if bus["kv"] < min_kv:
                continue
            d = km(lat, lon, bus["lat"], bus["lon"])
            if d < best_d:
                best, best_d = b, d
        return best

    def country_transfer(self, bus: int) -> FloatArray:
        """MW on each branch for 1 MW injected at `bus` and withdrawn in equal parts at the
        other buses of its country (all other buses when the country is not known)."""
        k = self.idx[bus]
        col: FloatArray = self.ptdf[:, k]
        cc = self.country[k]
        if cc not in self._country_sum:
            members = [i for i, c in enumerate(self.country) if c == cc or not cc]
            self._country_sum[cc] = (self.ptdf[:, members].sum(axis=1), len(members))
        total, count = self._country_sum[cc]
        if count <= 1:
            return col
        out: FloatArray = col - (total - col) / (count - 1)
        return out

    def branch_ref(self, k: int) -> BranchRef:
        br = self.branches[k]
        a, b = self.buses[br.b0], self.buses[br.b1]
        return BranchRef(
            kind=br.kind,
            id=br.id,
            name=f"{a['name']} - {b['name']}",
            kv=br.kv,
            rating_mw=br.rating,
            countries=sorted({c for c in (a["country"], b["country"]) if c}),
            from_bus=br.b0,
            to_bus=br.b1,
        )

    def branch_coords(self, k: int) -> list[list[float]]:
        """Straight segment between the two buses of a branch: [[lon, lat], [lon, lat]]."""
        br = self.branches[k]
        a, b = self.buses[br.b0], self.buses[br.b1]
        return [[a["lon"], a["lat"]], [b["lon"], b["lat"]]]


@lru_cache(maxsize=1)
def network() -> Network:
    """The grid model. Built once for each process, on the first request that needs it."""
    return Network(dataset())


def station_buses(bus: int) -> set[int]:
    """All voltage levels of the substation of a bus (GridKit station ID). A substation outage
    takes the whole site out, not only one voltage level."""
    net = network()
    if bus not in net.buses:
        return {bus}
    station = net.buses[bus]["station"]
    return {k for k, v in net.buses.items() if v["station"] == station}


def _ratio(headroom: FloatArray, per_mw: FloatArray) -> FloatArray:
    out: FloatArray = np.full(per_mw.shape, np.inf)
    ok = per_mw > 1e-6
    out[ok] = headroom[ok] / per_mw[ok]
    return out


@lru_cache(maxsize=16)
def hosting_ranking(
    country: str, free_headroom_pct: float = FREE_HEADROOM_PCT, limit: int = 25
) -> tuple[HostingRow, ...]:
    """Screening hosting capacity (all lines in service) of the substations of one country,
    largest first: the MW at which the first line uses its assumed free share."""
    net = network()
    free = max(1.0, min(free_headroom_pct, 100.0)) / 100.0
    lines = np.flatnonzero(net.is_line)
    headroom = free * net.rating[lines]
    rows: list[HostingRow] = []
    for b in net.bus_ids:
        bus = net.buses[b]
        if bus["country"] != country or bus["symbol"] == "joint":
            continue
        cap = _ratio(headroom, np.abs(net.country_transfer(b)[lines]))
        j = int(np.argmin(cap))
        rows.append(
            HostingRow(
                bus_id=b,
                name=bus["name"],
                country=bus["country"],
                kv=bus["kv"],
                lat=bus["lat"],
                lon=bus["lon"],
                hosting_capacity_n0_mw=round(float(min(cap[j], 99999.0))),
                limiting_line=net.branch_ref(int(lines[j])).name,
            )
        )
    rows.sort(key=lambda r: -r.hosting_capacity_n0_mw)
    return tuple(rows[:limit])
