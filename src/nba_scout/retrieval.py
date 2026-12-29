"""Query-time retrieval over the knowledge base."""

from __future__ import annotations

from .config import get_settings
from .embeddings import embedding_model_id, get_embedder
from .models import RetrievedChunk
from .vectorstore import get_vector_store


class EmbeddingMismatchError(RuntimeError):
    """The knowledge base was built with a different embedding model than the active one."""


def check_embedding_compat(store=None) -> None:
    """Raise if the KB was indexed with another embedding model.

    Models with the same dimension (e.g. two 384-d models) would otherwise return
    silently meaningless results. A KB built before this check existed has no
    recorded model and is let through.
    """
    store = store or get_vector_store()
    built_with = store.get_meta().get("embedding_model")
    current = embedding_model_id()
    if built_with and built_with != current:
        raise EmbeddingMismatchError(
            f"knowledge base was built with embedding model {built_with!r} but the "
            f"active model is {current!r}; re-run `nba-scout ingest` or switch back"
        )


def retrieve(query: str, top_k: int | None = None) -> list[RetrievedChunk]:
    s = get_settings()
    embedder = get_embedder()
    store = get_vector_store()
    check_embedding_compat(store)
    query_vector = embedder.embed_query(query)
    return store.search(query_vector, top_k or s.retrieval_top_k)


def format_context(results: list[RetrievedChunk]) -> str:
    """Render retrieved chunks as a numbered, citable context block for the LLM."""
    if not results:
        return "(no relevant passages found in the knowledge base)"
    blocks = []
    for i, r in enumerate(results, start=1):
        blocks.append(f"[{i}] {r.chunk.citation()}\n{r.chunk.text}")
    return "\n\n".join(blocks)
