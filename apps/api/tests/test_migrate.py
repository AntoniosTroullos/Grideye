"""The automatic schema upgrade (core/migrate.py)."""

from __future__ import annotations

import pytest

from app.core import migrate


@pytest.mark.parametrize(("vercel_env", "calls"), [("preview", 0), ("production", 1), (None, 1)])
def test_a_preview_never_changes_the_schema(monkeypatch, vercel_env, calls):
    seen = []
    monkeypatch.setattr(migrate, "_done", False)
    monkeypatch.setattr(migrate, "upgrade_to_head", lambda: seen.append(1))
    if vercel_env:
        monkeypatch.setenv("VERCEL_ENV", vercel_env)
    else:
        monkeypatch.delenv("VERCEL_ENV", raising=False)
    migrate.ensure_schema_once()
    assert len(seen) == calls
