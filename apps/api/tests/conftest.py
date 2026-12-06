"""Integration test fixtures: a migrated, seeded `grideye_test` Postgres database.

Set TEST_DATABASE_URL to point elsewhere. The database is rebuilt from scratch on every run.
"""

from __future__ import annotations

import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://grideye:grideye@localhost:5432/grideye_test")
os.environ["LLM_PROVIDER"] = "extractive"
os.environ["NOTIFICATION_MODE"] = "sandbox"
os.environ["SHOW_SYNTHETIC_EVENTS"] = "true"  # the demo-flow tests run on the synthetic replay
os.environ.pop("ANTHROPIC_API_KEY", None)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.db import get_engine, get_sessionmaker  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSWORD = os.environ.get("GRIDEYE_DEMO_PASSWORD", "grideye-demo")


@pytest.fixture(scope="session")
def seeded():
    eng = get_engine()
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(HERE, "migrations"))
    command.upgrade(cfg, "head")
    from app.seed.seed import seed

    with get_sessionmaker()() as db:
        seed(db, replay=True)
    yield


@pytest.fixture(scope="session")
def client(seeded):
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db(seeded):
    with get_sessionmaker()() as s:
        yield s


def login(client: TestClient, email: str, role: str | None = None) -> dict:
    r = client.post("/v1/auth/login", json={"email": email, "password": PASSWORD, "role": role})
    assert r.status_code == 200, r.text
    token = r.json().get("token") or r.headers.get("x-session-token")
    assert token
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def as_user(client):
    cache: dict = {}

    def _get(name: str, role: str | None = None) -> dict:
        key = (name, role)
        if key not in cache:
            cache[key] = login(client, f"{name}@grideye.demo", role)
        return cache[key]

    return _get
