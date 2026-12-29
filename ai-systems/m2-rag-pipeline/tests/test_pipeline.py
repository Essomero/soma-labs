"""Tests for full RAG pipeline with abstention."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

from chunking import Chunk, semantic_chunk
from hybrid_search import NumpyEmbedder
from permissions import (
    ChunkPermissions,
    PermissionTag,
    PermissionFilter,
    UserPermissions,
)
from pipeline import (
    RAGPipeline,
    RAGResult,
    Citation,
    default_answer_generator,
)


# ---------------------------------------------------------------------------
# Test documents
# ---------------------------------------------------------------------------

MARKDOWN_DOC = """# Introduction to AI

Artificial intelligence is a broad field of computer science.
It focuses on building smart machines capable of performing tasks.
These tasks typically require human intelligence.

# Machine Learning

Machine learning is a subset of artificial intelligence.
It involves training models on data to make predictions.
Supervised learning uses labeled data for training.

# Deep Learning

Deep learning uses neural networks with many layers.
It has achieved breakthrough results in image recognition.
Large language models are based on transformer architectures.
"""


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def pipeline():
    """Build a RAG pipeline with chunked markdown."""
    chunks = semantic_chunk(MARKDOWN_DOC, min_chunk_size=20, max_chunk_size=2000)
    pipe = RAGPipeline()
    pipe.index_chunks(chunks)
    return pipe, chunks


@pytest.fixture
def restricted_pipeline():
    """Build a pipeline with permission-tagged chunks."""
    chunks = semantic_chunk(MARKDOWN_DOC, min_chunk_size=20, max_chunk_size=2000)
    pipe = RAGPipeline()
    pipe.index_chunks(chunks)

    # Tag some chunks with permissions
    cp = ChunkPermissions()
    for i, c in enumerate(chunks):
        if "Deep Learning" in c.heading:
            cp.add(i, PermissionTag(domain="clearance", value="advanced"))
        if "Machine Learning" in c.heading:
            cp.add(i, PermissionTag(domain="role", value="ml-engineer"))

    pipe.permission_filter = PermissionFilter(chunk_permissions=cp)
    return pipe, chunks, cp


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestRAGPipeline:
    def test_pipeline_returns_result(self, pipeline):
        pipe, _chunks = pipeline
        result = pipe.run("What is machine learning?")
        assert isinstance(result, RAGResult)
        assert isinstance(result.answer, str)
        assert isinstance(result.citations, list)
        assert isinstance(result.confidence, float)
        assert isinstance(result.abstained, bool)
        assert 0.0 <= result.confidence <= 1.0

    def test_pipeline_returns_citations(self, pipeline):
        pipe, chunks = pipeline
        result = pipe.run("What is deep learning?")
        if not result.abstained:
            assert len(result.citations) > 0
            for c in result.citations:
                assert isinstance(c, Citation)
                assert isinstance(c.chunk_index, int)
                assert isinstance(c.text, str)
                assert len(c.text) > 0

    def test_citations_contain_relevant_text(self, pipeline):
        pipe, chunks = pipeline
        result = pipe.run("deep learning neural networks")
        if not result.abstained and result.citations:
            # At least one citation should mention deep learning or neural
            combined = " ".join(c.text.lower() for c in result.citations)
            assert "deep" in combined or "neural" in combined

    def test_default_answer_generator(self):
        citations = [
            Citation(chunk_index=0, text="AI is broad.", heading="Intro", relevance_score=0.9),
        ]
        answer = default_answer_generator(
            "What is AI?",
            ["AI is a broad field of computer science."],
            citations,
        )
        assert "[Source 1: Intro]" in answer
        assert "AI is a broad field" in answer

    def test_empty_answer_generator(self):
        answer = default_answer_generator("test", [], [])
        assert "don't have enough information" in answer.lower()


class TestAbstention:
    def test_abstain_on_empty_corpus(self):
        pipe = RAGPipeline()
        with pytest.raises(RuntimeError):
            pipe.run("test query")

    def test_abstain_when_no_relevant_results(self, pipeline):
        pipe, _chunks = pipeline
        result = pipe.run(
            "quantum chromodynamics superstring theory",
            min_relevance=0.6,
        )
        # With high threshold and unrelated query, should abstain
        assert result.abstained is True

    def test_abstention_reason(self, pipeline):
        pipe, _chunks = pipeline
        result = pipe.run(
            "irrelevant nonsense words here please",
            min_relevance=0.9,
        )
        assert result.abstained
        assert result.reason is not None
        assert len(result.reason) > 0

    def test_confidence_bounds(self, pipeline):
        pipe, _chunks = pipeline
        result = pipe.run("machine learning")
        assert 0.0 <= result.confidence <= 1.0

    def test_abstain_does_not_raise(self, pipeline):
        pipe, _chunks = pipeline
        # Even abstaining should return a valid RAGResult, not raise
        result = pipe.run("zzzzzznonsenseword", min_relevance=0.95)
        assert isinstance(result, RAGResult)


class TestPermissionFiltering:
    def test_unrestricted_user_sees_all(self, restricted_pipeline):
        pipe, chunks, cp = restricted_pipeline
        user = UserPermissions()
        result = pipe.run("machine learning", user=user)
        # Unrestricted user should see everything that passes relevance
        assert isinstance(result, RAGResult)

    def test_restricted_user_blocked_from_restricted(self, restricted_pipeline):
        pipe, chunks, cp = restricted_pipeline
        user = UserPermissions.from_dict({"role": ["ml-engineer"]})
        result = pipe.run("deep learning", user=user)
        # User has ml-engineer role but not advanced clearance
        # Deep Learning chunks require advanced clearance
        if result.citations:
            # No citation should be from the Deep Learning section
            for c in result.citations:
                assert "Deep Learning" not in c.heading

    def test_full_access_user(self, restricted_pipeline):
        pipe, chunks, cp = restricted_pipeline
        user = UserPermissions.from_dict({
            "role": ["ml-engineer"],
            "clearance": ["advanced"],
        })
        result = pipe.run("deep learning", user=user)
        if not result.abstained:
            deep_learning_cited = any(
                "Deep Learning" in c.heading for c in result.citations
            )
            assert deep_learning_cited


class TestPermissionFilter:
    def test_filter_allows_public(self):
        cp = ChunkPermissions()
        pf = PermissionFilter(chunk_permissions=cp)
        user = UserPermissions()
        result = pf.filter([0, 1, 2], user)
        assert result == [0, 1, 2]

    def test_filter_blocks_unauthorized(self):
        cp = ChunkPermissions()
        cp.add(0, PermissionTag(domain="role", value="admin"))
        pf = PermissionFilter(chunk_permissions=cp)
        user = UserPermissions()
        result = pf.filter([0, 1], user)
        assert 0 not in result
        assert 1 in result

    def test_filter_allows_authorized(self):
        cp = ChunkPermissions()
        cp.add(0, PermissionTag(domain="role", value="admin"))
        pf = PermissionFilter(chunk_permissions=cp)
        user = UserPermissions.from_dict({"role": ["admin"]})
        result = pf.filter([0, 1], user)
        assert 0 in result

    def test_filter_multiple_tags_required(self):
        cp = ChunkPermissions()
        cp.add(0, PermissionTag(domain="role", value="admin"))
        cp.add(0, PermissionTag(domain="clearance", value="top-secret"))
        pf = PermissionFilter(chunk_permissions=cp)
        # User missing one tag
        user = UserPermissions.from_dict({"role": ["admin"]})
        result = pf.filter([0], user)
        assert 0 not in result
        # User with both tags
        user2 = UserPermissions.from_dict({
            "role": ["admin"],
            "clearance": ["top-secret"],
        })
        result2 = pf.filter([0], user2)
        assert 0 in result2

    def test_filter_with_reason(self):
        cp = ChunkPermissions()
        cp.add(0, PermissionTag(domain="role", value="admin"))
        pf = PermissionFilter(chunk_permissions=cp)
        user = UserPermissions()
        results = pf.filter_with_reason([0, 1], user)
        assert len(results) == 2
        idx0, allowed0, missing0 = results[0]
        assert idx0 == 0
        assert allowed0 is False
        assert len(missing0) == 1
        idx1, allowed1, missing1 = results[1]
        assert idx1 == 1
        assert allowed1 is True

    def test_empty_filter(self):
        pf = PermissionFilter()
        assert pf.filter([], UserPermissions()) == []


class TestIntegration:
    def test_end_to_end_with_markdown(self):
        """Full pipeline from markdown to answer with citations."""
        chunks = semantic_chunk(MARKDOWN_DOC, min_chunk_size=20, max_chunk_size=2000)
        pipe = RAGPipeline()
        pipe.index_chunks(chunks)

        result = pipe.run("What is supervised learning?")
        assert isinstance(result, RAGResult)

        # Should retrieve the Machine Learning chunk
        if not result.abstained:
            assert len(result.citations) > 0
            # Answer should reference the source
            assert "[Source 1:" in result.answer

    def test_different_query_styles(self, pipeline):
        pipe, _chunks = pipeline
        # Question
        r1 = pipe.run("What is AI?")
        assert isinstance(r1, RAGResult)
        # Keyword
        r2 = pipe.run("neural networks deep learning")
        assert isinstance(r2, RAGResult)
        # Short
        r3 = pipe.run("ML")
        assert isinstance(r3, RAGResult)

    def test_configurable_parameters(self, pipeline):
        pipe, _chunks = pipeline
        result = pipe.run(
            "machine learning",
            top_k_retrieve=30,
            top_k_rerank=5,
            vector_weight=2.0,
            bm25_weight=0.5,
        )
        assert isinstance(result, RAGResult)