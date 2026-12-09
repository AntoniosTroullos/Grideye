"""Scenario library (``scenario-library-v1``): scenarios solved in PyPSA ahead of time, so answers are instant.

Nightly pipeline (``.github/workflows/scenario-library.yml``), in three steps:

1. ``draft`` (this module, API code): build the night's list of scenario specs (scenario-spec-v2):
   * ``standard``: curated scenarios behind Elia's top 3 problem types (outage, large load, price/policy shock);
   * ``event``: Claude (or the rules, without a key) drafts scenarios from the most important recent events,
     through the engine's drafter, so the library follows the news;
   * ``sample``: a seeded design of experiments over the same parameters, so surrogate-v1 has varied training data.
   Every spec is validated and translated into zonal changes before it is queued; a bad draft is dropped, not run.
2. ``solve`` (apps/sim/grideye_sim/library.py, GitHub Actions): the latest observed week, the calibrated base case,
   and each queued scenario's changes; the difference vs the base is stored per entry.
3. ``train`` (this module): surrogate-v1 is fitted on the solved entries and its card (holdout errors) stored.

``lookup(db, spec_hash)`` returns the stored PyPSA result for a spec (badge *precomputed*). Results are model
output for the modelled week, never measurements.
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import sys
from datetime import timedelta

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.models import Event, ScenarioLibraryEntry, ScenarioLibraryRun
from . import surrogate
from .spec import spec_hash, validate_spec
from .zonal import CONDITION_CHANGES  # weather/demand conditions -> zonal changes, one source of truth

VERSION = "scenario-library-v1"
log = logging.getLogger(__name__)

SAMPLES = 160
MAX_EVENTS = 12
SEED = 20261208
BASE_INPUTS = ["entsoe_load", "entsoe_wind", "entsoe_solar", "day_ahead_prices", "wri_plants"]


# --------------------------------------------------------------------------- spec -> zonal changes


def _fallback_changes(spec) -> tuple[list[dict], str]:
    """Used until the engine's ``scenarios.zonal.to_changes`` is available. Same meaning, fewer types."""
    from ..risk import zonal as risk_zonal
    from ..risk.simulate import _plants

    p = spec.params
    ch: list[dict] = []
    if spec.type == "outage":
        ch, note = risk_zonal.to_zonal(p.model_dump() | {"duration_hours": spec.duration_hours})
    elif spec.type == "large_load":
        by: dict[str, float] = {}
        for s in p.sites:
            by[s.country] = by.get(s.country, 0.0) + s.mw * p.load_factor
        ch = [{"type": "zone_load_add", "zone": z, "mw": round(mw, 1)} for z, mw in by.items()]
        note = "Each site's MW x load factor is added to its country's demand for the modelled week."
    elif spec.type == "price_policy":
        if p.co2_eur_t is not None:
            ch.append({"type": "co2_price", "eur_t": p.co2_eur_t})
        if p.gas_price_factor is not None:
            ch.append({"type": "fuel_cost", "fuel": "gas", "factor": p.gas_price_factor})
        for z, pct in (p.demand_growth_pct or {}).items():
            ch.append({"type": "load", "factor": round(1 + pct / 100, 4), "zones": [z]})
        note = "CO2 and gas prices change marginal costs; demand growth scales each zone's load."
    elif spec.type == "winter_stress":
        names = set(p.plants_out)
        ids = [pl.id for pl in _plants() if pl.name in names]
        if ids:
            ch.append({"type": "plant_outage", "plant_ids": ids, "names": sorted(names)})
        ch += [{"type": "load", "factor": p.demand_factor}, {"type": "renewables", "groups": ["wind_onshore", "wind_offshore"], "factor": p.wind_factor}]
        note = "Plants out, demand and wind scaled in every zone for the modelled week."
    elif spec.type == "solar_surplus":
        ch = [{"type": "renewables", "groups": ["solar"], "factor": p.solar_factor}, {"type": "load", "factor": p.demand_factor}]
        if p.export_limit_factor != 1.0:
            ch += [{"type": "link_capacity", "link": k, "factor": p.export_limit_factor} for k in surrogate.BE_LINKS]
        note = "Solar scaled, demand scaled, Belgian interconnectors scaled by the export limit."
    else:
        raise ValueError(f"{spec.type} has no zonal translation in the library.")
    return ch + CONDITION_CHANGES.get(spec.conditions, []), note


