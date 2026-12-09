"""Physics-informed screening on the real European transmission topology (engine ``ptdf-gridkit-v1``).

Network: the GridKit extract of the ENTSO-E map (``data/grid.json``, 220-380 kV, continental core
around Elia and 50Hertz). Method: linearised DC load flow on the largest synchronous component,
with power transfer distribution factors (PTDF) and line outage distribution factors (LODF).

What this answers reliably: *how a change moves power*. A new 300 MW load at a substation changes
the flow on every line by ``PTDF x 300``, and that physics does not depend on the unknown base
case. What it does not know: today's actual flows. Phase 1 therefore reports the *incremental*
flow each line would carry, as a share of its thermal rating, and a screening hosting capacity
under an explicit assumption about how much of each rating is still free. These are model
outputs for screening, never Elia measurements, and the UI says so.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

ENGINE = "ptdf-gridkit-v1"
DATA = Path(__file__).parent / "data" / "grid.json"

# Typical overhead-line parameters (PyPSA line types, per circuit): reactance ohm/km and thermal rating MVA.
X_OHM_KM = {220: 0.301, 300: 0.27, 380: 0.25}
RATING_MVA = {220: 490.0, 300: 1000.0, 380: 1700.0}
X_TRAFO_PU = 0.02  # 100 MVA base
BASE_MVA = 100.0

LIMITATIONS = [
    "Topology from an unofficial 2022 extract of the ENTSO-E map (220-380 kV). Elia's 150 kV and lower networks are not included.",
    "Lossless DC load flow with typical line parameters (reactance and thermal rating per voltage level); real ratings, phase shifters and HVDC set-points are not modelled.",
    "Results are the incremental flows caused by the change. Today's base-case flows are not modelled; free headroom on each line is an explicit assumption you can change.",
    "N-1 screening covers outages of the lines most affected by the change, not a full contingency analysis.",
    "Screening output of a model, not an Elia connection study or a capacity offer.",
]


@lru_cache(maxsize=1)
def dataset() -> dict:
    return json.loads(DATA.read_text())


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p = math.pi / 180
    a = 0.5 - math.cos((lat2 - lat1) * p) / 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * (1 - math.cos((lon2 - lon1) * p)) / 2
    return 12742 * math.asin(math.sqrt(a))


class Network:
    """Largest synchronous AC component, with the reduced bus susceptance matrix inverted once."""

    def __init__(self, d: dict):
        self.buses = {b["id"]: b for b in d["buses"] if not b["dc"]}
        branches = []  # (kind, id, b0, b1, x_pu, rating_mw, kv)
        for ln in d["lines"]:
            if ln["uc"] or ln["b0"] not in self.buses or ln["b1"] not in self.buses or ln["b0"] == ln["b1"]:
                continue
            kv = ln["kv"] if ln["kv"] in X_OHM_KM else 380
            x = X_OHM_KM[kv] * max(ln["km"], 0.5) / ln["circuits"] / (kv**2 / BASE_MVA)
            branches.append(("line", ln["id"], ln["b0"], ln["b1"], x, RATING_MVA[kv] * ln["circuits"], kv))
        for t in d["transformers"]:
            if t["b0"] in self.buses and t["b1"] in self.buses and t["b0"] != t["b1"]:
                branches.append(("trafo", t["id"], t["b0"], t["b1"], X_TRAFO_PU, None, None))

        # Largest connected component.
        adj: dict[int, list[int]] = {}
        for _, _, a, b, *_ in branches:
            adj.setdefault(a, []).append(b)
            adj.setdefault(b, []).append(a)
        seen: set[int] = set()
        best: set[int] = set()
        for start in adj:
            if start in seen:
                continue
            comp, stack = {start}, [start]
            while stack:
                u = stack.pop()
                for v in adj[u]:
                    if v not in comp:
                        comp.add(v)
                        stack.append(v)
            seen |= comp
            if len(comp) > len(best):
                best = comp
        self.bus_ids = sorted(best)
        self.idx = {b: i for i, b in enumerate(self.bus_ids)}
        self.branches = [br for br in branches if br[2] in best and br[3] in best]
        n, m = len(self.bus_ids), len(self.branches)

        self.f = np.array([self.idx[br[2]] for br in self.branches])
        self.t = np.array([self.idx[br[3]] for br in self.branches])
        self.x = np.array([br[4] for br in self.branches])
        self.rating = np.array([br[5] if br[5] else np.nan for br in self.branches])
        self.is_line = np.array([br[0] == "line" for br in self.branches])
        self.line_pos = {br[1]: k for k, br in enumerate(self.branches) if br[0] == "line"}

        B = np.zeros((n, n))
        bsus = 1.0 / self.x
        np.add.at(B, (self.f, self.f), bsus)
        np.add.at(B, (self.t, self.t), bsus)
        np.add.at(B, (self.f, self.t), -bsus)
        np.add.at(B, (self.t, self.f), -bsus)
        # Slack = bus 0; X maps injections (MW / BASE) to angles.
        X = np.zeros((n, n))
        X[1:, 1:] = np.linalg.inv(B[1:, 1:])
        self.X = X
        # Branch-by-bus PTDF (MW on branch per MW injected at bus, withdrawn at the slack).
        self.ptdf = (X[self.f, :] - X[self.t, :]) / self.x[:, None]
        self.country = np.array([self.buses[b].get("country") or "" for b in self.bus_ids])
        self.m = m

    # ----------------------------------------------------------------------- helpers

    def nearest_bus(self, lat: float, lon: float, min_kv: int = 0) -> int | None:
        best, best_d = None, 1e9
        for b in self.bus_ids:
            bb = self.buses[b]
            if bb["kv"] < min_kv:
                continue
            dd = _km(lat, lon, bb["lat"], bb["lon"])
            if dd < best_d:
                best, best_d = b, dd
        return best

    def transfer_ptdf(self, bus: int, balance: str) -> np.ndarray:
        """Branch flows per MW injected at ``bus`` and withdrawn according to ``balance``."""
        k = self.idx[bus]
        col = self.ptdf[:, k]
        if balance == "country":
            cc = self.country[k]
            mask = self.country == cc if cc else np.ones(len(self.bus_ids), bool)
        else:  # whole synchronous area
            mask = np.ones(len(self.bus_ids), bool)
        mask = mask.copy()
        mask[k] = False
        if not mask.any():
            return col
        return col - self.ptdf[:, mask].mean(axis=1)

    def lodf_column(self, out: int) -> np.ndarray:
        """Share of the pre-outage flow on branch ``out`` that moves to every other branch when it trips."""
        i, j = self.f[out], self.t[out]
        p = (self.ptdf[:, i] - self.ptdf[:, j])
        denom = 1.0 - p[out]
        if abs(denom) < 1e-6:  # radial branch: its outage islands part of the network
            return np.full(self.m, np.nan)
        col = p / denom
        col[out] = -1.0
        return col

    def branch_info(self, k: int) -> dict:
        kind, bid, a, b, _x, rating, kv = self.branches[k]
        ba, bb = self.buses[a], self.buses[b]
        return {"kind": kind, "id": bid, "name": f"{ba['name']} – {bb['name']}", "kv": kv, "rating_mw": rating,
                "countries": sorted({c for c in (ba.get("country"), bb.get("country")) if c}), "from_bus": a, "to_bus": b}


@lru_cache(maxsize=1)
def network() -> Network:
    return Network(dataset())


# --------------------------------------------------------------------------- scenarios


def connection_scenario(*, mw: float, bus_id: int | None = None, lat: float | None = None, lon: float | None = None, kind: str = "load",
                        balance: str = "country", free_headroom_pct: float = 30.0, top: int = 12) -> dict:
    """New load (or generation) of ``mw`` at a substation: incremental flows, N-1 screening, hosting capacity."""
    net = network()
    if bus_id is None and lat is not None and lon is not None:
        bus_id = net.nearest_bus(lat, lon, min_kv=220)
    if bus_id is None or bus_id not in net.idx:
        return {"error": "Unknown or disconnected substation. Pick a 220-380 kV substation on the map."}
    mw = float(max(1.0, min(abs(mw), 5000.0)))
    free = max(1.0, min(free_headroom_pct, 100.0)) / 100.0
    sign = -1.0 if kind == "load" else 1.0  # a load withdraws power at the bus
    tp = net.transfer_ptdf(bus_id, balance)
    dflow = sign * mw * tp
    lines = np.where(net.is_line)[0]
    share = np.abs(dflow[lines]) / net.rating[lines]

    # N-1: outages of the branches most affected by the change.
    order = lines[np.argsort(-np.abs(dflow[lines]))]
    worst_post = np.abs(dflow).copy()
    worst_cause = np.full(net.m, -1)
    for out in order[:10]:
        lodf = net.lodf_column(out)
        if np.isnan(lodf).all():
            continue
        post = np.abs(dflow + lodf * dflow[out])
        post[out] = 0.0
        better = post > worst_post
        worst_post = np.where(better, post, worst_post)
        worst_cause = np.where(better, out, worst_cause)

    # Hosting capacity: MW at which the first line uses up its assumed free headroom (N-0 and screened N-1).
    unit = np.abs(tp[lines])
    unit_n1 = worst_post[lines] / mw
    headroom = free * net.rating[lines]
    r0, r1 = _ratio(headroom, unit), _ratio(headroom, unit_n1)
    cap_n0, cap_n1 = float(r0.min()), float(r1.min())
    lim_n0, lim_n1 = lines[int(r0.argmin())], lines[int(r1.argmin())]

    rows = []
    for pos in np.argsort(-share)[:top]:
        k = lines[pos]
        info = net.branch_info(k)
        cause = int(worst_cause[k])
        rows.append({**info, "delta_mw": round(float(dflow[k]), 1), "delta_pct_of_rating": round(float(share[pos]) * 100, 1),
                     "n1_delta_mw": round(float(worst_post[k]), 1), "n1_pct_of_rating": round(float(worst_post[k] / net.rating[k]) * 100, 1),
                     "n1_outage": net.branch_info(cause)["name"] if cause >= 0 else None})
    bus = net.buses[bus_id]
    flows_geo = {int(net.branches[k][1]): round(float(dflow[k]), 1) for k in lines if abs(dflow[k]) >= max(5.0, 0.01 * mw)}
    return {
        "engine": ENGINE, "data_origin": "model",
        "inputs": {"bus_id": bus_id, "substation": bus["name"], "country": bus.get("country"), "kv": bus["kv"], "lat": bus["lat"], "lon": bus["lon"],
                   "mw": mw, "kind": kind, "balance": balance, "free_headroom_pct": round(free * 100, 1)},
        "results": {
            "hosting_capacity_n0_mw": round(cap_n0), "limiting_line_n0": net.branch_info(lim_n0)["name"],
            "hosting_capacity_n1_mw": round(cap_n1), "limiting_line_n1": net.branch_info(lim_n1)["name"],
            "lines_over_10pct": int((share > 0.10).sum()), "max_delta_pct_of_rating": round(float(share.max()) * 100, 1),
            "verdict": _verdict(mw, cap_n0, cap_n1),
        },
        "lines": rows, "line_flows": flows_geo,
        "method": "DC load flow PTDF on the GridKit 220-380 kV topology; N-1 via LODF for the 10 most affected lines.",
        "limitations": LIMITATIONS,
    }


def _ratio(headroom: np.ndarray, per_mw: np.ndarray) -> np.ndarray:
    out = np.full(per_mw.shape, np.inf)
    ok = per_mw > 1e-6
    out[ok] = headroom[ok] / per_mw[ok]
    return out


def _verdict(mw: float, n0: float, n1: float) -> dict:
    if mw <= n1:
        return {"value": "fits", "reason": f"{mw:.0f} MW stays within the assumed free headroom on every line, including the screened N-1 cases (limit about {n1:.0f} MW)."}
    if mw <= n0:
        return {"value": "n1_risk", "reason": f"Fits with all lines in service (limit about {n0:.0f} MW) but exceeds the assumed headroom in an N-1 case (limit about {n1:.0f} MW)."}
    return {"value": "exceeds", "reason": f"Exceeds the assumed free headroom even with all lines in service (limit about {n0:.0f} MW). Reinforcement or a different substation would be needed."}


def outage_scenario(line_id: int, top: int = 12) -> dict:
    """Where the flow of a tripped line goes, as a share of its pre-outage flow (LODF)."""
    net = network()
    k = net.line_pos.get(int(line_id))
    if k is None:
        return {"error": "Unknown line, or the line is not part of the modelled synchronous network."}
    lodf = net.lodf_column(k)
    info = net.branch_info(k)
    if np.isnan(lodf).all():
        return {"engine": ENGINE, "line": info, "radial": True, "note": "This line is radial in the model: tripping it disconnects the buses behind it.", "lines": [], "limitations": LIMITATIONS}
    lines = np.where(net.is_line)[0]
    lines = lines[lines != k]
    order = lines[np.argsort(-np.abs(lodf[lines]))][:top]
    rows = [{**net.branch_info(j), "share_pct": round(float(lodf[j]) * 100, 1),
             "mw_if_outaged_line_carried_half_rating": round(float(lodf[j]) * 0.5 * float(info["rating_mw"] or 0), 1)} for j in order]
    shares = {int(net.branches[j][1]): round(float(lodf[j]) * 100, 1) for j in lines if abs(lodf[j]) >= 0.02}
    return {"engine": ENGINE, "data_origin": "model", "line": info, "lines": rows, "line_shares": shares,
            "method": "Line outage distribution factors from the DC load flow.", "limitations": LIMITATIONS}


@lru_cache(maxsize=8)
def hosting_ranking(country: str | None = None, free_headroom_pct: float = 30.0, kind: str = "load", limit: int = 25) -> dict:
    """Screening hosting capacity (N-0) for every substation, by country. Fast: one PTDF pass."""
    net = network()
    free = max(1.0, min(free_headroom_pct, 100.0)) / 100.0
    lines = np.where(net.is_line)[0]
    headroom = free * net.rating[lines]
    out = []
    for b in net.bus_ids:
        bb = net.buses[b]
        if country and bb.get("country") != country:
            continue
        if bb["symbol"] == "joint":
            continue
        tp = np.abs(net.transfer_ptdf(b, "country")[lines])
        cap = _ratio(headroom, tp)
        j = int(np.argmin(cap))
        out.append({"bus_id": b, "substation": bb["name"], "name": bb["name"], "country": bb.get("country"), "kv": bb["kv"], "lat": bb["lat"], "lon": bb["lon"],
                    "hosting_capacity_n0_mw": round(float(min(cap[j], 99999))), "limiting_line": net.branch_info(lines[j])["name"]})
    out.sort(key=lambda r: -r["hosting_capacity_n0_mw"])
    return {"engine": ENGINE, "data_origin": "model", "free_headroom_pct": free * 100, "kind": kind, "substations": out[:limit], "count": len(out), "limitations": LIMITATIONS}


def station_buses(bus: int) -> set[int]:
    """All voltage levels of the substation a bus belongs to (GridKit station id), so a substation outage takes the
    whole site out, not only one voltage level."""
    net = network()
    st = net.buses.get(bus, {}).get("station")
    if st is None:
        return {bus}
    return {k for k, v in net.buses.items() if v.get("station") == st}


def islanded(lost: set[int]) -> set[int]:
    """Buses cut off from the main synchronous grid once ``lost`` buses (and their branches) are out. Buses already
    isolated in the intact model are not counted."""
    net = network()

    def small_components(out: set[int]) -> set[int]:
        adj: dict[int, set[int]] = {}
        for br in net.branches:
            a, b = br[2], br[3]
            if a in out or b in out:
                continue
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
        seen: set[int] = set()
        comps: list[set[int]] = []
        for s in net.buses:
            if s in seen or s in out:
                continue
            comp, stack = {s}, [s]
            seen.add(s)
            while stack:
                for v in adj.get(stack.pop(), ()):
                    if v not in seen:
                        seen.add(v)
                        comp.add(v)
                        stack.append(v)
            comps.append(comp)
        comps.sort(key=len, reverse=True)
        return {b for c in comps[1:] for b in c}

    return small_components(lost) - small_components(set())
