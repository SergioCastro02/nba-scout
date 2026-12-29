"""The KB records which embedding model built it and refuses mismatched queries."""

from __future__ import annotations

import pytest

from nba_scout import retrieval
from nba_scout.ingest import ingest
from nba_scout.retrieval import EmbeddingMismatchError, check_embedding_compat, retrieve
from nba_scout.vectorstore.memory import InMemoryVectorStore


def test_memory_store_meta_round_trips_through_disk(tmp_path):
    path = tmp_path / "kb.npz"
    store = InMemoryVectorStore(path=path)
    store.set_meta({"embedding_model": "fastembed:m1"})
    assert InMemoryVectorStore(path=path).get_meta() == {"embedding_model": "fastembed:m1"}


def test_clear_resets_meta():
    store = InMemoryVectorStore(path=None)
    store.set_meta({"embedding_model": "x"})
    store.clear()
    assert store.get_meta() == {}


def test_ingest_records_the_embedding_model(fake_embedder, memory_store):
    ingest(reset=True)
    assert memory_store.get_meta()["embedding_model"] == retrieval.embedding_model_id()


def test_retrieve_works_when_models_match(fake_embedder, memory_store):
    ingest(reset=True)
    assert retrieve("foul out", top_k=2)


def test_retrieve_refuses_a_kb_built_with_another_model(fake_embedder, memory_store):
    ingest(reset=True)
    memory_store.set_meta({"embedding_model": "fastembed:some-other-model"})
    with pytest.raises(EmbeddingMismatchError, match="re-run"):
        retrieve("foul out")


def test_a_kb_without_recorded_model_is_let_through(fake_embedder, memory_store):
    ingest(reset=True)
    memory_store.set_meta({})  # a KB built before the check existed
    check_embedding_compat(memory_store)  # must not raise