def to_changes(spec) -> tuple[list[dict], str]:
    """Prefer the engine's translation (one source of truth); fall back to the library's own. The spec's weather/demand
    condition is added as zonal changes (marked ``source: conditions``) unless the engine already added them."""
    try:
        from . import zonal as engine_zonal  # workstream A
    except ImportError:
        return _fallback_changes(spec)
    changes, note = engine_zonal.to_changes(spec)
    if spec.conditions != "normal" and not any(c.get("source") == "conditions" for c in changes):
        changes = list(changes) + CONDITION_CHANGES.get(spec.conditions, [])
        note += f" Conditions '{spec.conditions.replace('_', ' ')}' applied to the whole model."
    return changes, note


def nuclear_fleet() -> dict[str, dict[str, float]]:
    from ..reference.plants import dataset

    out: dict[str, dict[str, float]] = {}
    for p in dataset()["plants"]:
        if p["fuel"] == "Nuclear" and p["country"] in ("BE", "FR"):
            out.setdefault(p["country"], {})[p["id"]] = float(p["capacity_mw"])
        elif p["country"] == "BE":
            out.setdefault("BE_other", {})[p["id"]] = float(p["capacity_mw"] or 0.0)
    return out


# --------------------------------------------------------------------------- what goes in the library


def _be_cross_border_lines() -> list[dict]:
    from ..infra.network import network

    net = network()
    out = []
    for k in range(net.m):
        if net.is_line[k]:
            i = net.branch_info(k)
            if "BE" in i["countries"] and len(set(i["countries"])) == 2 and set(i["countries"]) <= {"BE", "NL", "DE", "FR"}:
                out.append(i)
    return out


def _be_sites() -> list[dict]:
    from ..infra.network import network

    net = network()
    return [{"name": net.buses[b]["name"], "lat": net.buses[b]["lat"], "lon": net.buses[b]["lon"]} for b in net.bus_ids
            if net.buses[b].get("country") == "BE" and not net.buses[b]["name"].lower().startswith("near ") and net.buses[b]["kv"] >= 220]


BE_NUCLEAR = ["DOEL 4", "TIHANGE 3", "TIHANGE 1N"]
#: Coastal 380/150 kV substations (Zeebrugge, Gezelle, Stevin area): their outage strands part of the offshore wind.
COASTAL_BUSES = [5063, 5064, 5065, 5066, 5067, 5068, 5069, 5070, 5073, 5081]


