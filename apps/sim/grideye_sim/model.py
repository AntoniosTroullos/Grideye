"""Build, solve and summarize the PyPSA zonal model for one scenario."""

from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pypsa

from .config import CO2_BASE_EUR_T, DISPATCHABLE, EMISSIONS_T_PER_MWH, GB_CAPACITY, GB_PRICE, LINKS, MARGINAL_COST, VARIABLE, VOLL, ZONES
from .data import Inputs, calibrate_fleet

logging.getLogger("pypsa").setLevel(logging.WARNING)
logging.getLogger("linopy").setLevel(logging.WARNING)
warnings.filterwarnings("ignore", category=FutureWarning, module="pypsa")


@dataclass
class Prepared:
    snapshots: pd.DatetimeIndex
    zones: list[str]
    series: dict[str, pd.DataFrame]
    fleet: dict[str, list[dict]]
    fleet_report: dict[str, dict]


def prepare(inp: Inputs) -> Prepared:
    """Align zones on common hours with load, fill short gaps and calibrate the thermal fleet."""
    zones = [z for z in ZONES if z in inp.series and "load" in inp.series[z] and inp.series[z]["load"].notna().sum() > 24]
    idx = None
    for z in zones:
        s = inp.series[z].interpolate(limit=3, limit_area="inside")
        inp.series[z] = s
        ok = s.index[s["load"].notna()]
        idx = ok if idx is None else idx.intersection(ok)
    if idx is None or len(idx) < 24:
        raise ValueError("Fewer than 24 common hours with load data across zones; cannot run.")
    fleet, report = {}, {}
    for z in zones:
        plants = [p for p in inp.plants if p["country"] == z]
        fleet[z], report[z] = calibrate_fleet(plants, inp.series[z], z)
        fleet[z] = [p for p in fleet[z] if p["fuel_model"] in DISPATCHABLE]
    naive = idx.tz_convert(None)  # PyPSA wants tz-naive snapshots; all times are UTC
    frames = {}
    for z in zones:
        f = inp.series[z].reindex(idx).fillna(0.0).clip(lower=0)
        f.index = naive
        frames[z] = f
    return Prepared(naive, zones, frames, fleet, report)


def _spread(base: float, rank: int, n: int) -> float:
    """Merit-order spread within a fuel: the largest unit is 8% cheaper than base, the smallest 8% dearer."""
    return base * (0.92 + 0.16 * (rank / (n - 1) if n > 1 else 0.5))


THERMAL = ("coal", "gas", "oil")


