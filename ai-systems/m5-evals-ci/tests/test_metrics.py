"""Tests for retrieval and generation metric computations.

Every metric function is exercised with:
- Perfect matches
- Partial matches
- No matches
- Edge cases (empty inputs, k=0, tie-breaking)
"""

from __future__ import annotations

import math
import pytest

from src.metrics import (
    recall_at_k,
    precision_at_k,
    mean_reciprocal_rank,
    dcg_at_k,
    ndcg_at_k,
    exact_match,
    f1_score,
    bleu_score,
    rouge_l,
)


# ═══════════════════════════════════════════════════════════════════════════
# Recall@k
# ═══════════════════════════════════════════════════════════════════════════

class TestRecallAtK:
    def test_perfect(self) -> None:
        assert recall_at_k(["a", "b", "c"], {"a", "b", "c"}, k=3) == pytest.approx(1.0)

    def test_partial(self) -> None:
        assert recall_at_k(["a", "b", "d"], {"a", "b", "c"}, k=3) == pytest.approx(2 / 3)

    def test_none_relevant(self) -> None:
        assert recall_at_k(["x", "y", "z"], {"a"}, k=3) == pytest.approx(0.0)

    def test_empty_relevant(self) -> None:
        assert recall_at_k(["a", "b"], set(), k=3) == pytest.approx(0.0)

    def test_k_larger_than_relevant(self) -> None:
        # relevant has 2 docs, k=5 → denominator is min(2, 5) = 2
        assert recall_at_k(["a", "b", "c", "d", "e"], {"a", "b"}, k=5) == pytest.approx(1.0)

    def test_k_zero(self) -> None:
        assert recall_at_k(["a", "b"], {"a"}, k=0) == pytest.approx(0.0)

    def test_duplicates_in_retrieved(self) -> None:
        # duplicates in retrieved don't inflate recall (set intersection)
        assert recall_at_k(["a", "a", "b"], {"a"}, k=3) == pytest.approx(1.0)


# ═══════════════════════════════════════════════════════════════════════════
# Precision@k
# ═══════════════════════════════════════════════════════════════════════════

class TestPrecisionAtK:
    def test_all_relevant(self) -> None:
        assert precision_at_k(["a", "b", "c"], {"a", "b", "c"}, k=3) == pytest.approx(1.0)

    def test_some_relevant(self) -> None:
        assert precision_at_k(["a", "x", "y"], {"a"}, k=3) == pytest.approx(1 / 3)

    def test_none_relevant(self) -> None:
        assert precision_at_k(["x", "y", "z"], {"a"}, k=3) == pytest.approx(0.0)

    def test_k_zero(self) -> None:
        assert precision_at_k(["a", "b"], {"a"}, k=0) == pytest.approx(0.0)

    def test_k_bigger_than_retrieved(self) -> None:
        # Only 2 retrieved, but k=5 → denominator is k=5
        assert precision_at_k(["a", "b"], {"a"}, k=5) == pytest.approx(1 / 5)


# ═══════════════════════════════════════════════════════════════════════════
# Mean Reciprocal Rank
# ═══════════════════════════════════════════════════════════════════════════

class TestMeanReciprocalRank:
    def test_first_doc_relevant(self) -> None:
        assert mean_reciprocal_rank(["a", "b", "c"], {"a"}) == pytest.approx(1.0)

    def test_second_doc_relevant(self) -> None:
        assert mean_reciprocal_rank(["x", "a", "b"], {"a"}) == pytest.approx(1 / 2)

    def test_none_relevant(self) -> None:
        assert mean_reciprocal_rank(["x", "y", "z"], {"a"}) == pytest.approx(0.0)

    def test_last_doc_relevant(self) -> None:
        assert mean_reciprocal_rank(["x", "y", "a"], {"a"}) == pytest.approx(1 / 3)

    def test_empty_retrieved(self) -> None:
        assert mean_reciprocal_rank([], {"a"}) == pytest.approx(0.0)

    def test_multiple_relevant_uses_first(self) -> None:
        assert mean_reciprocal_rank(["b", "a", "c"], {"a", "b"}) == pytest.approx(1.0)


# ═══════════════════════════════════════════════════════════════════════════
# DCG@k
# ═══════════════════════════════════════════════════════════════════════════