def standard_specs() -> list[dict]:
    """Curated scenarios for the three demo problem types (and two drafts), with the durations engineers ask about."""
    lines = {i["id"]: i for i in _be_cross_border_lines()}
    nl = next((i for i in lines.values() if set(i["countries"]) == {"BE", "NL"} and i["kv"] >= 380), None)
    fr = next((i for i in lines.values() if set(i["countries"]) == {"BE", "FR"} and i["kv"] >= 380), None)
    sites = {s["name"].lower(): s for s in _be_sites()}

    def site(name, mw):
        s = next((v for k, v in sites.items() if name in k), None)
        return {"name": f"{mw:g} MW near {s['name'] if s else name.title()}", "lat": s["lat"] if s else 51.2, "lon": s["lon"] if s else 4.4, "country": "BE", "mw": mw}

    out: list[dict] = []
    for ln, label in ((nl, "Belgium-Netherlands"), (fr, "Belgium-France")):
        if ln is None:
            continue
        for hours, cond in ((72, "normal"), (72, "low_wind"), (336, "high_demand")):
            out.append({"type": "outage", "title": f"{ln['name']} ({label} {ln['kv']} kV) out {hours} h, {cond.replace('_', ' ')}", "duration_hours": hours, "conditions": cond,
                        "params": {"disruption": "line_outage", "line_id": ln["id"]}})
        out.append({"type": "outage", "title": f"{ln['name']} derated to 50% for a week", "duration_hours": 168, "conditions": "normal",
                    "params": {"disruption": "line_derate", "line_id": ln["id"], "capacity_reduction_pct": 50}})
    for mw, cond in ((3000, "normal"), (3500, "low_wind")):
        out.append({"type": "outage", "title": f"{mw / 1000:g} GW solar inverter trip in Belgium, {cond.replace('_', ' ')}", "duration_hours": 24, "conditions": cond,
                    "params": {"disruption": "generation_trip", "country": "BE", "mw": mw}})
    out.append({"type": "outage", "title": "Doel 4 unavailable for two weeks", "duration_hours": 336, "conditions": "normal", "params": {"disruption": "plant_outage", "plant_name": "DOEL 4"}})
    for n_sites, mw, where in ((1, 1000, "antwerp"), (3, 300, "brussels"), (5, 200, "ghent"), (2, 500, "liege")):
        out.append({"type": "large_load", "title": f"{n_sites} data centre{'s' if n_sites > 1 else ''} of {mw:g} MW near {where.title()}", "duration_hours": 8760, "conditions": "normal",
                    "params": {"kind": "data_centre", "sites": [site(where, mw) for _ in range(n_sites)], "load_factor": 0.9, "online_year": 2030}})
    out.append({"type": "large_load", "title": "1 GW electrolyser at Zeebrugge, low wind", "duration_hours": 8760, "conditions": "low_wind",
                "params": {"kind": "electrolyser", "sites": [site("zeebrugge", 1000)], "load_factor": 0.6, "online_year": 2030}})
    for co2, gas, title in ((130, None, "CO2 at 130 EUR/t"), (200, None, "CO2 at 200 EUR/t"), (80, 1.5, "Gas +50%"), (130, 1.5, "CO2 at 130 EUR/t and gas +50%"),
                            (60, 0.8, "Cheaper gas and CO2 (60 EUR/t, gas -20%)")):
        out.append({"type": "price_policy", "title": title, "duration_hours": 8760, "conditions": "normal",
                    "params": {"co2_eur_t": co2, "gas_price_factor": gas, "legal_stage": "in_force" if co2 <= 130 else None}})
    from ..reference import presets_2030

    growth = presets_2030.demand_growth_pct("national_trends")
    if growth:
        out.append({"type": "price_policy", "title": "2030 national-targets demand (Belgium) with CO2 at 130 EUR/t", "duration_hours": 8760, "conditions": "normal",
                    "params": {"co2_eur_t": 130, "demand_growth_pct": {z: v["pct"] for z, v in growth.items()}, "tyndp_scenario": "national_trends", "target_year": 2030}})
    out.append({"type": "winter_stress", "title": "Cold spell with Doel 4 and Tihange 3 out", "duration_hours": 168, "conditions": "normal",
                "params": {"plants_out": ["DOEL 4", "TIHANGE 3"], "demand_factor": 1.15, "wind_factor": 0.2}})
    out.append({"type": "solar_surplus", "title": "Sunny low-demand week, exports limited", "duration_hours": 168, "conditions": "normal",
                "params": {"solar_factor": 2.0, "demand_factor": 0.85, "export_limit_factor": 0.7}})
    return out


def sample_specs(n: int = SAMPLES, seed: int = SEED) -> list[dict]:
    """Seeded design of experiments for training: one to three parameters varied at a time, as engineers' questions do."""
    rnd = random.Random(seed)
    lines = _be_cross_border_lines()
    sites = _be_sites()
    conds = ["normal", "normal", "low_wind", "high_wind", "high_solar", "high_demand", "low_demand"]
    out = []
    for i in range(n):
        kind = ["outage", "large_load", "price_policy", "price_policy", "winter_stress", "solar_surplus", "outage", "large_load"][i % 8]
        cond = rnd.choice(conds)
        if kind == "outage":
            r = rnd.random()
            if r < 0.4 and lines:
                ln = rnd.choice(lines)
                params = {"disruption": "line_outage", "line_id": ln["id"]} if rnd.random() < 0.6 else \
                    {"disruption": "line_derate", "line_id": ln["id"], "capacity_reduction_pct": rnd.choice([25, 50, 75])}
            elif r < 0.65:
                params = {"disruption": "generation_trip", "country": "BE", "mw": rnd.choice([500, 1000, 1500, 2000, 3000, 3500])}
            elif r < 0.8:
                params = {"disruption": "plant_outage", "plant_name": rnd.choice(BE_NUCLEAR)}
            else:
                params = {"disruption": "substation_outage", "bus_id": rnd.choice(COASTAL_BUSES)}
            spec = {"type": "outage", "params": params}
        elif kind == "large_load":
            k = rnd.randint(1, 4)
            spec = {"type": "large_load", "params": {"kind": rnd.choice(["data_centre", "data_centre", "electrolyser", "industry"]), "load_factor": round(rnd.uniform(0.5, 0.95), 2),
                                                     "sites": [dict(rnd.choice(sites), country="BE", mw=float(rnd.choice([100, 200, 300, 500, 800, 1000, 1500]))) for _ in range(k)]}}
        elif kind == "price_policy":
            p: dict = {}
            if rnd.random() < 0.8:
                p["co2_eur_t"] = float(rnd.choice([40, 60, 75, 90, 110, 130, 160, 200, 250]))
            if rnd.random() < 0.6:
                p["gas_price_factor"] = rnd.choice([0.6, 0.8, 1.2, 1.5, 2.0, 2.5])
            if rnd.random() < 0.3:
                p["demand_growth_pct"] = {"BE": float(rnd.choice([-5, 5, 10, 20, 30]))}
            spec = {"type": "price_policy", "params": p or {"co2_eur_t": 130.0}}
        elif kind == "winter_stress":
            spec = {"type": "winter_stress", "params": {"plants_out": rnd.sample(BE_NUCLEAR, rnd.randint(0, 3)), "demand_factor": rnd.choice([1.0, 1.05, 1.1, 1.15, 1.2, 1.25]),
                                                        "wind_factor": rnd.choice([0.1, 0.2, 0.4, 0.7, 1.0])}}
            cond = "normal"
        else:
            spec = {"type": "solar_surplus", "params": {"solar_factor": rnd.choice([1.2, 1.5, 2.0, 2.5, 3.0]), "demand_factor": rnd.choice([0.75, 0.85, 0.95, 1.0]),
                                                        "export_limit_factor": rnd.choice([0.5, 0.7, 1.0, 1.0, 1.2])}}
            cond = "normal"
        spec |= {"title": f"Library sample {i + 1}: {kind.replace('_', ' ')}", "duration_hours": 168, "conditions": cond}
        out.append(spec)
    return out