def build(pr: Prepared, changes: list[dict], cost_scale: float = 1.0) -> pypsa.Network:
    """cost_scale multiplies coal, gas and oil marginal costs (set by price calibration, see run.calibrate)."""
    n = pypsa.Network()
    n.set_snapshots(pr.snapshots)
    fuel_cost = {f: MARGINAL_COST[f] * (cost_scale if f in THERMAL else 1.0) for f in MARGINAL_COST}
    load_f = {z: 1.0 for z in pr.zones}
    ren_f: dict[tuple[str, str], float] = {}
    fuel_cap: dict[tuple[str, str], float] = {}
    link_f: dict[str, float] = {}
    out_plants: set[str] = set()
    gen_loss: dict[str, list[tuple[float, float]]] = {}  # zone -> [(MW, hours)] lost from the start of the period
    load_add: dict[str, float] = {}  # zone -> MW of new constant demand (large loads such as data centres)
    co2_adder: dict[str, float] = {}  # fuel -> EUR/MWh added to (or removed from) its marginal cost by a CO2 price change
    for c in changes:
        t = c["type"]
        zs = c.get("zones") or pr.zones
        if t == "fuel_cost":
            fuel_cost[c["fuel"]] *= c["factor"]
        elif t == "load":
            for z in zs:
                load_f[z] = load_f.get(z, 1.0) * c["factor"]
        elif t == "renewables":
            for z in zs:
                for g in c["groups"]:
                    ren_f[(z, g)] = ren_f.get((z, g), 1.0) * c["factor"]
        elif t == "fuel_capacity":
            fuel_cap[(c["zone"], c["fuel"])] = c["factor"]
        elif t == "link_capacity":
            link_f[c["link"]] = c["factor"]
        elif t == "plant_outage":
            out_plants |= set(c["plant_ids"])
        elif t == "zone_generation_loss":
            gen_loss.setdefault(c["zone"], []).append((float(c["mw"]), float(c.get("hours", 24))))
        elif t == "zone_load_add":
            load_add[c["zone"]] = load_add.get(c["zone"], 0.0) + float(c["mw"])
        elif t == "co2_price":
            # Marginal costs assume CO2 at CO2_BASE_EUR_T; a new price shifts each fossil fuel by (new - base) x its emission factor.
            for fuel, ef in EMISSIONS_T_PER_MWH.items():
                co2_adder[fuel] = (float(c["eur_t"]) - CO2_BASE_EUR_T) * ef
    for fuel, add in co2_adder.items():
        fuel_cost[fuel] = max(0.0, fuel_cost[fuel] + add)

    for c in ("AC", "HVDC", "shed", "external", *VARIABLE, *DISPATCHABLE):
        n.add("Carrier", c)
    for z in pr.zones:
        n.add("Bus", z, carrier="AC")
        s = pr.series[z]
        n.add("Load", f"{z} load", bus=z, p_set=s["load"] * load_f[z])
        if z in gen_loss:  # lost distributed generation = extra net demand for the stated hours
            extra = pd.Series(0.0, index=pr.snapshots)
            for mw, hours in gen_loss[z]:
                extra.iloc[: max(1, int(round(hours)))] += mw
            n.add("Load", f"{z} lost generation", bus=z, p_set=extra)
        if load_add.get(z):
            n.add("Load", f"{z} new large load", bus=z, p_set=pd.Series(load_add[z], index=pr.snapshots))
        n.add("Generator", f"{z} load shedding", bus=z, carrier="shed", p_nom=float(s["load"].max() * 2), marginal_cost=VOLL)
        for g in VARIABLE:
            if g in s and s[g].max() > 1:
                prof = s[g] * ren_f.get((z, g), 1.0)
                p_nom = float(s[g].max())
                n.add("Generator", f"{z} {g}", bus=z, carrier=g, p_nom=p_nom, p_max_pu=(prof / p_nom).clip(0, 1), marginal_cost=MARGINAL_COST.get(g, 0.0) if g in ("hydro", "biomass", "other") else 0.0)
        by_fuel: dict[str, list[dict]] = {}
        for p in pr.fleet[z]:
            by_fuel.setdefault(p["fuel_model"], []).append(p)
        for fuel, ps in by_fuel.items():
            ps = sorted(ps, key=lambda p: -p["capacity_mw"])
            f = fuel_cap.get((z, fuel), 1.0)
            for r, p in enumerate(ps):
                if p["id"] in out_plants or f <= 0:
                    continue
                n.add("Generator", f"{z} {fuel} {p['id']}", bus=z, carrier=fuel, p_nom=p["p_nom"] * f, marginal_cost=_spread(fuel_cost[fuel], r, len(ps)))
    if "GB" in ZONES and "GB" not in pr.zones:
        n.add("Bus", "GB", carrier="AC")
        gb = GB_PRICE * cost_scale  # GB is gas-marginal too: it moves with the calibrated thermal costs
        n.add("Generator", "GB market sells", bus="GB", carrier="external", p_nom=GB_CAPACITY, marginal_cost=gb)
        n.add("Generator", "GB market buys", bus="GB", carrier="external", p_nom=GB_CAPACITY, p_min_pu=-1, p_max_pu=0, marginal_cost=gb - 2)
    buses = set(n.buses.index)
    for key, a, b, cap, kind, _ in LINKS:
        if a in buses and b in buses:
            n.add("Link", key, bus0=a, bus1=b, p_nom=cap * link_f.get(key, 1.0), p_min_pu=-1, efficiency=1.0, carrier=kind, marginal_cost=0.01)
    return n


def solve(n: pypsa.Network) -> None:
    status, condition = n.optimize(solver_name="highs", solver_options={"output_flag": False, "log_to_console": False}, progress=False, include_objective_constant=False)
    if status != "ok":
        raise RuntimeError(f"Solver did not finish: {status} / {condition}")