class TestDCG:
    def test_all_relevant(self) -> None:
        # rel=[1,1,1], k=3
        expected = 1 / math.log2(2) + 1 / math.log2(3) + 1 / math.log2(4)
        assert dcg_at_k([1, 1, 1], 3) == pytest.approx(expected)

    def test_none_relevant(self) -> None:
        assert dcg_at_k([0, 0, 0], 3) == pytest.approx(0.0)

    def test_k_zero(self) -> None:
        assert dcg_at_k([1, 1, 1], 0) == pytest.approx(0.0)

    def test_partial(self) -> None:
        expected = 1 / math.log2(2) + 0 / math.log2(3) + 1 / math.log2(4)
        assert dcg_at_k([1, 0, 1], 3) == pytest.approx(expected)

    def test_k_larger_than_relevances(self) -> None:
        assert dcg_at_k([1, 0], 5) == pytest.approx(dcg_at_k([1, 0], 2))


# ═══════════════════════════════════════════════════════════════════════════
# NDCG@k
# ═══════════════════════════════════════════════════════════════════════════

class TestNDCG:
    def test_perfect(self) -> None:
        assert ndcg_at_k(["a", "b", "c"], {"a", "b", "c"}, k=3) == pytest.approx(1.0)

    def test_none_relevant(self) -> None:
        assert ndcg_at_k(["x", "y", "z"], {"a"}, k=3) == pytest.approx(0.0)

    def test_partial_binary(self) -> None:
        # retrieved: [a, x, y], relevant: {a, b, c}
        # rel = [1, 0, 0]; ideal = [1, 1, 1]
        score = ndcg_at_k(["a", "x", "y"], {"a", "b", "c"}, k=3, gain="binary")
        # DCG(rel) = 1/log2(2) = 1; DCG(ideal) = 1 + 1/log2(3) + 1/log2(4)
        ideal_dcg = 1 + 1 / math.log2(3) + 1 / math.log2(4)
        assert score == pytest.approx(1.0 / ideal_dcg)

    def test_k_zero(self) -> None:
        assert ndcg_at_k(["a", "b"], {"a"}, k=0) == pytest.approx(0.0)

    def test_linear_gain(self) -> None:
        # gain="linear" gives 1/rank for relevant docs
        score = ndcg_at_k(["a", "b", "x"], {"a", "b"}, k=3, gain="linear")
        assert 0 < score <= 1.0

    def test_unknown_gain(self) -> None:
        with pytest.raises(ValueError, match="Unknown gain scheme"):
            ndcg_at_k(["a"], {"a"}, k=3, gain="exponential")

    def test_no_relevant_docs_returns_one(self) -> None:
        # Ideal DCG is 0, fallback returns 1
        assert ndcg_at_k(["a", "b"], set(), k=3) == pytest.approx(1.0)

    def test_perfect_with_irrelevant_at_end(self) -> None:
        # "x" is not relevant → NDCG < 1.0
        score = ndcg_at_k(["a", "b", "c", "x"], {"a", "b", "c", "d"}, k=4)
        # DCG(rel) = 1 + 1/log2(3) + 1/log2(4) + 0/log2(5)
        # DCG(ideal) = 1 + 1/log2(3) + 1/log2(4) + 1/log2(5)
        expected = (1 + 1 / math.log2(3) + 1 / math.log2(4)) / (
            1 + 1 / math.log2(3) + 1 / math.log2(4) + 1 / math.log2(5)
        )
        assert score == pytest.approx(expected, rel=1e-3)
        assert score < 1.0


# ═══════════════════════════════════════════════════════════════════════════
# Exact Match
# ═══════════════════════════════════════════════════════════════════════════

class TestExactMatch:
    def test_identical(self) -> None:
        assert exact_match("Hello World", "Hello World") == 1.0

    def test_different_case(self) -> None:
        assert exact_match("hello world", "Hello World", normalise=True) == 1.0

    def test_different_case_no_normalise(self) -> None:
        assert exact_match("hello world", "Hello World", normalise=False) == 0.0

    def test_different_content(self) -> None:
        assert exact_match("cat", "dog") == 0.0

    def test_extra_whitespace(self) -> None:
        assert exact_match("hello   world", "hello world") == 1.0

    def test_empty(self) -> None:
        assert exact_match("", "") == 1.0
        assert exact_match("", "a") == 0.0