#: The demo stories, typed as an engineer would. The engine's drafter turns each into specs; queuing exactly those specs
#: means the same request on demo day finds a precomputed PyPSA result (same spec hash).
DEMO_PROMPTS = [
    "Zeebrugge substation out 72 h in low wind", "Zeebrugge substation out 2 weeks",
    "3 data centres of 300 MW near Antwerp by 2028", "5 data centres of 300 MW near Antwerp by 2028",
    "CO2 at 130 EUR/t", "CO2 at 200 EUR/t", "CO2 at 200 EUR/t and gas x1.5", "Gas price +50%",
]


def demo_specs() -> list[dict]:
    try:
        from . import drafter  # workstream A
    except ImportError:
        return []
    out = []
    for text in DEMO_PROMPTS:
        try:
            out += [pr["spec"] for pr in drafter.propose(None, 0, text=text, n=3).get("proposals") or [] if pr.get("spec")]
        except Exception:  # noqa: BLE001 - a failing prompt must not stop the library
            log.exception("drafter failed for demo prompt %r", text)
    return out


def event_specs(db: Session, days: int = 14, limit: int = MAX_EVENTS) -> tuple[list[tuple[dict, int, int]], str]:
    """Specs Claude (or the rules) drafted for the most important recent events, via the engine's drafter. (spec, org_id, event_id)."""
    try:
        from . import drafter  # workstream A
    except ImportError:
        return [], "rules"
    since = utcnow() - timedelta(days=days)
    evs = db.scalars(select(Event).where(Event.is_noise.is_(False), Event.superseded_by_id.is_(None), Event.first_published_at >= since)
                     .order_by(Event.priority, desc(Event.first_published_at)).limit(limit)).all()
    out, who = [], set()
    for ev in evs:
        try:
            res = drafter.propose(db, ev.org_id, event_id=ev.id, n=3)
        except Exception:  # noqa: BLE001 - one event must not stop the night's library
            log.exception("drafter failed for event %s", ev.id)
            continue
        who.add(res.get("drafted_by", "rules"))
        for pr in res.get("proposals") or []:
            if pr.get("spec"):
                out.append((pr["spec"], ev.org_id, ev.id))
    return out, "+".join(sorted(who)) or "rules"


