"""Phase 3 — Embeddings, computed inside this process with FastEmbed.

The open-source model (default BAAI/bge-small-en-v1.5, 384 dimensions) is
downloaded once from the Hugging Face Hub, then runs on the CPU. Downloading
is free, and no Inference API credits are used. Indexing and questions must
use the same model, or their vectors cannot be compared.
"""
import asyncio

from fastembed import TextEmbedding

from app.config import get_settings

_embedder: TextEmbedding | None = None


def get_embedder() -> TextEmbedding:
    """Load the model on first use and keep it."""
    global _embedder
    if _embedder is None:
        model_name = get_settings().embedding_model_name
        if not model_name:  # turned off to save memory; chat sends every column instead
            raise RuntimeError("Embeddings are turned off (EMBEDDING_MODEL_NAME is empty)")
        _embedder = TextEmbedding(model_name=model_name)
    return _embedder


def _embed_documents(texts: list[str]) -> list[list[float]]:
    return [vector.tolist() for vector in get_embedder().embed(texts)]


def _embed_question(text: str) -> list[float]:
    return next(iter(get_embedder().query_embed(text))).tolist()


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed schema chunks (Phase 3). Runs in a thread because it is CPU work."""
    return await asyncio.to_thread(_embed_documents, texts) if texts else []


async def embed_query(text: str) -> list[float]:
    """Embed one user question (Phase 4)."""
    return await asyncio.to_thread(_embed_question, text)
