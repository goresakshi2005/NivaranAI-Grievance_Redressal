"""Embeddings (spec 4.2): sentence-transformers `paraphrase-multilingual-MiniLM-L12-v2`, 384-d, CPU,
no API key. The model is loaded once, lazily. Model files are cached under <repo>/models (shared with the
docker container via a bind mount) so the venue demo works offline. See docs/DECISIONS.md #12."""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from app.config import REPO_ROOT, settings

log = logging.getLogger(__name__)

MODELS_DIR = Path(os.environ.get("HF_HOME") or (REPO_ROOT / "models"))
# Must be set before `sentence_transformers` / `huggingface_hub` are imported anywhere. sentence-transformers
# resolves models through the Hugging Face hub cache (<HF_HOME>/hub/models--sentence-transformers--...),
# so one variable covers host and container.
os.environ.setdefault("HF_HOME", str(MODELS_DIR))

_model = None
_lock = threading.Lock()


def get_model():
    """Load the SentenceTransformer once. Raises if the model is unavailable (caller decides)."""
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer  # heavy import, deferred

                log.info("loading embedding model %s (cache %s)", settings.EMBEDDING_MODEL, MODELS_DIR)
                m = SentenceTransformer(settings.EMBEDDING_MODEL, device="cpu")
                dim = m.get_sentence_embedding_dimension()
                if dim != settings.EMBEDDING_DIM:
                    raise RuntimeError(f"embedding model dim {dim} != EMBEDDING_DIM {settings.EMBEDDING_DIM}")
                _model = m
    return _model


def embed_texts(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    """Unit-normalised embeddings, so cosine similarity == dot product and pgvector `<=>` is exact."""
    if not texts:
        return []
    vectors = get_model().encode(
        texts, batch_size=batch_size, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False
    )
    return [v.tolist() for v in vectors]


def embed_text(text: str) -> list[float]:
    return embed_texts([text])[0]


def embeddings_available() -> bool:
    try:
        get_model()
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("embedding model unavailable: %s", exc)
        return False