# ═══════════════════════════════════════════════════════════════════════════
# F1 Score
# ═══════════════════════════════════════════════════════════════════════════

class TestF1:
    def test_identical(self) -> None:
        assert f1_score("the cat sat on the mat", "the cat sat on the mat") == pytest.approx(1.0)

    def test_no_overlap(self) -> None:
        assert f1_score("a b c", "x y z") == pytest.approx(0.0)

    def test_partial(self) -> None:
        # pred: "the cat sat" (3 tokens); ref: "the dog ran" (3 tokens)
        # overlap: {"the"} → precision=1/3, recall=1/3, F1=1/3
        assert f1_score("the cat sat", "the dog ran") == pytest.approx(1 / 3)

    def test_empty_prediction(self) -> None:
        assert f1_score("", "the cat") == pytest.approx(0.0)

    def test_empty_reference(self) -> None:
        assert f1_score("the cat", "") == pytest.approx(0.0)

    def test_prediction_longer(self) -> None:
        score = f1_score("a b c d e", "a b")
        # overlap=2, pred_len=5, ref_len=2 → P=0.4, R=1.0 → F1=0.5714
        assert score == pytest.approx(2 * 0.4 * 1.0 / (0.4 + 1.0))


# ═══════════════════════════════════════════════════════════════════════════
# BLEU Score
# ═══════��═══════════════════════════════════════════════════════════════════

class TestBLEU:
    def test_identical(self) -> None:
        assert bleu_score("the cat sat on the mat", "the cat sat on the mat") == pytest.approx(
            1.0, rel=1e-2
        )

    def test_no_overlap(self) -> None:
        assert bleu_score("a b c", "x y z") == pytest.approx(0.0)

    def test_partial(self) -> None:
        # "the cat sat" vs "the dog ran" — unigrams overlap (only "the")
        # but bigrams don't → BLEU-4 = 0
        assert bleu_score("the cat sat", "the dog ran") == pytest.approx(0.0)

    def test_shorter_prediction(self) -> None:
        # "hello" vs "hello world how are you" — effective_n = 1
        # prec_1 = 1/1, brevity penalty = exp(1-5/1) = exp(-4) ≈ 0.018
        score = bleu_score("hello", "hello world how are you")
        assert 0 < score < 1.0
        assert score == pytest.approx(math.exp(1 - 5), rel=1e-3)

    def test_empty_prediction(self) -> None:
        assert bleu_score("", "hello world") == pytest.approx(0.0)

    def test_max_n_1(self) -> None:
        score = bleu_score("a b c", "a b c", max_n=1)
        assert score == pytest.approx(1.0)

    def test_no_common_ngrams_at_higher_order(self) -> None:
        # "a b a b" vs "a x a x" — unigrams overlap ("a") but bigrams don't
        # With effective_n = min(4, 4, 4) = 4:
        # n=1: pred_ngrams={("a",):2,("b",):2}, ref_ngrams={("a",):2,("x",):2}
        #   clipped = 2, total = 4, prec_1 = 0.5
        # n=2: no common bigrams → prec_2 = 0 → BLEU = 0
        assert bleu_score("a b a b", "a x a x", max_n=2) == pytest.approx(0.0)


# ═══════════════════════════════════════════════════════════════════════════
# ROUGE-L
# ═══════════════════════════════════════════════════════════════════════════

class TestROUGEL:
    def test_identical(self) -> None:
        assert rouge_l("the cat sat on the mat", "the cat sat on the mat") == pytest.approx(
            1.0
        )

    def test_no_overlap(self) -> None:
        assert rouge_l("a b c", "x y z") == pytest.approx(0.0)

    def test_partial(self) -> None:
        # LCS of "the cat sat" and "the dog ran" is "the" (1 token)
        score = rouge_l("the cat sat", "the dog ran")
        assert score == pytest.approx(1 / 3)

    def test_out_of_order(self) -> None:
        # LCS handles order correctly: "cat dog" vs "dog cat" → LCS = 1
        score = rouge_l("cat dog", "dog cat")
        assert score == pytest.approx(0.5)

    def test_empty_prediction(self) -> None:
        assert rouge_l("", "hello world") == pytest.approx(0.0)

    def test_empty_reference(self) -> None:
        assert rouge_l("hello world", "") == pytest.approx(0.0)