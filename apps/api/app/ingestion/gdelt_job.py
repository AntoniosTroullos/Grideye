"""Pull every active GDELT query outside Vercel (``python -m app.ingestion.gdelt_job``).

GDELT rate-limits shared cloud IPs, and Vercel's functions get HTTP 429 on most calls, so the security queries behind the
daily threat brief stayed empty. This job runs on GitHub Actions (other IPs), keeps GDELT's one-request-per-5-seconds
rule (GdeltAdapter.MIN_GAP) and goes through the normal pipeline: dedup, evidence, places, noise score and alerts.
It first syncs the public reference sources, so a new query in seed.GDELT_SOURCES is picked up without a bootstrap call.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import select


def main(argv: list[str] | None = None) -> int:
    from ..core.db import get_sessionmaker
    from ..core.models import Organization, Source
    from ..seed.seed import sync_reference
    from .adapters import GdeltAdapter
    from .pipeline import run_source

    ap = argparse.ArgumentParser(prog="python -m app.ingestion.gdelt_job")
    ap.add_argument("--only", default="", help="comma-separated source keys (default: every active GDELT source)")
    ap.add_argument("--max-records", type=int, default=40, help="articles per query (GDELT allows up to 250; fewer keeps the run short)")
    a = ap.parse_args(argv)
    # Shared runner IPs also hit GDELT's limit: wait longer between queries and retry a refused one twice.
    GdeltAdapter.MIN_GAP, GdeltAdapter.RETRY_WAITS, GdeltAdapter.MAX_RECORDS = 10.0, (20.0, 45.0), a.max_records
    only = {k.strip() for k in a.only.split(",") if k.strip()}
    failed = total = 0
    with get_sessionmaker()() as db:
        sync_reference(db)
        db.commit()
        for org in db.scalars(select(Organization).order_by(Organization.id)).all():
            sources = db.scalars(select(Source).where(Source.org_id == org.id, Source.adapter == "gdelt", Source.is_active.is_(True)).order_by(Source.key)).all()
            for s in sources:
                if only and s.key not in only:
                    continue
                total += 1
                run = run_source(db, s)
                failed += run.status == "failed"
                print(f"{org.id} {s.key:<28} {run.status:<8} fetched {run.fetched or 0:>3}  new {run.new_documents or 0:>3}  "
                      f"events +{run.events_created or 0}/~{run.events_updated or 0}  {run.error or ''}")
    print(f"{total - failed}/{total} GDELT queries succeeded")
    return 0 if total == 0 or failed < total else 1


if __name__ == "__main__":
    sys.exit(main())
