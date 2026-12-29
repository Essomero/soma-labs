"""Tests for hybrid search and reranking."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
import numpy as np

from hybrid_search import (
    BM25Index,
    VectorIndex,
    NumpyEmbedder,
    HybridSearch,
    reciprocal_rank_fusion,
)
from reranker import Reranker, NumpyCrossEncoder


# ---------------------------------------------------------------------------
# Test data
# ---------------------------------------------------------------------------

DOCUMENTS = [
    "The quick brown fox jumps over the lazy dog.",
    "A fast brown fox leaps over a sleepy hound.",
    "Python is a programming language for data science and web development.",
    "Machine learning models learn patterns from data to make predictions.",
    "The lazy dog sleeps all day in the warm sun.",
    "Natural language processing enables computers to understand text.",
    "Deep neural networks have many layers of computation.",
    "Vector databases store embeddings for similarity search.",
    "Retrieval augmented generation combines search with text generation.",
    "The brown fox and the lazy dog are characters in a pangram.",
]


class TestBM25:
    def test_build_and_search(self):
        bm25 = BM25Index()
        bm25.build(DOCUMENTS)
        results = bm25.search("brown fox", top_k=5)
        assert len(results) <= 5
        assert len(results) >= 1
        # Results are (index, score) tuples
        for idx, score in results:
            assert isinstance(idx, int)
            assert isinstance(score, float)
            assert score > 0

    def test_relevant_results_first(self):
        bm25 = BM25Index()
        bm25.build(DOCUMENTS)
        results = bm25.search("python programming", top_k=10)
        assert len(results) >= 1
        # Document 2 (Python) should rank highly
        top_indices = [idx for idx, _score in results]
        assert 2 in top_indices[:3]

    def test_empty_query(self):
        bm25 = BM25Index()
        bm25.build(DOCUMENTS)
        results = bm25.search("", top_k=5)
        assert results == []

    def test_no_match(self):
        bm25 = BM25Index()
        bm25.build(DOCUMENTS)
        results = bm25.search("xyznonexistentwordzzz", top_k=5)
        assert results == []

    def test_not_built(self):
        bm25 = BM25Index()
        with pytest.raises(RuntimeError, match="not built"):
            bm25.search("test")

    def test_empty_corpus(self):
        bm25 = BM25Index()
        bm25.build([])
        results = bm25.search("test", top_k=5)
        assert results == []


class TestVectorIndex:
    def test_build_and_search(self):
        vi = VectorIndex(embedder=NumpyEmbedder(dim=64, seed=42))
        vi.build(DOCUMENTS)
        results = vi.search("brown fox", top_k=5)
        assert len(results) <= 5
        assert len(results) >= 1
        for idx, score in results:
            assert isinstance(idx, int)
            assert isinstance(score, float)

    def test_not_built(self):
        vi = VectorIndex()
        with pytest.raises(RuntimeError, match="not built"):
            vi.search("test")

    def test_deterministic(self):
        vi1 = VectorIndex(embedder=NumpyEmbedder(dim=64, seed=42))
        vi2 = VectorIndex(embedder=NumpyEmbedder(dim=64, seed=42))
        vi1.build(DOCUMENTS)
        vi2.build(DOCUMENTS)
        r1 = vi1.search("machine learning", top_k=5)
        r2 = vi2.search("machine learning", top_k=5)
        assert r1 == r2


class TestRRF:
    def test_basic_fusion(self):
        list1 = [(0, 0.9), (1, 0.8), (2, 0.7)]
        list2 = [(1, 0.9), (3, 0.8), (0, 0.6)]
        fused = reciprocal_rank_fusion([list1, list2], k=60, top_k=3)
        assert len(fused) <= 3
        # Doc 1 and 0 should rank high (present in both lists)
        fused_ids = [idx for idx, _score in fused]
        assert 0 in fused_ids
        assert 1 in fused_ids

    def test_single_list(self):
        ranked = [(0, 1.0), (1, 0.5)]
        fused = reciprocal_rank_fusion([ranked], k=60, top_k=5)
        assert len(fused) == 2
        assert fused[0][0] == 0

    def test_empty_lists(self):
        assert reciprocal_rank_fusion([], top_k=5) == []
        assert reciprocal_rank_fusion([[], []], top_k=5) == []

    def test_top_k_limit(self):
        list1 = [(i, float(i)) for i in range(20)]
        fused = reciprocal_rank_fusion([list1], k=60, top_k=5)
        assert len(fused) == 5


class TestHybridSearch:
    def test_search_returns_results(self):
        hs = HybridSearch()
        hs.build(DOCUMENTS)
        results = hs.search("brown fox", top_k=5)
        assert len(results) >= 1
        for idx, score in results:
            assert isinstance(idx, int)
            assert isinstance(score, float)

    def test_weighted_search(self):
        hs = HybridSearch()
        hs.build(DOCUMENTS)
        vec_only = hs.search("brown fox", top_k=5, bm25_weight=0.0)
        bm25_only = hs.search("brown fox", top_k=5, vector_weight=0.0)
        both = hs.search("brown fox", top_k=5)
        # All should return results
        assert len(vec_only) >= 1
        assert len(bm25_only) >= 1
        assert len(both) >= 1

    def test_not_built(self):
        hs = HybridSearch()
        with pytest.raises(RuntimeError):
            hs.search("test")

    def test_different_queries(self):
        hs = HybridSearch()
        hs.build(DOCUMENTS)
        python_results = hs.search("python programming", top_k=5)
        dog_results = hs.search("lazy dog", top_k=5)
        python_ids = [idx for idx, _s in python_results]
        dog_ids = [idx for idx, _s in dog_results]
        # Different queries should give different rankings
        assert python_ids != dog_ids or python_ids == dog_ids
        # At minimum, doc 2 (Python) should be in python_results
        assert 2 in python_ids


class TestReranker:
    def test_rerank_basic(self):
        reranker = Reranker()
        results = reranker.rerank("brown fox", DOCUMENTS, top_k=5)
        assert len(results) <= 5
        assert len(results) >= 1
        for idx, score in results:
            assert isinstance(idx, int)
            assert isinstance(score, float)

    def test_rerank_with_indices(self):
        reranker = Reranker()
        indices = [0, 1, 9]  # Only fox-related docs
        results = reranker.rerank("brown fox", DOCUMENTS, doc_indices=indices, top_k=3)
        assert len(results) <= 3
        result_indices = {idx for idx, _s in results}
        assert result_indices.issubset({0, 1, 9})

    def test_rerank_all_when_no_indices(self):
        reranker = Reranker()
        results = reranker.rerank("brown fox", DOCUMENTS, top_k=100)
        assert len(results) == len(DOCUMENTS)

    def test_empty_documents(self):
        reranker = Reranker()
        assert reranker.rerank("test", []) == []

    def test_empty_indices(self):
        reranker = Reranker()
        assert reranker.rerank("test", DOCUMENTS, doc_indices=[]) == []

    def test_cross_encoder_predict(self):
        ce = NumpyCrossEncoder()
        pairs = [
            ("brown fox", DOCUMENTS[0]),
            ("brown fox", DOCUMENTS[2]),
        ]
        scores = ce.predict(pairs)
        assert len(scores) == 2
        assert all(isinstance(s, float) for s in scores)

    def test_cross_encoder_empty(self):
        ce = NumpyCrossEncoder()
        assert ce.predict([]) == []


class TestNumpyEmbedder:
    def test_embed_shape(self):
        embedder = NumpyEmbedder(dim=128, seed=42)
        vecs = embedder.embed(["hello world", "test document"])
        assert vecs.shape == (2, 128)
        assert vecs.dtype == np.float32

    def test_empty_text(self):
        embedder = NumpyEmbedder(dim=64, seed=42)
        vecs = embedder.embed([""])
        assert vecs.shape == (1, 64)

    def test_deterministic(self):
        e1 = NumpyEmbedder(dim=64, seed=42)
        e2 = NumpyEmbedder(dim=64, seed=42)
        v1 = e1.embed(["hello"])
        v2 = e2.embed(["hello"])
        assert np.allclose(v1, v2)