def results(n: pypsa.Network, pr: Prepared) -> tuple[dict, dict]:
    """(summary, hourly) for storage and display. Prices are the model's marginal prices per zone."""
    price = n.buses_t.marginal_price
    gen = n.generators_t.p
    carriers = n.generators.carrier
    hourly = {"t": [ts.isoformat() + "Z" for ts in n.snapshots], "price": {}, "dispatch": {}, "flow": {}, "shed": {}, "load": {}}
    summary: dict = {"zones": {}, "links": {}}
    co2 = 0.0
    for z in pr.zones:
        cols = n.generators.index[n.generators.bus == z]
        by = gen[cols].T.groupby(carriers[cols]).sum().T
        load = n.loads_t.p_set[f"{z} load"]
        pz = price[z]
        hourly["price"][z] = [round(float(v), 1) for v in pz]
        hourly["load"][z] = [round(float(v)) for v in load]
        hourly["dispatch"][z] = {c: [round(float(v)) for v in by[c]] for c in by.columns if c != "shed" and by[c].abs().sum() > 0}
        hourly["shed"][z] = [round(float(v)) for v in by["shed"]] if "shed" in by else [0] * len(load)
        energy = by.sum()
        z_co2 = sum(float(energy.get(f, 0.0)) * ef for f, ef in EMISSIONS_T_PER_MWH.items())
        co2 += z_co2
        ren = sum(float(energy.get(g, 0.0)) for g in ("wind_onshore", "wind_offshore", "solar", "hydro", "biomass"))
        vre = [c for c in cols if carriers[c] in ("wind_onshore", "wind_offshore", "solar")]
        z_curt = float((n.generators_t.p_max_pu[vre].mul(n.generators.p_nom[vre]) - gen[vre]).clip(lower=0).sum().sum()) if vre else 0.0
        generated = float(energy.drop(labels=["shed"], errors="ignore").sum())
        summary["zones"][z] = {
            "avg_price": round(float((pz * load).sum() / load.sum()), 2), "max_price": round(float(pz.max()), 1), "min_price": round(float(pz.min()), 1),
            "load_gwh": round(float(load.sum()) / 1000, 1), "generation_gwh": round(generated / 1000, 1),
            "net_imports_gwh": round((float(load.sum()) - generated - float(energy.get("shed", 0.0))) / 1000, 1),
            "renewable_share": round(100 * ren / generated, 1) if generated else None, "shed_mwh": round(float(energy.get("shed", 0.0))),
            "co2_kt": round(z_co2 / 1000, 1), "curtailment_mwh": round(z_curt), "mix_gwh": {c: round(float(v) / 1000, 1) for c, v in energy.items() if c != "shed" and abs(v) > 0},
        }
    if len(n.links):
        p0 = n.links_t.p0
        for key in n.links.index:
            cap = float(n.links.at[key, "p_nom"])
            f = p0[key]
            hourly["flow"][key] = [round(float(v)) for v in f]
            summary["links"][key] = {"capacity_mw": cap, "avg_flow_mw": round(float(f.mean())), "congested_hours": int((f.abs() >= 0.99 * cap).sum()) if cap > 0 else len(f),
                                     "energy_gwh_forward": round(float(f.clip(lower=0).sum()) / 1000, 1), "energy_gwh_reverse": round(float(-f.clip(upper=0).sum()) / 1000, 1)}
    if "GB" in n.buses.index and "GB" not in pr.zones:
        hourly["price"]["GB"] = [round(float(v), 1) for v in price["GB"]]
    summary["system_cost_meur"] = round(float(n.objective) / 1e6, 2)
    summary["co2_kt"] = round(co2 / 1000, 1)
    summary["shed_mwh"] = sum(v["shed_mwh"] for v in summary["zones"].values())
    summary["curtailment_mwh"] = sum(v["curtailment_mwh"] for v in summary["zones"].values())
    summary["hours"] = len(n.snapshots)
    return summary, hourly


def validation(hourly: dict, observed: dict[str, pd.Series]) -> dict:
    """How far the base case's modelled prices are from the observed day-ahead prices (calibration check)."""
    out = {}
    t = pd.to_datetime(hourly["t"], utc=True)
    for z, obs in observed.items():
        if z not in hourly["price"]:
            continue
        m = pd.Series(hourly["price"][z], index=t)
        o = obs.reindex(t)
        ok = o.notna()
        if ok.sum() < 24:
            continue
        mae = float((m[ok] - o[ok]).abs().mean())
        corr = float(np.corrcoef(m[ok], o[ok])[0, 1]) if m[ok].std() > 0 and o[ok].std() > 0 else None
        out[z] = {"mae_eur_mwh": round(mae, 1), "correlation": round(corr, 2) if corr is not None else None, "observed_avg": round(float(o[ok].mean()), 1),
                  "model_avg": round(float(m[ok].mean()), 1), "hours": int(ok.sum()), "observed": [None if pd.isna(v) else round(float(v), 1) for v in o]}
    return out
