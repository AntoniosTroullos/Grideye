"""Synthetic DC power flow (engine ``dcpf-synthetic-v1``).

Network: the synthetic 10-bus / 12-line BE+DE model seeded in ``assets`` (NOT Elia
operational data). Time resolution: 96 x 15-minute synthetic profiles for one day.
Method: linearised DC load flow (lossless, flat voltage, line reactance only), the same
approximation as PyPSA's ``lpf``. When PyPSA is installed and ``GRIDEYE_USE_PYPSA=1``
the identical network can be solved with ``pypsa.Network.lpf`` (see docs/ARCHITECTURE.md).
Losses are estimated as I^2R-proportional (``loss_factor * flow^2 / capacity``) and are
indicative only. Curtailment = renewable output that exceeds what the network can
evacuate without overloading any line, approximated by scaling.
"""

from __future__ import annotations

import math

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.models import Asset

ENGINE = "dcpf-synthetic-v1"
LIMITATIONS = [
    "Synthetic network model; not Elia or 50Hertz operational data.",
    "Lossless DC approximation; losses are an indicative quadratic estimate.",
    "Synthetic 15-minute load and renewable profiles for one representative day.",
    "No N-1 security analysis, no market dispatch optimisation.",
    "BE and DE sub-networks are solved separately (no AC tie modelled).",
]

LOAD_SHARE = {"BE-COAST": 0.08, "BE-ANTW": 0.28, "BE-BRUX": 0.30, "BE-LIEGE": 0.18, "BE-HAIN": 0.16, "DE-ROST": 0.08, "DE-BERL": 0.34, "DE-LEIP": 0.22, "DE-HAMB": 0.24, "DE-MAGD": 0.12}
PEAK_LOAD = {"BE": 11000.0, "DE": 9000.0}


def _profiles():
    t = np.arange(96) / 4.0  # hours
    load = 0.72 + 0.18 * np.sin((t - 8) / 24 * 2 * np.pi) + 0.08 * np.exp(-((t - 19) ** 2) / 4)
    solar = np.clip(np.sin((t - 6) / 13 * np.pi), 0, None)
    wind = 0.55 + 0.2 * np.sin(t / 24 * 2 * np.pi + 1.3)
    return t, load, solar, wind


def _network(db: Session, org_id: int):
    assets = db.scalars(select(Asset).where(Asset.org_id == org_id)).all()
    subs = [a for a in assets if a.asset_type == "substation" and a.bus]
    lines = [a for a in assets if a.asset_type == "line"]
    gens = [a for a in assets if a.asset_type in ("wind_offshore", "wind_onshore", "solar", "gas", "nuclear", "coal", "hydro") and a.bus]
    return subs, lines, gens


def _solve(buses: list[str], lines: list[Asset], inj: dict[str, float]) -> dict[int, float]:
    idx = {b: i for i, b in enumerate(buses)}
    n = len(buses)
    B = np.zeros((n, n))
    for ln in lines:
        f, t = ln.attributes["from_bus"], ln.attributes["to_bus"]
        x = ln.attributes.get("reactance_pu", 0.01)
        i, j = idx[f], idx[t]
        B[i, i] += 1 / x
        B[j, j] += 1 / x
        B[i, j] -= 1 / x
        B[j, i] -= 1 / x
    P = np.array([inj.get(b, 0.0) for b in buses])
    P = P - P.mean()  # slack: distribute imbalance (lossless balance)
    theta = np.zeros(n)
    theta[1:] = np.linalg.solve(B[1:, 1:], P[1:])
    flows = {}
    for ln in lines:
        x = ln.attributes.get("reactance_pu", 0.01)
        flows[ln.id] = (theta[idx[ln.attributes["from_bus"]]] - theta[idx[ln.attributes["to_bus"]]]) / x
    return flows


def simulate(db: Session, org_id: int, extra: dict[str, np.ndarray] | None = None) -> dict:
    subs, lines, gens = _network(db, org_id)
    t, load, solar, wind = _profiles()
    out_lines = {ln.id: np.zeros(96) for ln in lines}
    summary = {"load_mw": np.zeros(96), "generation_mw": np.zeros(96), "losses_mw": np.zeros(96), "curtailment_mw": np.zeros(96), "atc_mw": np.zeros(96)}
    for cc in ("BE", "DE"):
        buses = [s.bus for s in subs if s.country == cc]
        cc_lines = [ln for ln in lines if ln.country == cc]
        cc_gens = [g for g in gens if g.country == cc]
        for k in range(96):
            inj = {b: -PEAK_LOAD[cc] * LOAD_SHARE[b] * load[k] for b in buses}
            ren = 0.0
            disp = 0.0
            for g in cc_gens:
                cf = {"solar": solar[k], "wind_offshore": wind[k], "wind_onshore": wind[k] * 0.8}.get(g.asset_type)
                if cf is not None:
                    out = g.capacity_mw * cf
                    ren += out
                    inj[g.bus] += out
            demand = -sum(v for v in inj.values() if v < 0)
            residual = demand - ren
            conv = [g for g in cc_gens if g.asset_type in ("gas", "nuclear", "coal", "hydro")]
            cap = sum(g.capacity_mw for g in conv) or 1
            for g in conv:
                share = max(0.0, residual) * g.capacity_mw / cap
                inj[g.bus] += share
                disp += share
            if extra:
                for b, series in extra.items():
                    if b in inj:
                        inj[b] += float(series[k])
            flows = _solve(buses, cc_lines, inj)
            loading = max((abs(flows[ln.id]) / ln.capacity_mw for ln in cc_lines), default=0)
            curtail = 0.0
            if loading > 1.0:
                curtail = ren * (1 - 1 / loading)  # indicative: scale renewables to remove overload
            for ln in cc_lines:
                out_lines[ln.id][k] = flows[ln.id]
            summary["load_mw"][k] += demand
            summary["generation_mw"][k] += ren + disp
            summary["losses_mw"][k] += sum(0.03 * flows[ln.id] ** 2 / ln.capacity_mw for ln in cc_lines)
            summary["curtailment_mw"][k] += curtail
            summary["atc_mw"][k] += sum(max(0.0, ln.capacity_mw - abs(flows[ln.id])) for ln in cc_lines) / max(1, len(cc_lines))
    return {"time_h": t.tolist(), "lines": lines, "line_flows": out_lines, "summary": summary}


