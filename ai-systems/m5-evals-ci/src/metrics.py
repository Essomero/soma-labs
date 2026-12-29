"""Retrieval and generation metrics for AI system evaluation.

Retrieval metrics
-----------------
- ``recall_at_k`` — fraction of relevant docs in top-k results
- ``precision_at_k`` — fraction of top-k results that are relevant
- ``mean_reciprocal_rank`` (MRR) — inverse rank of first relevant doc
- ``ndcg_at_k`` — Normalised Discounted Cumulative Gain

Generation metrics
------------------
- ``exact_match`` — exact string equality (normalised)
- ``f1_score`` — token-level F1 between prediction and reference
- ``bleu_score`` — n-gram precision with brevity penalty (simplified)
- ``rouge_l`` — longest common subsequence F1
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Sequence


# ═══════════════════════════════════════════════════════════════════════════
# Retrieval metrics
# ═══════════════════════════════════════════════════════════════════════════


def recall_at_k(
    retrieved: Sequence[str],
    relevant: set[str],
    k: int,
) -> float:
    """Recall@k: fraction of relevant documents found in top-k results.

    Parameters
    ----------
    retrieved : Sequence[str]
        Ranked list of retrieved document IDs (best first).
    relevant : set[str]
        Set of all relevant document IDs for the query.
    k : int
        Cut-off rank.

    Returns
    -------
    float
        ``|relevant ∩ top-k| / min(|relevant|, k)``, clipped to [0, 1].
        Returns 0 when ``relevant`` is empty or ``k <= 0``.
    """
    if not relevant or k <= 0:
        return 0.0
    top_k = set(retrieved[:k])
    hits = len(top_k & relevant)
    return hits / min(len(relevant), k)


def precision_at_k(
    retrieved: Sequence[str],
    relevant: set[str],
    k: int,
) -> float:
    """Precision@k: fraction of top-k results that are relevant.

    Returns
    -------
    float
        ``|relevant ∩ top-k| / k``.  Returns 0 when ``k == 0``.
    """
    if k <= 0:
        return 0.0
    top_k = set(retrieved[:k])
    hits = len(top_k & relevant)
    return hits / k


def mean_reciprocal_rank(
    retrieved: Sequence[str],
    relevant: set[str],
) -> float:
    """MRR: reciprocal rank of the first relevant document.

    Returns
    -------
    float
        1 / rank_of_first_relevant.  Returns 0 when no relevant doc is found.
    """
    for rank, doc_id in enumerate(retrieved, start=1):
        if doc_id in relevant:
            return 1.0 / rank
    return 0.0


def dcg_at_k(
    relevances: Sequence[float],
    k: int,
) -> float:
    """Discounted Cumulative Gain at k.

    Uses the common formulation ``rel_i / log2(i + 1)``.

    Parameters
    ----------
    relevances : Sequence[float]
        Relevance scores in ranked order.
    k : int
        Cut-off rank.

    Returns
    -------
    float
        DCG@k.
    """
    relevances = list(relevances[:k])
    if not relevances:
        return 0.0
    return sum(
        rel / math.log2(i + 2)  # i is 0‑based → log2(i + 2) = log2(rank + 1)
        for i, rel in enumerate(relevances)
    )


def ndcg_at_k(
    retrieved: Sequence[str],
    relevant: set[str],
    k: int,
    *,
    gain: str = "binary",
) -> float:
    """Normalised Discounted Cumulative Gain at k.

    Parameters
    ----------
    retrieved : Sequence[str]
        Ranked list of retrieved document IDs.
    relevant : set[str]
        Set of all relevant document IDs for the query.
    k : int
        Cut-off rank.
    gain : str
        ``"binary"`` — 1 if doc is relevant else 0 (default).
        ``"linear"`` — 1 / rank if relevant else 0 (gives more credit
        to higher ranks).

    Returns
    -------
    float
        NDCG@k, normalised to [0, 1].  Returns 1 when ideal DCG is 0.
    """
    if k <= 0:
        return 0.0

    top_k = list(retrieved[:k])

    if gain == "binary":
        rel: list[float] = [1.0 if d in relevant else 0.0 for d in top_k]
        ideal_rel = [1.0] * min(len(relevant), k) + [0.0] * max(0, k - len(relevant))
    elif gain == "linear":
        rel = [
            1.0 / (i + 1) if d in relevant else 0.0
            for i, d in enumerate(top_k)
        ]
        ideal_rel = [
            1.0 / (i + 1) if i < len(relevant) else 0.0
            for i in range(k)
        ]
    else:
        raise ValueError(f"Unknown gain scheme: {gain!r}")

    actual = dcg_at_k(rel, k)
    ideal = dcg_at_k(ideal_rel, k)
    if ideal == 0.0:
        return 1.0
    return actual / ideal


# ═══════════════════════════════════════════════════════════════════════════
# Generation metrics
# ═══════════════════════════════════════════════════════════════════════════


def _normalise(text: str) -> str:
    """Lower-case, strip, and collapse whitespace."""
    import re
    text = text.lower().strip()
    return re.sub(r"\s+", " ", text)


def _tokenise(text: str) -> list[str]:
    """Split into lower-cased tokens."""
    return _normalise(text).split()


def exact_match(
    prediction: str,
    reference: str,
    *,
    normalise: bool = True,
) -> float:
    """Exact match score (1.0 if equal, 0.0 otherwise).

    When ``normalise=True`` (default) both strings are lower-cased and
    whitespace-collapsed before comparison.
    """
    if normalise:
        prediction = _normalise(prediction)
        reference = _normalise(reference)
    return 1.0 if prediction == reference else 0.0


def f1_score(
    prediction: str,
    reference: str,
) -> float:
    """Token-level F1 score between prediction and reference.

    Computes precision, recall, and F1 based on token overlap.
    """
    pred_tokens = _tokenise(prediction)
    ref_tokens = _tokenise(reference)

    pred_counter = Counter(pred_tokens)
    ref_counter = Counter(ref_tokens)

    overlap = sum((pred_counter & ref_counter).values())
    if overlap == 0:
        return 0.0

    precision = overlap / len(pred_tokens)
    recall = overlap / len(ref_tokens)
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def bleu_score(
    prediction: str,
    reference: str,
    *,
    max_n: int = 4,
) -> float:
    """Simplified BLEU score (n-gram precision with brevity penalty).

    The effective n-gram order is clamped to the length of the shorter
    of the prediction and reference, so short outputs don't
    automatically score zero.

    Parameters
    ----------
    prediction : str
        System output.
    reference : str
        Ground-truth reference.
    max_n : int
        Maximum n-gram order (default 4).

    Returns
    -------
    float
        BLEU score in [0, 1].
    """
    pred_tokens = _tokenise(prediction)
    ref_tokens = _tokenise(reference)

    pred_len = len(pred_tokens)
    ref_len = len(ref_tokens)

    if pred_len == 0:
        return 0.0

    # Clamp max_n to the shorter length so n‑grams can actually form
    effective_n = min(max_n, pred_len, ref_len)
    if effective_n == 0:
        return 0.0

    # Brevity penalty
    bp = math.exp(1 - ref_len / pred_len) if pred_len < ref_len else 1.0

    # Geometric mean of clipped n-gram precisions
    log_prec = 0.0
    for n in range(1, effective_n + 1):
        pred_ngrams = Counter(
            tuple(pred_tokens[i:i + n])
            for i in range(pred_len - n + 1)
        )
        ref_ngrams = Counter(
            tuple(ref_tokens[i:i + n])
            for i in range(ref_len - n + 1)
        )

        clipped = sum((pred_ngrams & ref_ngrams).values())
        total = sum(pred_ngrams.values())

        if total == 0:
            return 0.0
        prec_n = clipped / total
        if prec_n == 0:
            return 0.0
        log_prec += math.log(prec_n)

    avg_log_prec = log_prec / effective_n
    return bp * math.exp(avg_log_prec)


def _lcs_length(a: list[str], b: list[str]) -> int:
    """Length of the longest common subsequence (DP)."""
    m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if a[i - 1] == b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[m][n]


def rouge_l(
    prediction: str,
    reference: str,
) -> float:
    """ROUGE-L: longest common subsequence F1.

    Measures the longest sequence of tokens that appears in both
    prediction and reference (preserving order, not necessarily
    contiguous).
    """
    pred_tokens = _tokenise(prediction)
    ref_tokens = _tokenise(reference)

    if not ref_tokens or not pred_tokens:
        return 0.0

    lcs = _lcs_length(pred_tokens, ref_tokens)
    precision = lcs / len(pred_tokens)
    recall = lcs / len(ref_tokens)

    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)