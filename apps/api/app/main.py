from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .core.migrate import ensure_schema_once
from .core.settings import get_settings
from .routers import admin, alerts, auth, bot, cases, infra, intel, knowledge, market, ml, risk, scenarios, sim, strategy, ui, workspace
from .routers import library as library_router

# httpx logs every request URL at INFO; some upstream APIs (ENTSO-E) take the key as a query parameter.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

app = FastAPI(title="GRIDEYE API", version="0.1.0", description="AI-native market and organizational intelligence platform (hackathon build).")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["x-session-token"])



@app.middleware("http")
async def schema_guard(request: Request, call_next):
    """First request per process: make sure the database schema matches this code (see core/migrate.py)."""
    if get_settings().auto_migrate:
        try:
            await run_in_threadpool(ensure_schema_once)
        except Exception:  # noqa: BLE001 - report cleanly instead of failing every query with a column error
            import logging

            logging.getLogger(__name__).exception("Schema upgrade failed")
            return JSONResponse({"detail": "The database is being updated or unavailable. Please retry in a minute."}, status_code=503)
    return await call_next(request)


for r in (auth.router, bot.router, cases.router, intel.router, knowledge.router, alerts.router, workspace.router, market.router, infra.router, risk.router, scenarios.router, strategy.router, ml.router, sim.router, library_router.router, ui.router, admin.router):
    app.include_router(r, prefix="/v1")
# Unprefixed health for platform probes.
app.add_api_route("/health", admin.health, methods=["GET"])
