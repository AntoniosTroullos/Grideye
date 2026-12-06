"""Run all scenarios and store the results in the GRIDEYE database (or a JSON file with --out).

Usage: DATABASE_URL=postgresql://... python -m grideye_sim.run [--days 7] [--out results.json] [--fixture inputs.pkl]
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import sys
import time
import traceback
from datetime import UTC, datetime, timedelta

from . import MODEL_VERSION, news
from .config import ASSUMPTIONS_NOTE, EMISSIONS_T_PER_MWH, GB_PRICE, LINKS, MARGINAL_COST, VOLL, ZONES
from .data import Inputs, fetch
from .model import build, prepare, results, solve, validation

SOURCES = [
    {"name": "Energy-Charts (Fraunhofer ISE), ENTSO-E Transparency Platform data", "use": "hourly load, wind, solar, hydro, biomass and fleet output; observed day-ahead prices"},
    {"name": "WRI Global Power Plant Database (CC BY 4.0, data to 2021)", "use": "thermal plants by zone, calibrated against observed output"},
    {"name": "GRIDEYE events (noise-filtered)", "use": "news-driven scenarios (news-rules-v1)"},
]


def _db_url() -> str | None:
    url = os.environ.get("DATABASE_URL") or os.environ.get("GRIDEYE_DATABASE_URL")
    return url.replace("postgresql+psycopg://", "postgresql://") if url else None


def recent_events(conn, days: int = 14) -> list[dict]:
    rows = conn.execute(
        "select id, title, summary, priority, status, data_origin from events where is_noise = false and superseded_by_id is null "
        "and first_published_at >= now() - %s::interval order by priority, first_published_at desc limit 400", (f"{days} days",)).fetchall()
    return [dict(zip(("id", "title", "summary", "priority", "status", "data_origin"), r, strict=True)) for r in rows]


CAL_FACTORS = (0.75, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5)


def calibrate(pr, inp: Inputs) -> dict:
    """Pick the thermal cost scale whose base-case prices best match observed day-ahead prices (lowest mean
    absolute error over the zones with prices). Fuel and CO2 prices move week to week; this keeps the
    merit order's level honest without pretending to know them. Reported with every run."""
    if not inp.prices:
        return {"factor": 1.0, "method": "none: no observed prices", "tried": []}
    tried = []
    for f in CAL_FACTORS:
        n = build(pr, [], cost_scale=f)
        solve(n)
        _, hourly = results(n, pr)
        v = validation(hourly, inp.prices)
        if v:
            tried.append({"factor": f, "mae": round(sum(x["mae_eur_mwh"] for x in v.values()) / len(v), 1)})
    best = min(tried, key=lambda x: x["mae"]) if tried else {"factor": 1.0}
    return {"factor": best["factor"], "tried": tried,
            "method": "coal, gas, oil and GB costs scaled by the factor with the lowest mean absolute error against observed day-ahead prices"}


def simulate(inp: Inputs, events: list[dict], *, calibrate_costs: bool = True) -> dict:
    pr = prepare(inp)
    cal = calibrate(pr, inp) if calibrate_costs else {"factor": 1.0, "method": "disabled", "tried": []}
    scenarios = news.STANDARD + news.scenarios_from_events(events, inp.plants)
    out, base = [], None
    for sc in scenarios:
        t0 = time.time()
        n = build(pr, sc["changes"], cost_scale=cal["factor"])
        solve(n)
        summary, hourly = results(n, pr)
        summary["solve_seconds"] = round(time.time() - t0, 1)
        if sc["key"] == "base":
            base = summary
            summary["validation"] = validation(hourly, inp.prices)
        elif base:
            summary["vs_base"] = {
                "system_cost_meur": round(summary["system_cost_meur"] - base["system_cost_meur"], 2),
                "co2_kt": round(summary["co2_kt"] - base["co2_kt"], 1), "shed_mwh": summary["shed_mwh"] - base["shed_mwh"],
                "avg_price": {z: round(v["avg_price"] - base["zones"][z]["avg_price"], 2) for z, v in summary["zones"].items() if z in base["zones"]},
            }
        out.append({**sc, "summary": summary, "hourly": hourly})
    inputs = {
        "period": [pr.snapshots[0].isoformat(), pr.snapshots[-1].isoformat()], "hours": len(pr.snapshots),
        "zones": {z: {"label": ZONES[z][0], "lat": ZONES[z][3], "lon": ZONES[z][4], "modelled": z in pr.zones} for z in ZONES},
        "links": [{"key": k, "from": a, "to": b, "capacity_mw": c, "kind": kind, "label": lbl} for k, a, b, c, kind, lbl in LINKS],
        "fleet": pr.fleet_report, "calibration": cal,
        "marginal_cost_eur_mwh": {k: round(v * (cal["factor"] if k in ("coal", "gas", "oil") else 1.0), 1) for k, v in MARGINAL_COST.items()}, "emissions_t_per_mwh": EMISSIONS_T_PER_MWH, "voll_eur_mwh": VOLL, "gb_price_eur_mwh": round(GB_PRICE * cal["factor"], 1),
        "assumptions": ASSUMPTIONS_NOTE, "notes": inp.notes, "sources": SOURCES, "news_rules": news.VERSION, "events_considered": len(events),
    }
    return {"model_version": MODEL_VERSION, "inputs": inputs, "scenarios": out, "period": (pr.snapshots[0], pr.snapshots[-1])}


