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
os.environ["ANTHROPIC_API_KEY"] = os.environ["GEMINI_API_KEY"] = ""
os.environ["LLM_PROVIDER"], os.environ["LLM_MAX_CALLS_PER_MINUTE"] = "anthropic", "0"  # tests/test_gemini.py covers the other
os.environ["INSIGHTS_JOB_INTERVAL_SECONDS"] = "0"
os.environ["SLA_JOB_INTERVAL_SECONDS"] = "0"  # tests run the predictor themselves
# The fake AI gives whatever category a test asks for, whatever the text says, so the check against similar past cases
# would overrule it. Tests of that check switch it on themselves (tests/test_confidence.py).
os.environ["CONFIDENCE_W_NEIGHBOURS"] = "0"
os.environ["LANGFUSE_PUBLIC_KEY"] = os.environ["LANGFUSE_SECRET_KEY"] = ""  # tests never send traces
os.environ["SARVAM_API_KEY"] = ""
os.environ["STT_PROVIDER"] = "sarvam"
os.environ["OFFICER_API_TOKEN"], os.environ["SENSITIVE_REVIEWER_TOKEN"] = "officer-test", "reviewer-test"

OPERATIONAL_TABLES = (
    "citizens, tickets, incidents, incident_links, audit_log, status_history, notifications, "
    "webhook_deliveries, escalations, disputes, intake_sessions, insights, attachments, work_orders, eval_runs"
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


FAKE_USAGE = {"input": 11, "output": 7}


@pytest.fixture
def fake_llm(monkeypatch) -> Callable:
    """`calls = fake_llm(reply, ...)`: each reply is a model instance to return or an exception to raise.
    Returns the list of (system, user) prompts the code sent. Classification replies are optional: without
    one, classification fails as if the AI were down. Evidence replies are optional too and default to a
    plain summary."""
    from app.agents.nodes import case_memory, classify, intake
    from app.services import why_card
    from app.agents.schemas import Classification, EvidenceSummary
    from app.services.llm import LLMResult, LLMUnavailable

    def install(*replies) -> list[tuple[str, str]]:
        queue, calls = list(replies), []

        def call(system, user, schema, **_):
            calls.append((system, user))
            if schema is Classification and not queue:
                raise LLMUnavailable("no_fake_reply")
            if schema is EvidenceSummary and not queue:
                return LLMResult(
                    output=EvidenceSummary(summary="Similar cases were repaired.", typical_resolution_days=None,
                                           cited_case_ids=[], confidence="low"), model="fake-model", usage=FAKE_USAGE)
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            assert isinstance(reply, schema)
            return LLMResult(output=reply, model="fake-model", usage=FAKE_USAGE)

        monkeypatch.setattr(intake, "call_structured", call)
        monkeypatch.setattr(classify, "call_structured", call)
        monkeypatch.setattr(case_memory, "call_structured", call)
        monkeypatch.setattr(why_card, "call_structured", call)
        return calls

    return install


@pytest.fixture(autouse=True)
def no_request_limits_carried_over():
    """Each test starts with empty request counts; all tests share one client address."""
    from app.services import ratelimit

    ratelimit.reset()


@pytest.fixture(autouse=True)
def webhook(monkeypatch):
    """No test sends a real request. Set `webhook.code` to choose the answer (None = unreachable)."""
    from app.tools import webhooks

    class Fake:
        code: int | None = 200
        sent: list[tuple[str, dict]] = []

    fake = Fake()
    fake.sent = []

    def post(url, payload):
        fake.sent.append((url, payload))
        return fake.code

    monkeypatch.setattr(webhooks, "post_json", post)
    return fake


@pytest.fixture
def file_ticket(client, fake_llm, db) -> Callable:
    """Files a complaint through the API with fake AI replies and returns a handle on it."""
    from app.config import settings

    # Tickets of earlier tests leave the duplicate window, so tests do not group with each other.
    db.execute(text("UPDATE tickets SET created_at = created_at - interval '30 days'"))
    # ... and their closing leaves the reported-again window.
    db.execute(text("UPDATE tickets SET closed_at = closed_at - interval '60 days' WHERE closed_at IS NOT NULL"))
    db.commit()

    officer = {"Authorization": f"Bearer {settings.OFFICER_API_TOKEN}"}

    class Filed:
        def __init__(self, headers, ticket_id, calls):
            self.headers, self.id, self.calls = headers, ticket_id, calls

        def packet(self) -> dict:
            return client.get(f"/api/review/{self.id}", headers=officer).json()

        def seen_by_citizen(self) -> dict:
            return client.get(f"/api/grievances/{self.id}", headers=self.headers).json()

        def act(self, action, **body):
            return client.post(f"/api/review/{self.id}/action", json={"action": action, **body}, headers=officer)

        def department_completes(self):
            return client.post("/api/admin/simulate/department-complete", json={"ticket_id": self.id}, headers=officer)

        def dispute(self, reason="The road is still broken."):
            return client.post(f"/api/grievances/{self.id}/dispute", json={"reason_text": reason}, headers=self.headers)

        def why(self):
            return client.get(f"/api/grievances/{self.id}/why", headers=self.headers)

        def confirm(self):
            return client.post(f"/api/grievances/{self.id}/confirm", headers=self.headers)

    def _file(intake, classification=None, text="complaint", evidence=None, **citizen) -> Filed:
        calls = fake_llm(*[r for r in (intake, classification, evidence) if r is not None])
        body = {"display_name": "Ramesh", "phone": "9876543210"} | citizen
        headers = {"X-Citizen-Id": client.post("/api/citizens", json=body).json()["citizen_id"]}
        session = client.post("/api/intake/sessions", json={}, headers=headers).json()["session_id"]
        client.post(f"/api/intake/{session}/message", json={"text": text}, headers=headers)
        ticket_id = client.post(f"/api/intake/{session}/confirm", json={}, headers=headers).json()["ticket_id"]
        return Filed(headers, ticket_id, calls)

    return _file
