"""Eval runner: computes all metrics against a golden set.

Usage
-----
    from src.evaluator import EvalRunner, EvalResult
    from src.golden_set import SAMPLE_GOLDEN_SET

    runner = EvalRunner()
    result = runner.evaluate(SAMPLE_GOLDEN_SET, retrieve=my_retriever)

    print(result.summary())
    result.save("eval-results.json")
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Protocol

from src.golden_set import GoldenTestCase
from src.metrics import (
    recall_at_k,
    precision_at_k,
    mean_reciprocal_rank,
    ndcg_at_k,
    exact_match,
    f1_score,
    bleu_score,
    rouge_l,
)


# ---------------------------------------------------------------------------
# Protocols
# ---------------------------------------------------------------------------

class Retriever(Protocol):
    """A callable that returns a ranked list of document IDs for a query."""

    def __call__(self, query: str, *, top_k: int = 10) -> list[str]:
        ...


class Generator(Protocol):
    """A callable that produces text for a prompt."""

    def __call__(self, prompt: str) -> str:
        ...


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------


@dataclass
class CaseResult:
    """Metrics for a single test case."""

    query: str
    retrieval_scores: dict[str, float] = field(default_factory=dict)
    generation_scores: dict[str, float] = field(default_factory=dict)
    error: str | None = None


@dataclass
class EvalResult:
    """Aggregated evaluation results across a golden set."""

    retrieval_scores: dict[str, float]  # metric name → mean value
    generation_scores: dict[str, float]
    per_case: list[CaseResult]
    num_cases: int
    num_errors: int
    elapsed_seconds: float
    metadata: dict[str, str] = field(default_factory=dict)

    def summary(self) -> str:
        """Return a human-readable summary of results."""
        lines = [
            f"Evaluation summary — {self.num_cases} cases, "
            f"{self.num_errors} errors, "
            f"{self.elapsed_seconds:.2f}s",
            "",
            "Retrieval:",
        ]
        for name, val in sorted(self.retrieval_scores.items()):
            lines.append(f"  {name}: {val:.4f}")

        if self.generation_scores:
            lines.append("")
            lines.append("Generation:")
            for name, val in sorted(self.generation_scores.items()):
                lines.append(f"  {name}: {val:.4f}")

        return "\n".join(lines)

    def save(self, path: str | Path) -> None:
        """Write results to a JSON file."""
        with Path(path).open("w") as f:
            json.dump(asdict(self), f, indent=2)

    @classmethod
    def load(cls, path: str | Path) -> EvalResult:
        """Load results from a JSON file."""
        with Path(path).open() as f:
            data = json.load(f)
        # Reconstruct per-case from dict
        data["per_case"] = [CaseResult(**c) for c in data["per_case"]]
        return cls(**data)


# ---------------------------------------------------------------------------
# Eval runner
# ---------------------------------------------------------------------------


class EvalRunner:
    """Runs a golden set through a retriever (and optionally a generator).

    Typical usage::

        runner = EvalRunner()
        result = runner.evaluate(
            golden_set,
            retrieve=my_retriever,
            generate=my_generator,
            ks=(1, 3, 5, 10),
        )
    """

    def __init__(self) -> None:
        self._start: float = 0.0

    def evaluate(
        self,
        golden_set: list[GoldenTestCase],
        *,
        retrieve: Retriever | None = None,
        generate: Generator | None = None,
        ks: tuple[int, ...] = (1, 3, 5, 10),
    ) -> EvalResult:
        """Evaluate the golden set.

        Parameters
        ----------
        golden_set : list[GoldenTestCase]
            Ground-truth test cases.
        retrieve : Retriever | None
            Callable that takes ``(query, top_k=…)`` and returns a list
            of doc IDs.  When None, retrieval metrics are skipped.
        generate : Generator | None
            Callable that takes a prompt and returns text.  When None,
            generation metrics are skipped.
        ks : tuple[int, ...]
            Cut-off ranks for recall@k, precision@k, and NDCG@k.

        Returns
        -------
        EvalResult
            Aggregated scores.
        """
        self._start = time.perf_counter()
        per_case: list[CaseResult] = []
        num_errors = 0
        max_k = max(ks)

        for tc in golden_set:
            case_result = CaseResult(query=tc.query)
            try:
                if retrieve is not None:
                    docs = retrieve(tc.query, top_k=max_k)
                    case_result.retrieval_scores = self._compute_retrieval(
                        docs, tc.relevant_doc_ids or set(tc.expected_doc_ids), ks,
                    )

                if generate is not None and tc.expected_answer is not None:
                    output = generate(tc.query)
                    case_result.generation_scores = self._compute_generation(
                        output, tc.expected_answer,
                    )
            except Exception as exc:
                case_result.error = str(exc)
                num_errors += 1

            per_case.append(case_result)

        elapsed = time.perf_counter() - self._start

        # Aggregate
        ret_agg: dict[str, list[float]] = {}
        gen_agg: dict[str, list[float]] = {}
        for cr in per_case:
            for k, v in cr.retrieval_scores.items():
                ret_agg.setdefault(k, []).append(v)
            for k, v in cr.generation_scores.items():
                gen_agg.setdefault(k, []).append(v)

        ret_mean = {k: _mean(v) for k, v in ret_agg.items()}
        gen_mean = {k: _mean(v) for k, v in gen_agg.items()}

        return EvalResult(
            retrieval_scores=ret_mean,
            generation_scores=gen_mean,
            per_case=per_case,
            num_cases=len(golden_set),
            num_errors=num_errors,
            elapsed_seconds=elapsed,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _compute_retrieval(
        self,
        docs: list[str],
        relevant: set[str],
        ks: tuple[int, ...],
    ) -> dict[str, float]:
        scores: dict[str, float] = {}
        for k in ks:
            scores[f"recall@{k}"] = recall_at_k(docs, relevant, k)
            scores[f"precision@{k}"] = precision_at_k(docs, relevant, k)
            scores[f"ndcg@{k}"] = ndcg_at_k(docs, relevant, k)
        scores["mrr"] = mean_reciprocal_rank(docs, relevant)
        return scores

    def _compute_generation(
        self,
        output: str,
        expected: str,
    ) -> dict[str, float]:
        return {
            "exact_match": exact_match(output, expected),
            "f1": f1_score(output, expected),
            "bleu": bleu_score(output, expected),
            "rouge_l": rouge_l(output, expected),
        }


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0