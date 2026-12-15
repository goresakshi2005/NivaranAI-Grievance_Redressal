"""Embedding service behaviour that RAG and dedup thresholds rely on. Skips when the model is not cached."""
from __future__ import annotations

import pytest

from app.config import settings
from app.services.embeddings import embed_text, embed_texts, embeddings_available

pytestmark = pytest.mark.skipif(not embeddings_available(), reason="embedding model not available locally")


def cos(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def test_dimension_and_unit_length():
    v = embed_text("Water is leaking from the main pipeline.")
    assert len(v) == settings.EMBEDDING_DIM
    assert cos(v, v) == pytest.approx(1.0, abs=1e-5)


def test_vector_does_not_depend_on_other_texts_in_the_call():
    text = "Water is leaking from the main pipeline."
    others = ["Short.", "A much longer unrelated complaint about a certificate delayed for months. " * 5]
    assert embed_texts([others[0], text, others[1]])[1] == pytest.approx(embed_text(text), abs=1e-6)


def test_related_complaints_score_above_unrelated():
    a, b, c = embed_texts([
        "Water is leaking from the main pipeline.",
        "The pipeline burst and water is all over the road.",
        "My income certificate has been delayed.",
    ])
    assert cos(a, b) > cos(a, c)


def test_long_text_is_truncated_not_rejected():
    assert len(embed_text("road damaged " * 500)) == settings.EMBEDDING_DIM


def test_empty_list():
    assert embed_texts([]) == []
