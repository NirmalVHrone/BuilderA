"""Local text embeddings for semantic knowledge search (no API key, no network after the first download).

Uses a small static embedding model (model2vec; default `minishlab/potion-base-8M`, ~30 MB). Configure with
EMBEDDINGS=local|off and EMBEDDING_MODEL=<huggingface id>. If the model can't be loaded, search falls back to
keyword-only and `status()` explains why.
"""

import logging
import os
import threading

import numpy as np

log = logging.getLogger(__name__)

MODE = os.getenv("EMBEDDINGS", "local").lower()
MODEL_ID = os.getenv("EMBEDDING_MODEL", "minishlab/potion-base-8M")

_lock = threading.Lock()
_model = None
_error = ""


def _load():
    global _model, _error
    if _model is not None or _error:
        return _model
    with _lock:
        if _model is not None or _error:
            return _model
        if MODE == "off":
            _error = "Semantic search is turned off (EMBEDDINGS=off)."
            return None
        try:
            from model2vec import StaticModel

            _model = StaticModel.from_pretrained(MODEL_ID)
            log.info("Loaded embedding model %s", MODEL_ID)
        except Exception as exc:  # noqa: BLE001 - e.g. no network on first use
            _error = f"Could not load embedding model {MODEL_ID}: {exc}"
            log.warning(_error)
    return _model


def available() -> bool:
    return _load() is not None


def status() -> dict:
    loaded = _load() is not None
    return {"enabled": loaded, "model": MODEL_ID if loaded else "", "error": _error}


def encode(texts: list[str]) -> np.ndarray | None:
    """Unit-length float32 vectors, one row per text; None if embeddings are unavailable."""
    model = _load()
    if model is None or not texts:
        return None
    vecs = np.asarray(model.encode(texts), dtype=np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms
