"""Shared fixtures. DB tests need a reachable Postgres+pgvector (docker compose up -d db exposes
localhost:5432). They are skipped, not failed, when the database is unreachable."""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://nivaran:nivaran@localhost:5432/nivaran")

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = REPO_ROOT / "data"


@pytest.fixture(scope="session")
def db_available() -> bool:
    from app.db.session import db_ping
    return db_ping()


@pytest.fixture(scope="session")
def client(db_available: bool) -> Iterator["TestClient"]:
    if not db_available:
        pytest.skip("Postgres not reachable at DATABASE_URL; run `docker compose up -d db`")
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:  # runs lifespan: schema + CSV load
        yield c