def _pack(res: dict) -> dict:
    lines = res["lines"]
    line_rows = []
    for ln in lines:
        f = res["line_flows"][ln.id]
        line_rows.append({"id": ln.id, "name": ln.name, "capacity_mw": ln.capacity_mw, "max_loading_pct": round(float(np.max(np.abs(f))) / ln.capacity_mw * 100, 1),
                          "mean_flow_mw": round(float(np.mean(f)), 1), "geometry": ln.geometry})
    s = res["summary"]
    series = [{"t": round(res["time_h"][k], 2), "load_mw": round(float(s["load_mw"][k]), 1), "generation_mw": round(float(s["generation_mw"][k]), 1), "losses_mw": round(float(s["losses_mw"][k]), 1),
               "curtailment_mw": round(float(s["curtailment_mw"][k]), 1), "avg_line_headroom_mw": round(float(s["atc_mw"][k]), 1)} for k in range(96)]
    return {
        "kpis": {
            "peak_load_mw": round(float(np.max(s["load_mw"])), 0),
            "energy_generated_mwh": round(float(np.sum(s["generation_mw"]) / 4), 0),
            "losses_mwh": round(float(np.sum(s["losses_mw"]) / 4), 1),
            "curtailment_mwh": round(float(np.sum(s["curtailment_mw"]) / 4), 1),
            "max_line_loading_pct": max((r["max_loading_pct"] for r in line_rows), default=0),
            "avg_line_headroom_mw": round(float(np.mean(s["atc_mw"])), 0),
        },
        "series": series,
        "lines": sorted(line_rows, key=lambda r: -r["max_loading_pct"]),
    }


def run_baseline(db: Session, org_id: int) -> dict:
    return {"engine": ENGINE, "model": "Synthetic BE+DE 380 kV, 10 buses, 12 lines", "resolution": "15 min, 1 representative day", "limitations": LIMITATIONS, **_pack(simulate(db, org_id))}


def run_injection_scenario(db: Session, org_id: int, bus: str, added_mw: float, mode: str = "discharge") -> dict:
    t, _load, solar, _wind = _profiles()
    if mode == "charge":
        # Battery charges at midday (absorbing solar) and discharges in the evening peak.
        series = np.where((t >= 10) & (t < 15), -added_mw, np.where((t >= 17) & (t < 21), added_mw, 0.0))
    else:
        series = np.where((t >= 17) & (t < 21), added_mw, 0.0)
    base = _pack(simulate(db, org_id))
    scen = _pack(simulate(db, org_id, {bus: series}))
    delta = {k: round(scen["kpis"][k] - base["kpis"][k], 1) for k in base["kpis"]}
    changed = []
    bmap = {r["id"]: r for r in base["lines"]}
    for r in scen["lines"]:
        d = round(r["max_loading_pct"] - bmap[r["id"]]["max_loading_pct"], 1)
        if abs(d) >= 0.5:
            changed.append({"name": r["name"], "baseline_pct": bmap[r["id"]]["max_loading_pct"], "scenario_pct": r["max_loading_pct"], "delta_pct": d, "geometry": r["geometry"]})
    return {
        "engine": ENGINE, "model": "Synthetic BE+DE 380 kV, 10 buses, 12 lines", "resolution": "15 min, 1 representative day",
        "assumptions": {"bus": bus, "added_mw": added_mw, "operating_pattern": "charge 10:00-15:00, discharge 17:00-21:00" if mode == "charge" else "discharge 17:00-21:00", "round_trip_losses": "ignored"},
        "limitations": LIMITATIONS,
        "baseline_kpis": base["kpis"], "scenario_kpis": scen["kpis"], "delta_kpis": delta,
        "changed_lines": sorted(changed, key=lambda r: -abs(r["delta_pct"]))[:8],
        "series": [{"t": b["t"], "baseline_load_mw": b["load_mw"], "baseline_curtailment_mw": b["curtailment_mw"], "scenario_curtailment_mw": s["curtailment_mw"], "baseline_losses_mw": b["losses_mw"], "scenario_losses_mw": s["losses_mw"]}
                   for b, s in zip(base["series"], scen["series"])],
    }


def safe(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else x
