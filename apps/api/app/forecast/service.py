"""Read the latest stored ``forecast-v1`` result (written by the GitHub Actions job). No model code runs here."""

from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..core.models import MarketIngestRun

SOURCE = "risk-forecast"


def latest(db: Session) -> dict:
    run = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == SOURCE, MarketIngestRun.status == "success")
                     .order_by(desc(MarketIngestRun.id)).limit(1)).first()
    last_try = db.scalars(select(MarketIngestRun).where(MarketIngestRun.source == SOURCE).order_by(desc(MarketIngestRun.id)).limit(1)).first()
    status = {"last_attempt_at": last_try.started_at.isoformat() if last_try else None, "last_status": last_try.status if last_try else None,
              "last_error": (last_try.error or "")[:300] if last_try and last_try.status != "success" else None}
    if run is None or not run.detail:
        return {"status": "not_run", "version": "forecast-v1", "data_origin": "model", "run": status,
                "note": "No forecast stored yet. The GitHub Actions job 'Risk forecast' builds it daily at 04:40 UTC."}
    return {"status": "ok", **run.detail[0], "run": {**status, "id": run.id, "stored_at": run.finished_at.isoformat() if run.finished_at else None}}