def store(conn, res: dict, runner: str, run_id: int) -> None:
    for sc in res["scenarios"]:
        conn.execute(
            "insert into sim_scenarios (run_id, key, title, kind, description, trigger, changes, summary, hourly) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (run_id, sc["key"], sc["title"][:300], sc["kind"], sc["description"], json.dumps(sc.get("trigger")) if sc.get("trigger") else None,
             json.dumps(sc["changes"]), json.dumps(sc["summary"]), json.dumps(sc["hourly"])))
    conn.execute("update sim_runs set status='success', finished_at=now(), period_start=%s, period_end=%s, inputs=%s, model_version=%s where id=%s",
                 (res["period"][0].to_pydatetime(), res["period"][1].to_pydatetime(), json.dumps(res["inputs"]), res["model_version"], run_id))
    # Keep 30 days of runs.
    conn.execute("delete from sim_runs where started_at < %s", (datetime.now(UTC) - timedelta(days=30),))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--out", help="write results JSON here instead of (or as well as) the database")
    ap.add_argument("--fixture", help="pickled Inputs to use instead of fetching (offline runs and tests)")
    ap.add_argument("--runner", default=os.environ.get("GITHUB_WORKFLOW") and f"github-actions:{os.environ.get('GITHUB_RUN_ID', '')}" or "manual")
    a = ap.parse_args(argv)
    url = _db_url()
    if not url and not a.out:
        print("No DATABASE_URL (or GRIDEYE_DATABASE_URL) set and no --out file: nothing to write to.", file=sys.stderr)
        return 2
    conn = run_id = None
    if url:
        import psycopg

        conn = psycopg.connect(url, autocommit=True)
        run_id = conn.execute("insert into sim_runs (model_version, status, runner, inputs) values (%s, 'running', %s, '{}') returning id", (MODEL_VERSION, a.runner)).fetchone()[0]
    try:
        inp = pickle.load(open(a.fixture, "rb")) if a.fixture else fetch(a.days)  # noqa: SIM115 - trusted local fixture
        events = recent_events(conn) if conn else []
        res = simulate(inp, events)
        if a.out:
            with open(a.out, "w") as f:
                json.dump({**res, "period": [str(p) for p in res["period"]]}, f)
        if conn:
            with conn.transaction():
                store(conn, res, a.runner, run_id)
            from .requests import process  # queued risk scenarios ride along with the daily run

            try:
                process(conn, inp)
            except Exception:  # noqa: BLE001 - the daily run stays a success; requests keep their own status
                traceback.print_exc()
        for sc in res["scenarios"]:
            s = sc["summary"]
            print(f"{sc['key']:<40} cost {s['system_cost_meur']:>8} MEUR  BE {s['zones'].get('BE', {}).get('avg_price')}  shed {s['shed_mwh']} MWh  {s['solve_seconds']}s")
        return 0
    except Exception as e:
        traceback.print_exc()
        if conn:
            conn.execute("update sim_runs set status='failed', finished_at=now(), error=%s where id=%s", (f"{type(e).__name__}: {e}"[:2000], run_id))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