def draft(db: Session, *, samples: int = SAMPLES, events: bool = True, runner: str = "manual") -> ScenarioLibraryRun:
    """Step 1: queue tonight's library. Invalid or untranslatable specs are skipped with a log line."""
    ev, drafted_by = event_specs(db) if events else ([], "rules")
    run = ScenarioLibraryRun(status="queued", runner=runner[:80], drafted_by=drafted_by[:20])
    db.add(run)
    db.flush()
    seen: set[str] = set()
    items = [(s, "standard", "rules", None, None) for s in standard_specs() + demo_specs()] + [(s, "event", drafted_by.split("+")[0], o, e) for s, o, e in ev] + \
            [(s, "sample", "design", None, None) for s in sample_specs(samples)]
    for raw, origin, by, org_id, event_id in items:
        try:
            spec = validate_spec(raw)
            changes, note = to_changes(spec)
        except Exception as e:  # noqa: BLE001 - a bad draft is dropped, not run
            log.info("library: skipped %s (%s)", raw.get("title"), e)
            continue
        h = spec_hash(spec)
        if h in seen or not changes:
            continue
        seen.add(h)
        inputs = list(BASE_INPUTS)
        if spec.type == "price_policy" and getattr(spec.params, "tyndp_scenario", None):
            inputs.append("presets_2030")
        if spec.type == "large_load":
            inputs += ["natura2000", "corine"]
        db.add(ScenarioLibraryEntry(run_id=run.id, org_id=org_id, event_id=event_id, spec_hash=h, type=spec.type, title=spec.title[:300], origin=origin, drafted_by=by,
                                    spec=spec.model_dump(mode="json"), changes=changes, mapping_note=note, inputs_used=inputs, status="queued"))
    db.commit()
    return run


# --------------------------------------------------------------------------- training and reading


def latest_run(db: Session, statuses: tuple[str, ...] = ("success",)) -> ScenarioLibraryRun | None:
    return db.scalar(select(ScenarioLibraryRun).where(ScenarioLibraryRun.status.in_(statuses)).order_by(desc(ScenarioLibraryRun.id)).limit(1))


def training_rows(db: Session, run: ScenarioLibraryRun) -> list[tuple[dict, dict]]:
    avg = (run.base or {}).get("avg_load_mw") or {}
    fleet = nuclear_fleet()
    rows = []
    for e in db.scalars(select(ScenarioLibraryEntry).where(ScenarioLibraryEntry.run_id == run.id, ScenarioLibraryEntry.status == "success")):
        try:
            feats = surrogate.features_from_changes(e.changes, avg, fleet)
        except surrogate.Unsupported:
            continue
        e.features = feats
        rows.append((feats, (e.result or {}).get("targets") or {}))
    return rows


def train(db: Session, run: ScenarioLibraryRun | None = None) -> ScenarioLibraryRun:
    """Step 3: fit surrogate-v1 on the latest solved run and mark it the current library."""
    run = run or latest_run(db, ("solved",))
    if run is None:
        raise ValueError("No solved library run to train on.")
    rows = training_rows(db, run)
    model, card = surrogate.train(rows)
    run.surrogate, run.surrogate_card, run.status = model, card | {"run_id": run.id}, "success"
    db.commit()
    surrogate.clear_cache()
    return run


def duration_factor(spec: dict, changes: list[dict]) -> float:
    """Stored targets are per 168-hour week with the change applied all week. Scale energy, cost and CO2 to the scenario's
    duration, except for changes that already carry their own hours (a generation trip), which are taken as solved."""
    if any(c.get("type") == "zone_generation_loss" for c in changes or []):
        return 1.0
    return float(spec.get("duration_hours") or surrogate.WEEK_H) / surrogate.WEEK_H


def vs_base(e: ScenarioLibraryEntry) -> dict:
    """Engine-facing summary (same shape as sim_requests.result['vs_base']), scaled to the scenario duration."""
    t = (e.result or {}).get("targets") or {}
    k = duration_factor(e.spec, e.changes)
    sc = lambda v, m=1.0: None if v is None else round(float(v) * k * m, 2)  # noqa: E731
    return {"system_cost_meur": sc(t.get("system_cost_eur"), 1e-6), "co2_kt": sc(t.get("co2_t"), 1e-3), "shed_mwh": sc(t.get("unserved_mwh")),
            "curtailment_mwh": sc(t.get("curtailment_mwh")), "avg_price": {z: t.get(f"price_change_{z}") for z in surrogate.ZONES},
            "duration_factor": round(k, 4), "scaling": f"weekly result x {k:g} ({(e.spec or {}).get('duration_hours', 168):g} h / 168 h); prices are averages over the affected hours"}


