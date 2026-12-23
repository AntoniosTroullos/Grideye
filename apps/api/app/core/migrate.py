"""Bring the database schema to the code's Alembic head, once per process.

Deploys are git-driven, so new code can reach production before anyone runs a migration; every query that
touches a new column would then fail. The API therefore checks the schema on its first request and upgrades
it if needed, under a Postgres advisory lock so concurrent cold starts cannot migrate twice.

A Vercel preview never migrates: it can share the production database, and the production code cannot start on a
schema revision that it does not know.
"""

from __future__ import annotations

import logging
import os
import threading

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text

from .db import get_engine

log = logging.getLogger(__name__)
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_LOCK_ID = 7_340_001
_done = False
_guard = threading.Lock()


def alembic_config() -> Config:
    cfg = Config(os.path.join(_ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(_ROOT, "migrations"))
    return cfg


def upgrade_to_head() -> bool:
    """Upgrade if the database is behind. Returns True when a migration ran."""
    cfg = alembic_config()
    head = ScriptDirectory.from_config(cfg).get_current_head()
    engine = get_engine()
    with engine.connect() as conn:
        if MigrationContext.configure(conn).get_current_revision() == head:
            return False
        conn.execute(text("select pg_advisory_lock(:k)"), {"k": _LOCK_ID})
        try:
            if MigrationContext.configure(conn).get_current_revision() == head:
                return False
            log.warning("Database schema behind code; upgrading to %s", head)
            command.upgrade(cfg, "head")
            return True
        finally:
            conn.execute(text("select pg_advisory_unlock(:k)"), {"k": _LOCK_ID})
            conn.commit()


def ensure_schema_once() -> None:
    global _done
    if _done:
        return
    with _guard:
        if not _done:
            if os.environ.get("VERCEL_ENV") == "preview":
                log.warning("Preview deployment: the database schema is not changed")
            else:
                upgrade_to_head()
            _done = True
