from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.settings import get_settings
from .routers import admin, alerts, auth, intel, knowledge, market, ml, strategy, workspace

app = FastAPI(title="GRIDEYE API", version="0.1.0", description="AI-native market and organizational intelligence platform (hackathon build).")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["x-session-token"])

for r in (auth.router, intel.router, knowledge.router, alerts.router, workspace.router, market.router, strategy.router, ml.router, admin.router):
    app.include_router(r, prefix="/v1")
# Unprefixed health for platform probes.
app.add_api_route("/health", admin.health, methods=["GET"])
