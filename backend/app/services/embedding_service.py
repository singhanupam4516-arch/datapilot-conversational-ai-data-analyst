"""Phase 3 — Embeddings, computed inside this process with FastEmbed.

The open-source model (default BAAI/bge-small-en-v1.5, 384 dimensions) is
downloaded once from the Hugging Face Hub, then runs on the CPU. Downloading
is free, and no Inference API credits are used. Indexing and questions must
use the same model, or their vectors cannot be compared.

The loaded model takes about 200 MB, so it is freed after every use. Loading it
again from disk takes a fraction of a second.
"""
import asyncio
import ctypes
import gc
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from fastembed import TextEmbedding

from app.config import get_settings

# One request at a time, so two copies of the model are never in memory together.
_model_lock = threading.Lock()


def _return_memory_to_system() -> None:
    """Python keeps freed memory for itself; on Linux, hand it back."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass  # Windows, macOS and Alpine do not have it


@contextmanager
def _loaded_model() -> Iterator[TextEmbedding]:
    """Load the model for one job, then free it."""
    model_name = get_settings().embedding_model_name
    if not model_name:  # turned off to save memory; chat sends every column instead
        raise RuntimeError("Embeddings are turned off (EMBEDDING_MODEL_NAME is empty)")
    with _model_lock:
        model = TextEmbedding(model_name=model_name)
        try:
            yield model
        finally:
            del model


def _embed_documents(texts: list[str]) -> list[list[float]]:
    try:
        with _loaded_model() as model:
            vectors = [vector.tolist() for vector in model.embed(texts, batch_size=16)]
            del model
        return vectors
    finally:
        _return_memory_to_system()


def _embed_question(text: str) -> list[float]:
    try:
        with _loaded_model() as model:
            vector = next(iter(model.query_embed(text))).tolist()
            del model
        return vector
    finally:
        _return_memory_to_system()


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed schema chunks (Phase 3). Runs in a thread because it is CPU work."""
    return await asyncio.to_thread(_embed_documents, texts) if texts else []


async def embed_query(text: str) -> list[float]:
    """Embed one user question (Phase 4)."""
    return await asyncio.to_thread(_embed_question, text)
