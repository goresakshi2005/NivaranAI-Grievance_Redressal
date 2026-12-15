"""Embeddings (spec 4.2): `paraphrase-multilingual-MiniLM-L12-v2`, 384-d, CPU, no API key.

Runs the model's official quantised ONNX export on ONNX Runtime instead of sentence-transformers/torch
(approved deviation, docs/DECISIONS.md #17). The pipeline is the one in the model's own config: truncate at
128 tokens, mean pooling over the attention mask, then unit normalisation.

Files are cached under <repo>/models (bind-mounted into the container) and downloaded only when absent."""
from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path

from app.config import REPO_ROOT, settings

log = logging.getLogger(__name__)

MODELS_DIR = Path(os.environ.get("HF_HOME") or (REPO_ROOT / "models"))
# Must be set before `huggingface_hub` is imported anywhere.
os.environ.setdefault("HF_HOME", str(MODELS_DIR))

ONNX_FILE = "onnx/model_quint8_avx2.onnx"
MAX_TOKENS = 128  # max_seq_length in the model's sentence_bert_config.json
MODEL_INPUTS = ("input_ids", "attention_mask", "token_type_ids")

_model: "_OnnxEmbedder | None" = None
_lock = threading.Lock()


def _model_file(filename: str) -> str:
    """Cached path if present (no network), otherwise download once."""
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    name = settings.EMBEDDING_MODEL
    repo_id = name if "/" in name else f"sentence-transformers/{name}"
    try:
        return hf_hub_download(repo_id, filename, local_files_only=True)
    except LocalEntryNotFoundError:
        log.info("downloading %s/%s into %s", repo_id, filename, MODELS_DIR)
        return hf_hub_download(repo_id, filename)


class _OnnxEmbedder:
    def __init__(self) -> None:
        if sys.platform == "win32":
            # The `windows` extra puts the VC++ runtime in the venv, which Windows does not search by default.
            scripts = Path(sys.prefix) / "Scripts"
            if scripts.is_dir():
                os.add_dll_directory(str(scripts))
        import onnxruntime as ort  # heavy imports, deferred
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(_model_file("tokenizer.json"))
        self.tokenizer.enable_truncation(MAX_TOKENS)
        self.tokenizer.no_padding()
        self.session = ort.InferenceSession(_model_file(ONNX_FILE), providers=["CPUExecutionProvider"])
        dim = self.session.get_outputs()[0].shape[-1]
        if dim != settings.EMBEDDING_DIM:
            raise RuntimeError(f"embedding model dim {dim} != EMBEDDING_DIM {settings.EMBEDDING_DIM}")

    def embed(self, text: str) -> list[float]:
        import numpy as np

        enc = self.tokenizer.encode(text)
        values = (enc.ids, enc.attention_mask, enc.type_ids)
        feeds = {k: np.array([v], dtype=np.int64) for k, v in zip(MODEL_INPUTS, values)}
        hidden = self.session.run(None, feeds)[0][0]  # (tokens, dim); no padding, so a plain mean is exact
        vec = hidden.mean(axis=0)
        return (vec / np.linalg.norm(vec)).tolist()


def get_model() -> _OnnxEmbedder:
    """Load the model once. Raises if it is unavailable (caller decides)."""
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                log.info("loading embedding model %s (cache %s)", settings.EMBEDDING_MODEL, MODELS_DIR)
                _model = _OnnxEmbedder()
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Unit-normalised embeddings. Texts run one at a time on purpose: the quantised model scales values per
    batch, so batching would make a vector depend on its neighbours and shift the dedup thresholds."""
    if not texts:
        return []
    model = get_model()
    return [model.embed(t) for t in texts]


def embed_text(text: str) -> list[float]:
    return embed_texts([text])[0]


def embeddings_available() -> bool:
    try:
        get_model()
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("embedding model unavailable: %s", exc)
        return False
