"""Run a scenario spec on the engines and assemble the result card (``scenario-engine-v1``).

Order of sources for each output, the first that has it wins:
1. a PyPSA run of this exact scenario (confirmed request, or the nightly library: badge ``confirmed`` / ``precomputed``);
2. the instant engines: DC load flow on the GridKit grid (``dcflow-gridkit-v1``), the surrogate trained on library runs
   (``surrogate-v1``, workstream C), and a stated merit-order rule for price shocks when no surrogate is available;
3. otherwise the output is null and the card says why.

Costs come from ``elia-cost-v2``. Every output carries its unit, definition and the engine that produced it.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..infra.network import network
from ..reference import grid_projects
from ..risk import simulate
from . import actions, costs, zonal
from . import spec as S

VERSION = "scenario-engine-v1"
#: Merit-order rule for price shocks when the surrogate is unavailable: gas sets the price in the hours that matter.
GAS_EF_T_MWH = 0.37
GAS_FUEL_EUR_MWH = 85.0 - 75.0 * GAS_EF_T_MWH  # zonal model's gas marginal cost minus its CO2 part (CO2 at 75 EUR/t)
RULE = "merit-order-rule-v1"


def _optional(module: str):
    try:
        return __import__(f"app.scenarios.{module}", fromlist=[module])
    except ImportError:
        return None


def _out(key: str, value, engine: str | None, **extra) -> dict:
    unit, definition = S.OUTPUTS[key]
    return {"value": value, "unit": unit, "definition": definition, "engine": engine if value is not None else None, **extra}


def _dc(spec: S.ScenarioSpec, db: Session | None) -> tuple[dict | None, dict]:
    """Instant DC load flow for the types it can express. Returns (result, extra info for the card)."""
    p = spec.params
    base = {"duration_hours": spec.duration_hours, "conditions": spec.conditions}
    extra: dict = {}
    if spec.type == "outage":
        return simulate.run(p.model_dump(exclude_none=True) | base, db), extra
    if spec.type == "large_load":
        net = network()
        loads, sites = [], []
        for s in p.sites:
            b = net.nearest_bus(s.lat, s.lon, min_kv=220)
            if b is None:
                continue
            mw = s.mw * p.load_factor
            loads.append({"bus_id": b, "mw": mw})
            sites.append({"name": s.name, "country": s.country, "mw": s.mw, "drawn_mw": round(mw, 1), "substation": net.buses[b]["name"], "kv": net.buses[b]["kv"],
                          "lat": s.lat, "lon": s.lon, "land": _land(s.lat, s.lon)})
        extra["sites"] = sites
        return simulate.run({"disruption": "none", "extra_loads": loads} | base, db), extra
    if spec.type == "winter_stress":
        cond = spec.conditions if spec.conditions != "normal" else "high_demand"
        return simulate.run({"disruption": "none", "lost_plant_names": p.plants_out} | base | {"conditions": cond}, db), extra
    if spec.type == "solar_surplus":
        cond = spec.conditions if spec.conditions != "normal" else "high_solar"
        return simulate.run({"disruption": "none"} | base | {"conditions": cond}, db), extra
    return None, extra


def _land(lat: float, lon: float) -> dict | None:
    land = None
    try:
        from ..reference import land  # workstream C: Natura 2000 check
    except ImportError:
        return None
    try:
        land = land.natura(lat, lon)
    except Exception as e:  # noqa: BLE001 - an outside service must not break the scenario
        return {"status": "unavailable", "reason": type(e).__name__}
    return land


def _zonal_from_pypsa(vs: dict) -> dict:
    return {"price_change_eur_mwh": vs.get("avg_price"), "curtailment_mwh": vs.get("curtailment_mwh"), "unserved_mwh": vs.get("shed_mwh"),
            "co2_t": round(vs["co2_kt"] * 1000) if vs.get("co2_kt") is not None else None, "system_cost_eur": round(vs["system_cost_meur"] * 1e6) if vs.get("system_cost_meur") is not None else None}


def _rule_estimate(spec: S.ScenarioSpec) -> dict | None:
    if spec.type != "price_policy":
        return None
    p = spec.params
    d = 0.0
    parts = []
    if p.co2_eur_t is not None:
        d += (p.co2_eur_t - 75.0) * GAS_EF_T_MWH
        parts.append(f"({p.co2_eur_t:g} - 75) EUR/t x {GAS_EF_T_MWH} t/MWh")
    if p.gas_price_factor is not None:
        d += (p.gas_price_factor - 1) * GAS_FUEL_EUR_MWH
        parts.append(f"({p.gas_price_factor:g} - 1) x {GAS_FUEL_EUR_MWH:.1f} EUR/MWh gas fuel cost")
    if not parts:
        return None
    return {"price_change_eur_mwh": {z: round(d, 1) for z in zonal.ZONES}, "formula": " + ".join(parts),
            "note": "Rule of thumb: assumes a gas plant sets the price in every hour. Real pass-through is lower when nuclear or renewables set the price."}


def run(spec: S.ScenarioSpec, db: Session | None = None, pypsa_result: dict | None = None) -> dict:
    """Result card for one spec. ``pypsa_result`` = a finished sim_requests.result for this exact spec (badge confirmed)."""
    engines: list[str] = []
    notes: list[str] = []
    dc, extra = _dc(spec, db)
    if dc is not None:
        engines.append(simulate.ENGINE)

    zonal_out, badge = None, "estimate"
    if pypsa_result and pypsa_result.get("vs_base"):
        zonal_out, badge = _zonal_from_pypsa(pypsa_result["vs_base"]), "confirmed"
        engines.append("pypsa-zonal-v1")
    lib = _optional("library")
    if zonal_out is None and lib is not None and db is not None:
        hit = lib.lookup(db, S.spec_hash(spec))
        if hit and hit.get("vs_base"):
            zonal_out, badge = _zonal_from_pypsa(hit["vs_base"]), "precomputed"
            engines.append("pypsa-zonal-v1")
    zonal_engine = "pypsa-zonal-v1" if zonal_out else None
    surrogate_info = None
    if zonal_out is None:
        sur = _optional("surrogate")
        pred = sur.predict(spec, db) if sur is not None else None
        if pred and pred.get("in_range", True) and pred.get("outputs"):
            zonal_out, zonal_engine, surrogate_info = pred["outputs"], pred.get("version", "surrogate-v1"), {"holdout_error": pred.get("holdout_error")}
            engines.append(zonal_engine)
    rule = None
    if zonal_out is None:
        rule = _rule_estimate(spec)
        if rule:
            zonal_out, zonal_engine = {"price_change_eur_mwh": rule["price_change_eur_mwh"]}, RULE
            engines.append(RULE)
            notes.append(rule["note"])
    zonal_out = zonal_out or {}

    pc = zonal_out.get("price_change_eur_mwh")
    pc_be = pc.get("BE") if isinstance(pc, dict) else pc if isinstance(pc, (int, float)) else None
    period = 8760.0 if spec.type == "price_policy" else spec.duration_hours
    cost = costs.compute(dc, period, db, connections=[s.model_dump() for s in spec.params.sites] if spec.type == "large_load" else None,
                         price_change_be=pc_be if spec.type == "price_policy" else None)
    if spec.type == "price_policy":
        notes.append("A price change lasts, so its cost for Elia is shown per year (grid-loss purchases). Redispatch at the new price is left out "
                     "until Elia's yearly redispatch volume is sourced.")
    engines.append(costs.VERSION)
    notes += cost["notes"]
    if spec.type == "project_delay":
        proj = next((x for x in grid_projects.PROJECTS if x["key"] == spec.params.project_key), None)
        notes.append(f"{proj['name'] if proj else spec.params.project_key}: the delay's cost needs the project's capacity and the PyPSA library run; "
                     "the grid model does not contain planned lines yet.")
    if spec.type == "asset_economics":
        notes.append("Asset economics reads the prices of a solved scenario through finance-v1; pick a confirmed or precomputed scenario as its base.")

    over = (dc or {}).get("impact", {}).get("new_overloads", [])
    unserved = (dc or {}).get("risk", {}).get("unserved_mwh") if dc else zonal_out.get("unserved_mwh")
    outputs = {
        "elia_cost_eur": _out("elia_cost_eur", cost["elia_cost_eur"], costs.VERSION, breakdown=cost["breakdown"], reinforcement_capex_eur=cost["reinforcement_capex_eur"],
                              period_hours=cost["period_hours"]),
        "overloaded_lines": _out("overloaded_lines", [{"name": r["name"], "kv": r["kv"], "loading_pct": r["risk_loading_pct"], "base_loading_pct": r["base_loading_pct"],
                                                      "coords": r["coords"]} for r in over] if dc is not None else None, simulate.ENGINE),
        "curtailment_mwh": _out("curtailment_mwh", zonal_out.get("curtailment_mwh"), zonal_engine),
        "price_change_eur_mwh": _out("price_change_eur_mwh", zonal_out.get("price_change_eur_mwh"), zonal_engine, formula=(rule or {}).get("formula")),
        "unserved_mwh": _out("unserved_mwh", unserved, simulate.ENGINE if dc is not None else zonal_engine),
        "co2_t": _out("co2_t", zonal_out.get("co2_t"), zonal_engine),
        "tariff_eur_mwh": _out("tariff_eur_mwh", cost["tariff_eur_mwh"], costs.VERSION),
    }
    try:
        changes, mapping = zonal.to_changes(spec)
    except zonal.NotZonal as e:
        changes, mapping = None, str(e)
    card = {
        "version": VERSION, "spec_version": S.VERSION, "type": spec.type, "title": spec.title, "spec": spec.model_dump(mode="json"), "spec_hash": S.spec_hash(spec),
        "badge": badge, "badge_text": S.BADGES[badge], "engines": list(dict.fromkeys(engines)), "headline": _headline(spec, outputs, dc),
        "outputs": outputs, "surrogate": surrogate_info, "extra": extra, "zonal": {"changes": changes, "note": mapping, "confirmable": changes is not None},
        "load_flow": {"headline": dc["impact"]["headline"], "assumptions": dc["assumptions"], "limitations": dc["limitations"]} if dc else None,
        "notes": notes, "data_origin": "model",
    }
    card["actions"] = actions.recommend(card["spec"], card, _event_context(db, spec.event_id), {"generation_trip": (dc or {}).get("generation_trip")})
    return card


def _event_context(db: Session | None, event_id: int | None) -> dict | None:
    """Evidence status and type of the triggering event (only these fields reach the action rules)."""
    if db is None or event_id is None:
        return None
    from ..core.models import Event

    ev = db.get(Event, event_id)
    return {"status": ev.status, "event_type": ev.event_type, "title": ev.title} if ev else None


def _headline(spec: S.ScenarioSpec, o: dict, dc: dict | None) -> str:
    parts = []
    lines = o["overloaded_lines"]["value"]
    if lines is not None:
        parts.append(f"{len(lines)} line{'s' if len(lines) != 1 else ''} newly overloaded")
    ec = o["elia_cost_eur"]
    period = "a year" if ec.get("period_hours") == 8760 else f"{spec.duration_hours:g} h"
    if ec["value"] is not None:
        v = ec["value"]
        parts.append(f"about EUR {v / 1e6:,.1f}m for Elia over {period}" if abs(v) >= 50_000 else "no measurable operating cost for Elia")
    capex = ec.get("reinforcement_capex_eur")
    if capex:
        parts.append(f"EUR {capex / 1e6:,.0f}m one-off grid capex")
    pc = o["price_change_eur_mwh"]["value"]
    if isinstance(pc, dict) and "BE" in pc and pc["BE"] is not None:
        parts.append(f"Belgian price {pc['BE']:+.1f} EUR/MWh")
    if o["unserved_mwh"]["value"]:
        parts.append(f"{o['unserved_mwh']['value']:,.0f} MWh unserved")
    if not parts:
        return f"{S.TYPE_LABELS[spec.type]}: no engine result yet; confirm with PyPSA."
    text = ", ".join(parts)
    return f"{spec.title}: {text}."
