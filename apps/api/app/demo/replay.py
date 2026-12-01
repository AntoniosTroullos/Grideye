"""Controlled replay mode: releases the synthetic demo scenario in stages.

Stage 1  background market activity (loaded by the seed)
Stage 2  first, unverified report of the Helion / Voltaris acquisition (P0, labelled UNVERIFIED)
Stage 3  official announcement + a syndicated copy (status -> confirmed; copy is not counted)
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.models import IngestionRun, Source
from ..ingestion.pipeline import run_source

MAX_STAGE = 3


def run_replay_stage(db: Session, org_id: int, stage: int) -> list[IngestionRun]:
    sources = db.scalars(select(Source).where(Source.org_id == org_id, Source.adapter == "replay", Source.is_active.is_(True)).order_by(Source.trust_tier, Source.id)).all()
    runs = []
    for s in sources:
        runs.append(run_source(db, s, max_stage=stage))
    return runs
