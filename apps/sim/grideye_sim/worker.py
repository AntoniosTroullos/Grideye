"""Scheduler for the Docker stack (docker-compose.yml): the jobs that GitHub Actions and Vercel Cron run for the hosted deployment.

* Queued risk scenarios (``sim_requests``): checked every SIM_POLL_SECONDS (default 30), so a scenario queued in the
  Scenario lab is confirmed in minutes, not at the next daily run (risk-requests.yml).
* The daily simulation (``run.main``, which also processes queued requests): at SIM_DAILY_UTC (default 05:30, as in
  simulate.yml), and once at start when no successful run is younger than 24 hours. A failed run is retried after 3 hours.
* The daily ingestion (POST ``{GRIDEYE_API_URL}/v1/internal/ingest`` with ``CRON_SECRET``, as the Vercel cron does): at
  INGEST_DAILY_UTC (default 06:00), when both variables are set.

Usage: DATABASE_URL=postgresql://... python -m grideye_sim.worker
"""

from __future__ import annotations

import os
import sys
import time
import traceback
from datetime import UTC, datetime, timedelta

from . import requests as risk_requests
from .run import _db_url
from .run import main as run_simulation

RETRY_AFTER = timedelta(hours=3)
ERROR_PAUSE_SECONDS = 300  # after an error (database or upstream down), so a failing source is not called on every poll


def next_at(hhmm: str, now: datetime) -> datetime:
    """The next time of day ``hhmm`` (UTC) strictly after ``now``."""
    h, m = (int(x) for x in hhmm.split(":"))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return t if t > now else t + timedelta(days=1)


def log(msg: str) -> None:
    print(f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S} UTC worker: {msg}", flush=True)


def last_success(conn) -> datetime | None:
    return conn.execute("select max(finished_at) from sim_runs where status = 'success'").fetchone()[0]


def ingest() -> None:
    api, secret = os.environ.get("GRIDEYE_API_URL"), os.environ.get("CRON_SECRET")
    if not (api and secret):
        log("daily ingestion skipped: GRIDEYE_API_URL or CRON_SECRET not set")
        return
    import httpx

    r = httpx.post(f"{api.rstrip('/')}/v1/internal/ingest", headers={"Authorization": f"Bearer {secret}"}, timeout=900)
    log(f"daily ingestion: HTTP {r.status_code}")


def main() -> int:
    url = _db_url()
    if not url:
        print("No DATABASE_URL (or GRIDEYE_DATABASE_URL) set.", file=sys.stderr)
        return 2
    import psycopg

    poll = int(os.environ.get("SIM_POLL_SECONDS", "30"))
    sim_at, ingest_at = os.environ.get("SIM_DAILY_UTC", "05:30"), os.environ.get("INGEST_DAILY_UTC", "06:00")
    days = os.environ.get("SIM_DAYS", "7")
    next_sim: datetime | None = None
    next_ingest: datetime | None = None
    log(f"started: risk scenarios every {poll} s, simulation daily at {sim_at} UTC, ingestion daily at {ingest_at} UTC")
    while True:
        pause = poll
        try:
            now = datetime.now(UTC)
            if next_sim is None or next_ingest is None:  # first pass: simulate now unless a recent successful run exists
                with psycopg.connect(url, autocommit=True) as conn:
                    last = last_success(conn)
                next_sim = now if last is None or now - last > timedelta(hours=24) else next_at(sim_at, now)
                next_ingest = next_at(ingest_at, now)
            if now >= next_sim:
                log("daily simulation: start")
                code = run_simulation(["--days", days, "--runner", "docker-worker"])  # also processes queued risk scenarios
                if code == 0:
                    next_sim = next_at(sim_at, datetime.now(UTC))
                    log("daily simulation: done")
                else:
                    next_sim = datetime.now(UTC) + RETRY_AFTER
                    log(f"daily simulation failed (exit {code}); retry at {next_sim:%H:%M} UTC")
            if now >= next_ingest:
                next_ingest = next_at(ingest_at, now)
                ingest()
            with psycopg.connect(url, autocommit=True) as conn:
                if n := risk_requests.process(conn):
                    log(f"processed {n} risk scenario request(s)")
        except Exception:  # noqa: BLE001 - keep the worker alive; the next pass retries
            traceback.print_exc()
            pause = max(poll, ERROR_PAUSE_SECONDS)
        time.sleep(pause)


if __name__ == "__main__":
    raise SystemExit(main())
