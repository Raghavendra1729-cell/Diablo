"""Local embedding via fastembed — thread-safe lazy singleton."""

import logging
import re
import threading
import traceback
from typing import Optional

from fastembed import TextEmbedding, SparseTextEmbedding

from src.config import settings

logger = logging.getLogger(__name__)

_embedder: Optional[TextEmbedding] = None
_sparse_embedder: Optional[SparseTextEmbedding] = None
_embedder_lock = threading.Lock()


_WORD = re.compile(r"[A-Za-z0-9_]+")
_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


def identifier_terms(text: str) -> list[str]:
    """Lowercase words of the text, with camelCase and snake_case identifiers cut into their parts."""
    return [part.lower() for word in _WORD.findall(text) for part in _PART.findall(word)]


def bm25_text(text: str) -> str:
    """The text followed by the cut-up form of each identifier in it, so a search for
    "sliding window" also finds SlidingWindowAlgorithm."""
    extra = []
    for word in _WORD.findall(text):
        parts = _PART.findall(word)
        if len(parts) > 1:
            extra.append(" ".join(parts).lower())
    return " ".join([text, *extra])


def dense_size() -> int:
    return TextEmbedding.get_embedding_size(settings.embed_model)


def get_embedder() -> TextEmbedding:
    """Return cached TextEmbedding instance. Thread-safe double-checked locking."""
    global _embedder
    if _embedder is None:
        with _embedder_lock:
            if _embedder is None:
                logger.info("[embedder] Loading fastembed model: %s", settings.embed_model)
                _embedder = TextEmbedding(model_name=settings.embed_model)
                logger.info("[embedder] Model loaded.")
    return _embedder


def get_sparse_embedder() -> SparseTextEmbedding:
    """Return cached SparseTextEmbedding instance."""
    global _sparse_embedder
    if _sparse_embedder is None:
        with _embedder_lock:
            if _sparse_embedder is None:
                logger.info("[embedder] Loading fastembed sparse model: Qdrant/bm25")
                _sparse_embedder = SparseTextEmbedding(model_name="Qdrant/bm25")
                logger.info("[embedder] Sparse model loaded.")
    return _sparse_embedder


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a list of texts, returning list of float vectors."""
    try:
        embedder = get_embedder()
        embeddings = list(embedder.embed(texts))
        return [emb.tolist() for emb in embeddings]
    except Exception as e:
        logger.error("[embedder] embed_texts failed: %s\n%s", e, traceback.format_exc())
        raise


def embed_query(query: str) -> list[float]:
    """Embed a single query string."""
    try:
        return embed_texts([query])[0]
    except Exception as e:
        logger.error("[embedder] embed_query failed: %s\n%s", e, traceback.format_exc())
        raise


def embed_texts_sparse(texts: list[str]) -> list[dict]:
    """Sparse embed a list of texts."""
    try:
        embedder = get_sparse_embedder()
        embeddings = list(embedder.embed([bm25_text(t) for t in texts]))
        return [{"indices": emb.indices.tolist(), "values": emb.values.tolist()} for emb in embeddings]
    except Exception as e:
        logger.error("[embedder] embed_texts_sparse failed: %s\n%s", e, traceback.format_exc())
        raise


def embed_query_sparse(query: str) -> dict:
    """Sparse embed a single query string."""
    try:
        return embed_texts_sparse([query])[0]
    except Exception as e:
        logger.error("[embedder] embed_query_sparse failed: %s\n%s", e, traceback.format_exc())
        raise