def _result(e: ScenarioLibraryEntry, run: ScenarioLibraryRun) -> dict:
    return {"vs_base": vs_base(e), "badge": "precomputed", "engine": "pypsa-zonal-v1", "library_version": VERSION, "run_id": run.id, "entry_id": e.id, "title": e.title, "type": e.type,
            "spec_hash": e.spec_hash, "period": [run.period_start.isoformat() if run.period_start else None, run.period_end.isoformat() if run.period_end else None],
            "changes": e.changes, "mapping_note": e.mapping_note, "inputs_used": e.inputs_used, "result": e.result, "data_origin": "model",
            "note": "Zonal PyPSA model over the library's observed base week; differences vs the calibrated base case are model output, not measurements."}


def lookup(db: Session, spec_hash_: str) -> dict | None:
    """The stored PyPSA result for this spec hash in the current library, or None."""
    run = latest_run(db)
    if run is None:
        return None
    e = db.scalar(select(ScenarioLibraryEntry).where(ScenarioLibraryEntry.run_id == run.id, ScenarioLibraryEntry.spec_hash == spec_hash_,
                                                     ScenarioLibraryEntry.status == "success"))
    return _result(e, run) if e else None


def entries(db: Session, org_id: int, *, type_: str | None = None, origin: str | None = None, limit: int = 200) -> dict:
    run = latest_run(db)
    if run is None:
        pending = latest_run(db, ("queued", "running", "solved", "failed"))
        return {"version": VERSION, "run": _run(pending) if pending else None, "entries": [],
                "note": "No library has been solved yet. It is built nightly by GitHub Actions (scenario-library.yml)."}
    q = select(ScenarioLibraryEntry).where(ScenarioLibraryEntry.run_id == run.id, (ScenarioLibraryEntry.org_id.is_(None)) | (ScenarioLibraryEntry.org_id == org_id))
    if type_:
        q = q.where(ScenarioLibraryEntry.type == type_)
    if origin:
        q = q.where(ScenarioLibraryEntry.origin == origin)
    rows = db.scalars(q.order_by(ScenarioLibraryEntry.origin, ScenarioLibraryEntry.id).limit(limit)).all()
    return {"version": VERSION, "run": _run(run), "entries": [
        {"id": e.id, "title": e.title, "type": e.type, "origin": e.origin, "drafted_by": e.drafted_by, "event_id": e.event_id, "spec_hash": e.spec_hash, "spec": e.spec,
         "status": e.status, "headline": (e.result or {}).get("targets"), "inputs_used": e.inputs_used} for e in rows]}


def _run(r: ScenarioLibraryRun) -> dict:
    counts = {}
    return {"id": r.id, "status": r.status, "created_at": r.created_at.isoformat() if r.created_at else None, "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "drafted_by": r.drafted_by, "runner": r.runner, "period": [r.period_start.isoformat() if r.period_start else None, r.period_end.isoformat() if r.period_end else None],
            "base": {k: v for k, v in (r.base or {}).items() if k in ("avg_load_mw", "calibration", "counts")}, "error": r.error, **counts}


# --------------------------------------------------------------------------- CLI for the nightly workflow


def main(argv: list[str] | None = None) -> int:
    from ..core.db import get_sessionmaker

    ap = argparse.ArgumentParser(prog="python -m app.scenarios.library")
    ap.add_argument("step", choices=["draft", "train"])
    ap.add_argument("--samples", type=int, default=SAMPLES)
    ap.add_argument("--no-events", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    runner = f"github-actions:{os.environ['GITHUB_RUN_ID']}" if os.environ.get("GITHUB_RUN_ID") else "manual"
    from ..core.migrate import upgrade_to_head

    upgrade_to_head()  # the library tables may be newer than the last API deploy's first request
    with get_sessionmaker()() as db:
        if a.step == "draft":
            run = draft(db, samples=a.samples, events=not a.no_events, runner=runner)
            n = db.scalar(select(ScenarioLibraryEntry.id).where(ScenarioLibraryEntry.run_id == run.id).order_by(desc(ScenarioLibraryEntry.id)).limit(1))
            print(f"library run {run.id} queued (drafted by {run.drafted_by}); last entry id {n}")
        else:
            try:
                run = train(db)
            except ValueError as e:
                print(f"train: {e}", file=sys.stderr)
                return 1
            print(f"library run {run.id}: surrogate trained on {run.surrogate_card['samples']} scenarios")
            for k, h in run.surrogate_card["holdout"].items():
                print(f"  {k:<22} MAE {h['mae']:>12} {h['unit']:<8} (naive {h['naive_mae']}, skill {h['skill']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
