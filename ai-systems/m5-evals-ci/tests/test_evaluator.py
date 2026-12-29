"""Tests for the EvalRunner and EvalResult classes.

Uses simple in-process stubs for the retriever and generator so no
external services are needed.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from src.evaluator import EvalRunner, EvalResult
from src.golden_set import GoldenTestCase, SAMPLE_GOLDEN_SET


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------

class StubRetriever:
    """Returns a fixed mapping from query to document list."""

    def __init__(self, mapping: dict[str, list[str]]) -> None:
        self._mapping = mapping

    def __call__(self, query: str, *, top_k: int = 10) -> list[str]:
        return self._mapping.get(query, [])[:top_k]


class StubGenerator:
    """Returns a fixed mapping from prompt to output."""

    def __init__(self, mapping: dict[str, str]) -> None:
        self._mapping = mapping

    def __call__(self, prompt: str) -> str:
        return self._mapping.get(prompt, "")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def perfect_retriever() -> StubRetriever:
    """Returns exactly the expected_doc_ids for each query."""
    mapping = {
        tc.query: list(tc.expected_doc_ids)
        for tc in SAMPLE_GOLDEN_SET
    }
    return StubRetriever(mapping)


@pytest.fixture
def perfect_generator() -> StubGenerator:
    """Returns exactly the expected_answer for each query."""
    mapping = {}
    for tc in SAMPLE_GOLDEN_SET:
        if tc.expected_answer is not None:
            mapping[tc.query] = tc.expected_answer
    return StubGenerator(mapping)


@pytest.fixture
def single_case_golden() -> list[GoldenTestCase]:
    return [
        GoldenTestCase(
            query="What is pip?",
            expected_doc_ids=["doc-pip"],
            expected_answer="pip is a package installer for Python.",
        ),
    ]


# ═══════════════════════════════════════════════════════════════════════════
# EvalRunner tests
# ═══════════════════════════════════════════════════════════════════════════

class TestEvalRunner:
    def test_retrieval_only(self, perfect_retriever: StubRetriever) -> None:
        runner = EvalRunner()
        result = runner.evaluate(
            SAMPLE_GOLDEN_SET[:3],
            retrieve=perfect_retriever,
        )
        assert result.num_cases == 3
        assert result.num_errors == 0
        assert "recall@1" in result.retrieval_scores
        assert "mrr" in result.retrieval_scores
        assert not result.generation_scores  # no generate passed

    def test_generation_only(self, perfect_generator: StubGenerator) -> None:
        runner = EvalRunner()
        result = runner.evaluate(
            SAMPLE_GOLDEN_SET[:3],
            generate=perfect_generator,
        )
        assert result.num_cases == 3
        assert "f1" in result.generation_scores
        assert "bleu" in result.generation_scores
        assert not result.retrieval_scores  # no retrieve passed

    def test_retrieval_and_generation(
        self,
        perfect_retriever: StubRetriever,
        perfect_generator: StubGenerator,
    ) -> None:
        runner = EvalRunner()
        result = runner.evaluate(
            SAMPLE_GOLDEN_SET[:3],
            retrieve=perfect_retriever,
            generate=perfect_generator,
        )
        assert result.num_cases == 3
        assert "recall@1" in result.retrieval_scores
        assert "f1" in result.generation_scores

    def test_perfect_retrieval_scores(self, perfect_retriever: StubRetriever) -> None:
        runner = EvalRunner()
        result = runner.evaluate(
            SAMPLE_GOLDEN_SET[:3],
            retrieve=perfect_retriever,
        )
        # Perfect retrieval → recall@k=1.0, MRR=1.0, NDCG=1.0
        # (precision@k can be <1 when k > number of relevant docs)
        for name, score in result.retrieval_scores.items():
            if name.startswith("recall") or name == "mrr" or name.startswith("ndcg"):
                assert score == pytest.approx(1.0), f"{name} should be 1.0, got {score}"

    def test_perfect_generation_scores(
        self,
        perfect_retriever: StubRetriever,
        perfect_generator: StubGenerator,
    ) -> None:
        runner = EvalRunner()
        result = runner.evaluate(
            SAMPLE_GOLDEN_SET[:3],
            retrieve=perfect_retriever,
            generate=perfect_generator,
        )
        for name, score in result.generation_scores.items():
            assert score == pytest.approx(1.0), f"{name} should be 1.0, got {score}"

    def test_empty_golden_set(self) -> None:
        runner = EvalRunner()
        result = runner.evaluate([], retrieve=StubRetriever({}))
        assert result.num_cases == 0
        assert result.num_errors == 0
        assert result.retrieval_scores == {}

    def test_custom_ks(self, perfect_retriever: StubRetriever) -> None:
        runner = EvalRunner()
        result = runner.evaluate(
            SAMPLE_GOLDEN_SET[:3],
            retrieve=perfect_retriever,
            ks=(2, 5),
        )
        assert "recall@2" in result.retrieval_scores
        assert "recall@5" in result.retrieval_scores
        assert "recall@1" not in result.retrieval_scores
        assert "recall@3" not in result.retrieval_scores

    def test_case_without_expected_answer(self) -> None:
        """Cases without expected_answer should not break generation."""
        cases = [
            GoldenTestCase(
                query="test query",
                expected_doc_ids=["doc-1"],
                expected_answer=None,
            ),
        ]
        runner = EvalRunner()
        result = runner.evaluate(
            cases,
            retrieve=StubRetriever({"test query": ["doc-1"]}),
            generate=StubGenerator({"test query": "some output"}),
        )
        assert result.num_cases == 1
        assert result.num_errors == 0

    def test_retriever_error_handling(self) -> None:
        """Errors in the retriever are captured, not fatal."""
        def broken_retriever(query: str, *, top_k: int = 10) -> list[str]:
            raise RuntimeError("retrieval failed")

        cases = [GoldenTestCase(query="q", expected_doc_ids=["d"])]
        runner = EvalRunner()
        result = runner.evaluate(cases, retrieve=broken_retriever)
        assert result.num_errors == 1
        assert result.per_case[0].error is not None
        assert "retrieval failed" in result.per_case[0].error

    def test_elapsed_time_is_positive(
        self,
        perfect_retriever: StubRetriever,
    ) -> None:
        runner = EvalRunner()
        result = runner.evaluate(SAMPLE_GOLDEN_SET[:2], retrieve=perfect_retriever)
        assert result.elapsed_seconds > 0


# ═══════════════════════════════════════════════════════════════════════════
# EvalResult tests
# ═══════════════════════════════════════════════════════════════════════════

class TestEvalResult:
    def test_summary_contains_metrics(self, perfect_retriever: StubRetriever) -> None:
        runner = EvalRunner()
        result = runner.evaluate(
            SAMPLE_GOLDEN_SET[:2],
            retrieve=perfect_retriever,
        )
        summary = result.summary()
        assert "Evaluation summary" in summary
        assert "recall@1" in summary

    def test_save_and_load_roundtrip(
        self,
        perfect_retriever: StubRetriever,
    ) -> None:
        runner = EvalRunner()
        original = runner.evaluate(
            SAMPLE_GOLDEN_SET[:2],
            retrieve=perfect_retriever,
        )

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            path = f.name
            original.save(path)

        try:
            loaded = EvalResult.load(path)
            assert loaded.num_cases == original.num_cases
            assert loaded.num_errors == original.num_errors
            for key in original.retrieval_scores:
                assert loaded.retrieval_scores[key] == pytest.approx(
                    original.retrieval_scores[key]
                )
            assert len(loaded.per_case) == len(original.per_case)
        finally:
            Path(path).unlink(missing_ok=True)

    def test_metadata_preserved(
        self,
        perfect_retriever: StubRetriever,
    ) -> None:
        runner = EvalRunner()
        result = runner.evaluate(SAMPLE_GOLDEN_SET[:1], retrieve=perfect_retriever)
        result.metadata["commit"] = "abc123"
        assert result.metadata["commit"] == "abc123"


# ═══════════════════════════════════════════════════════════════════════════
# Golden Set utilities
# ═══════════════════════════════════════════════════════════════════════════

class TestGoldenSet:
    def test_sample_set_not_empty(self) -> None:
        assert len(SAMPLE_GOLDEN_SET) > 0

    def test_every_case_has_query_and_doc_ids(self) -> None:
        for tc in SAMPLE_GOLDEN_SET:
            assert tc.query
            assert tc.expected_doc_ids

    def test_relevant_doc_ids_defaults(self) -> None:
        for tc in SAMPLE_GOLDEN_SET:
            assert tc.relevant_doc_ids is not None
            assert tc.relevant_doc_ids == set(tc.expected_doc_ids)

    def test_save_and_load_roundtrip(self) -> None:
        from src.golden_set import save_golden_set, load_golden_set

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            path = f.name
            save_golden_set(SAMPLE_GOLDEN_SET, path)

        try:
            loaded = load_golden_set(path)
            assert len(loaded) == len(SAMPLE_GOLDEN_SET)
            for orig, new in zip(SAMPLE_GOLDEN_SET, loaded):
                assert orig.query == new.query
                assert orig.expected_doc_ids == new.expected_doc_ids
        finally:
            Path(path).unlink(missing_ok=True)