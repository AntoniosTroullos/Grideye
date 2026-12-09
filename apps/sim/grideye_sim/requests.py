"""Process queued risk scenarios (``sim_requests``) with the zonal PyPSA model.

Run by .github/workflows/risk-requests.yml (on dispatch from the API, and on a schedule) and at the end of the
daily simulation. For each queued request: the latest week of inputs, the calibrated base case, and the base
case plus the request's zonal changes; the difference is stored as the confirmation of the instant load flow.
"""

from __future__ import annotations

import json
import sys
import time
import traceback

from .data import fetch
from .model import build, prepare, results, solve
from .run import _db_url, calibrate

MAX_PER_RUN = 5


def _summary(s: dict) -> dict:
    return {k: s[k] for k in ("system_cost_meur", "co2_kt", "shed_mwh", "curtailment_mwh") if k in s} | {"zones": {z: {"avg_price": v.get("avg_price")} for z, v in s.get("zones", {}).items()}}


def process(conn, inp=None) -> int:
    rows = conn.execute("select id, changes from sim_requests where status='queued' order by id limit %s", (MAX_PER_RUN,)).fetchall()
    if not rows:
        return 0
    inp = inp or fetch(7)
    pr = prepare(inp)
    cal = calibrate(pr, inp)
    n0 = build(pr, [], cost_scale=cal["factor"])
    solve(n0)
    base, _ = results(n0, pr)
    for rid, changes in rows:
        conn.execute("update sim_requests set status='running', started_at=now() where id=%s", (rid,))
        try:
            t0 = time.time()
            n1 = build(pr, changes, cost_scale=cal["factor"])
            solve(n1)
            risk, _ = results(n1, pr)
            diff = {"system_cost_meur": round(risk["system_cost_meur"] - base["system_cost_meur"], 2), "co2_kt": round(risk["co2_kt"] - base["co2_kt"], 1),
                    "shed_mwh": round(risk["shed_mwh"] - base["shed_mwh"], 1), "curtailment_mwh": round(risk["curtailment_mwh"] - base["curtailment_mwh"], 1),
                    "avg_price": {z: round(v["avg_price"] - base["zones"][z]["avg_price"], 2) for z, v in risk["zones"].items() if z in base["zones"]}}
            result = {"base": _summary(base), "risk": _summary(risk), "vs_base": diff, "solve_seconds": round(time.time() - t0, 1),
                      "period": [pr.snapshots[0].isoformat(), pr.snapshots[-1].isoformat()], "calibration_factor": cal["factor"],
                      "note": "Zonal PyPSA model over the latest observed week; differences against the calibrated base case are model output."}
            conn.execute("update sim_requests set status='success', finished_at=now(), result=%s where id=%s", (json.dumps(result), rid))
        except Exception as e:  # noqa: BLE001 - one bad request must not block the others
            traceback.print_exc()
            conn.execute("update sim_requests set status='failed', finished_at=now(), error=%s where id=%s", (f"{type(e).__name__}: {e}"[:2000], rid))
    return len(rows)


def main() -> int:
    url = _db_url()
    if not url:
        print("No DATABASE_URL (or GRIDEYE_DATABASE_URL) set.", file=sys.stderr)
        return 2
    import psycopg

    with psycopg.connect(url, autocommit=True) as conn:
        print(f"processed {process(conn)} risk scenario request(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
