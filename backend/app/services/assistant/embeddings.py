"""
app/services/assistant/embeddings.py
Meaning vectors ("embeddings") for semantic search, from a small embedding model served by Ollama
(default nomic-embed-text; all-minilm also works). No PyTorch needed in the backend.

Vectors are L2-normalised float32 and stored in document_embeddings (one per document and model),
so a search is a dot product. When the embedding model is unavailable, callers fall back to TF-IDF.
"""
from __future__ import annotations

import hashlib
import logging

import httpx
import numpy as np

from app.config import settings

log = logging.getLogger("lexora.assistant")


class EmbeddingUnavailable(Exception):
    pass


def enabled() -> bool:
    return settings.embed_provider == "ollama"


def _prefixed(texts: list[str], kind: str) -> list[str]:
    # nomic-embed-text expects task prefixes; other models take the text as is
    if settings.embed_model.startswith("nomic-embed"):
        return [f"{'search_query' if kind == 'query' else 'search_document'}: {t}" for t in texts]
    return texts


def embed(texts: list[str], kind: str = "document") -> np.ndarray:
    """-> array (n, dims), rows L2-normalised. Raises EmbeddingUnavailable on any failure."""
    if not enabled():
        raise EmbeddingUnavailable("not configured")
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    try:
        r = httpx.post(f"{settings.ollama_url.rstrip('/')}/api/embed", timeout=60,
                       json={"model": settings.embed_model, "input": _prefixed(texts, kind), "truncate": True})
        r.raise_for_status()
        arr = np.asarray(r.json()["embeddings"], dtype=np.float32)
    except Exception as e:  # noqa: BLE001
        raise EmbeddingUnavailable(str(e)) from e
    if arr.ndim != 2 or arr.shape[0] != len(texts):
        raise EmbeddingUnavailable("unexpected response shape")
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    return arr / np.maximum(norms, 1e-12)


def content_hash(text: str) -> str:
    return hashlib.sha256(f"{settings.embed_model}\n{text}".encode()).hexdigest()


def to_bytes(v: np.ndarray) -> bytes:
    return np.asarray(v, dtype=np.float32).tobytes()


def from_bytes(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)
