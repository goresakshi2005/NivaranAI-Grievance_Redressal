"""API smoke tests. M0: reference endpoints and health against the loaded CSVs.
Later milestones extend this file with the full intake -> queue -> dispute flow (spec 17.1)."""
from __future__ import annotations

import pytest


def test_categories_returns_30_rows_with_flags(client):
    r = client.get("/api/categories")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 30
    assert rows[0]["category_id"] == "C001"
    for key in ("sensitive", "identity_hiding", "auto_resolution_allowed", "sla_days", "default_priority"):
        assert key in rows[0]
    flagged = [c for c in rows if c["sensitive"]]
    assert len(flagged) == 5
    assert all(c["identity_hiding"] and not c["auto_resolution_allowed"] for c in flagged)
    assert all(isinstance(c["sensitive"], bool) for c in rows)


def test_departments_returns_20_rows(client):
    rows = client.get("/api/departments").json()
    assert len(rows) == 20
    assert rows[0]["department_id"] == "D001" and rows[-1]["department_id"] == "D020"
    assert all(r["is_real_contact"] is False for r in rows)
    assert all(r["mock_webhook_id"] == f"MOCK-WEBHOOK-{r['department_id']}" for r in rows)


def test_history_filters(client):
    rows = client.get("/api/history", params={"category_id": "C003", "limit": 5}).json()
    assert 0 < len(rows) <= 5 and all(r["category_id"] == "C003" for r in rows)
    rows = client.get("/api/history", params={"taluka": "nanded", "limit": 3}).json()
    assert all(r["broad_location_taluka"] == "Nanded" for r in rows)
    rows = client.get("/api/history", params={"q": "pipeline", "limit": 200}).json()
    assert rows and all("pipeline" in r["complaint_text"].lower() for r in rows)
    assert "embedding" not in rows[0]


def test_history_is_fully_loaded(client):
    rows = client.get("/api/history", params={"limit": 200}).json()
    assert len(rows) == 200
    assert rows[0]["grievance_id"] == "GRV-00001"


def test_stats_endpoint_exists(client):
    assert client.get("/api/stats/categories").status_code == 200


def test_health(client):
    body = client.get("/api/meta/health").json()
    assert set(body) == {"status", "db", "llm", "stt", "langfuse"}
    assert body["db"] == "ok"
    assert body["status"] == "ok"


def test_error_shape(client):
    r = client.get("/api/history", params={"limit": 0})
    assert r.status_code == 422
    assert set(r.json()["error"]) == {"code", "message"}


# --- M1: embeddings, stats, vector search ---------------------------------------------------------

def _model_ready() -> bool:
    from app.services.embeddings import embeddings_available
    return embeddings_available()


def test_category_stats_has_a_row_per_category(client):
    rows = client.get("/api/stats/categories").json()
    assert len(rows) == 30
    r = rows[0]
    assert set(r) == {"category_id", "n_resolved", "median_days", "p80_days", "breach_rate", "auto_close_rate"}
    assert 0 <= r["breach_rate"] <= 1 and 0 <= r["auto_close_rate"] <= 1 and r["n_resolved"] > 0


@pytest.mark.skipif(not _model_ready(), reason="embedding model not available locally")
def test_vector_search_ranks_pipeline_leaks_first(client):
    rows = client.get("/api/history", params={"q": "pipeline leaking", "limit": 5}).json()
    assert len(rows) == 5
    assert all(r["category_id"] == "C003" for r in rows), [(r["category_id"], r["complaint_text"]) for r in rows]
    sims = [r["similarity"] for r in rows]
    assert sims == sorted(sims, reverse=True) and sims[0] > 0.5


@pytest.mark.skipif(not _model_ready(), reason="embedding model not available locally")
def test_vector_search_respects_filters(client):
    rows = client.get("/api/history", params={"q": "street light not working", "category_id": "C009", "taluka": "Nanded", "limit": 3}).json()
    assert rows and all(r["category_id"] == "C009" and r["broad_location_taluka"] == "Nanded" for r in rows)


@pytest.mark.skipif(not _model_ready(), reason="embedding model not available locally")
def test_all_history_rows_are_embedded(client):
    from sqlalchemy import func, select
    from app.db.models import History
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        n = db.scalar(select(func.count()).select_from(History).where(History.embedding.is_not(None)))
    assert n == 800
