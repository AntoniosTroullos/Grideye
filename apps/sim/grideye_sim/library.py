"""Solve the queued scenario library (step 2 of the nightly library, see apps/api/app/scenarios/library.py).

Reads the latest queued ``scenario_library_runs`` row, solves the calibrated base case on the latest observed week,
then every queued entry's zonal changes, and stores per entry the differences vs the base (``targets``, normalised to
a 168-hour week) plus a short summary. Entries left when the time budget runs out stay queued and are marked skipped.

Usage: GRIDEYE_DATABASE_URL=... python -m grideye_sim.library [--budget-min 45] [--fixture inputs.pkl]
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import sys
import time
import traceback

from . import MODEL_VERSION
from .data import fetch
from .model import build, prepare, results, solve
from .run import _db_url, calibrate

WEEK_H = 168.0
ZONES = ("BE", "NL", "DE", "FR")


def targets(base: dict, risk: dict, hours: int) -> dict:
    """Differences vs the base case: prices per zone (EUR/MWh) and energy/cost/CO2 normalised to a 168-hour week."""
    k = WEEK_H / max(hours, 1)
    t = {f"price_change_{z}": round(risk["zones"][z]["avg_price"] - base["zones"][z]["avg_price"], 3) if z in risk["zones"] and z in base["zones"] else None for z in ZONES}
    t["curtailment_mwh"] = round((risk.get("curtailment_mwh", 0) - base.get("curtailment_mwh", 0)) * k, 1)
    t["unserved_mwh"] = round((risk["shed_mwh"] - base["shed_mwh"]) * k, 1)
    t["co2_t"] = round((risk["co2_kt"] - base["co2_kt"]) * 1000 * k, 1)
    t["system_cost_eur"] = round((risk["system_cost_meur"] - base["system_cost_meur"]) * 1e6 * k)
    return t


def _brief(s: dict) -> dict:
    return {"system_cost_meur": s["system_cost_meur"], "co2_kt": s["co2_kt"], "shed_mwh": s["shed_mwh"], "curtailment_mwh": s.get("curtailment_mwh"),
            "zones": {z: {"avg_price": v["avg_price"], "curtailment_mwh": v.get("curtailment_mwh"), "shed_mwh": v["shed_mwh"]} for z, v in s["zones"].items()},
            "links": {k: {"congested_hours": v["congested_hours"], "avg_flow_mw": v["avg_flow_mw"]} for k, v in s.get("links", {}).items()}}


def solve_entries(pr, cal_factor: float, rows: list[tuple[int, list]], *, deadline: float, on_result) -> tuple[int, dict]:
    """Solve each (entry id, changes); on_result(id, status, result | None, error | None). Returns how many were attempted."""
    n0 = build(pr, [], cost_scale=cal_factor)
    solve(n0)
    base, _ = results(n0, pr)
    done = 0
    for eid, changes in rows:
        if time.time() > deadline:
            break
        done += 1
        try:
            t0 = time.time()
            n1 = build(pr, changes, cost_scale=cal_factor)
            solve(n1)
            risk, _ = results(n1, pr)
            on_result(eid, "success", {"targets": targets(base, risk, len(pr.snapshots)), "risk": _brief(risk), "hours": len(pr.snapshots),
                                       "solve_seconds": round(time.time() - t0, 2), "model_version": MODEL_VERSION}, None)
        except Exception as e:  # noqa: BLE001 - one bad scenario must not stop the library
            traceback.print_exc()
            on_result(eid, "failed", None, f"{type(e).__name__}: {e}"[:2000])
    return done, base


def process(conn, inp=None, budget_min: float = 45.0) -> int:
    row = conn.execute("select id from scenario_library_runs where status='queued' order by id desc limit 1").fetchone()
    if not row:
        print("no queued library run")
        return 0
    run_id = row[0]
    conn.execute("update scenario_library_runs set status='running', started_at=now() where id=%s", (run_id,))
    try:
        inp = inp or fetch(7)
        pr = prepare(inp)
        cal = calibrate(pr, inp)
        rows = conn.execute("select id, changes from scenario_library where run_id=%s and status='queued' order by (origin='sample'), id", (run_id,)).fetchall()

        def save(eid, status, result, error):
            conn.execute("update scenario_library set status=%s, result=%s, error=%s where id=%s", (status, json.dumps(result or {}), error, eid))

        done, base = solve_entries(pr, cal["factor"], rows, deadline=time.time() + budget_min * 60, on_result=save)
        conn.execute("update scenario_library set status='skipped', error='time budget reached' where run_id=%s and status='queued'", (run_id,))
        avg = {z: round(float(pr.series[z]["load"].mean()), 1) for z in pr.zones}
        meta = {"summary": _brief(base), "avg_load_mw": avg, "calibration": cal, "hours": len(pr.snapshots), "model_version": MODEL_VERSION,
                "counts": {"attempted": done, "queued": len(rows)}}
        conn.execute("update scenario_library_runs set status='solved', finished_at=now(), period_start=%s, period_end=%s, base=%s where id=%s",
                     (pr.snapshots[0].to_pydatetime(), pr.snapshots[-1].to_pydatetime(), json.dumps(meta), run_id))
        print(f"library run {run_id}: solved {done} of {len(rows)} scenarios")
        return done
    except Exception as e:
        traceback.print_exc()
        conn.execute("update scenario_library_runs set status='failed', finished_at=now(), error=%s where id=%s", (f"{type(e).__name__}: {e}"[:2000], run_id))
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget-min", type=float, default=float(os.environ.get("LIBRARY_BUDGET_MIN", "45")))
    ap.add_argument("--fixture", help="pickled Inputs to use instead of fetching")
    a = ap.parse_args(argv)
    url = _db_url()
    if not url:
        print("No DATABASE_URL (or GRIDEYE_DATABASE_URL) set.", file=sys.stderr)
        return 2
    import psycopg

    inp = pickle.load(open(a.fixture, "rb")) if a.fixture else None  # noqa: SIM115 - trusted local fixture
    with psycopg.connect(url, autocommit=True) as conn:
        process(conn, inp, a.budget_min)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
