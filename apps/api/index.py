"""Vercel / ASGI entrypoint. Local development uses `uvicorn app.main:app`."""

from app.main import app

__all__ = ["app"]
