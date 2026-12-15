"""Shared fixtures. DB tests need a reachable Postgres+pgvector (`docker compose up -d db`); they are
skipped when it is unreachable. They run in their own database, `<name>_test`, so the demo data is never
touched, and never call the real LLM: the API key is blanked and tests install a fake."""
from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"

_base = make_url(os.environ.get("DATABASE_URL", "postgresql+psycopg://nivaran:nivaran@localhost:5432/nivaran"))
_test = _base if _base.database.endswith("_test") else _base.set(database=f"{_base.database}_test")
# Before any `app` import: settings are read once at import time, and environment beats .env.
os.environ["DATABASE_URL"] = _test.render_as_string(hide_password=False)
os.environ["ANTHROPIC_API_KEY"] = ""

OPERATIONAL_TABLES = (
    "citizens, tickets, incidents, incident_links, audit_log, status_history, notifications, "
    "webhook_deliveries, escalations, disputes, intake_sessions"
)


@pytest.fixture(scope="session")
def db_available() -> bool:
    admin = create_engine(_base, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": _test.database}):
                conn.execute(text(f'CREATE DATABASE "{_test.database}"'))
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        admin.dispose()


@pytest.fixture(scope="session")
def client(db_available: bool) -> Iterator["TestClient"]:
    if not db_available:
        pytest.skip("Postgres not reachable at DATABASE_URL; run `docker compose up -d db`")
    from fastapi.testclient import TestClient
    from app.db.session import engine
    from app.main import app
    assert engine.url.database.endswith("_test")
    with TestClient(app) as c:  # runs lifespan: schema + CSV load
        with engine.begin() as conn:
            conn.execute(text(f"TRUNCATE {OPERATIONAL_TABLES} CASCADE"))
            conn.execute(text("ALTER SEQUENCE ticket_id_seq RESTART"))
        yield c


@pytest.fixture
def db(client) -> Iterator["Session"]:
    from app.db.session import SessionLocal
    with SessionLocal() as s:
        yield s


@pytest.fixture
def fake_llm(monkeypatch) -> Callable:
    """`calls = fake_llm(reply, ...)`: each reply is a model instance to return or an exception to raise.
    Returns the list of (system, user) prompts the code sent. Classification replies are optional: without
    one, classification fails as if the AI were down."""
    from app.agents.nodes import classify, intake
    from app.agents.schemas import Classification
    from app.services.llm import LLMResult, LLMUnavailable

    def install(*replies) -> list[tuple[str, str]]:
        queue, calls = list(replies), []

        def call(system, user, schema, **_):
            calls.append((system, user))
            if schema is Classification and not queue:
                raise LLMUnavailable("no_fake_reply")
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            assert isinstance(reply, schema)
            return LLMResult(output=reply, model="fake-model")

        monkeypatch.setattr(intake, "call_structured", call)
        monkeypatch.setattr(classify, "call_structured", call)
        return calls

    return install
