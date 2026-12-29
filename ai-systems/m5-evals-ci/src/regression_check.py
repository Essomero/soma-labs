"""Regression detection: compare a new eval run against a baseline.

A regression check loads a baseline ``EvalResult`` (from a previous run
or a pinned "good" run), compares per-metric values against it, and
reports any metric that has degraded beyond a configurable threshold.

Usage
-----
    from src.evaluator import EvalResult
    from src.regression_check import RegressionChecker, RegressionReport

    baseline = EvalResult.load("baseline.json")
    current = EvalResult.load("current.json")

    checker = RegressionChecker(tolerance=0.05)
    report = checker.check(baseline, current)
    print(report.summary())

    if report.has_regressions:
        print("REGRESSION DETECTED — failing CI step")
        exit(1)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from src.evaluator import EvalResult


@dataclass
class RegressionEntry:
    """One metric that changed beyond tolerance."""

    metric: str
    baseline: float
    current: float
    delta: float
    direction: Literal["improved", "regressed", "unchanged"]
    kind: Literal["retrieval", "generation"]

    @property
    def pct_change(self) -> float:
        if self.baseline == 0.0:
            return math.inf if self.current != 0 else 0.0
        return (self.current - self.baseline) / abs(self.baseline) * 100


@dataclass
class RegressionReport:
    """Full regression report for a single eval comparison."""

    entries: list[RegressionEntry] = field(default_factory=list)
    num_regressions: int = 0
    num_improvements: int = 0
    num_unchanged: int = 0

    @property
    def has_regressions(self) -> bool:
        return self.num_regressions > 0

    def summary(self) -> str:
        """Return a human-readable regression report."""
        lines = [
            "Regression Report",
            "━━━━━━━━━━━━━━━",
            f"  Regressed:  {self.num_regressions}",
            f"  Improved:   {self.num_improvements}",
            f"  Unchanged:  {self.num_unchanged}",
            "",
        ]
        if not self.entries:
            lines.append("  (no metrics to compare)")
            return "\n".join(lines)

        lines.append("  Details:")
        for e in self.entries:
            symbol = "🟢" if e.direction == "improved" else (
                "🔴" if e.direction == "regressed" else "⚪"
            )
            lines.append(
                f"    {symbol} {e.metric:<20s}  "
                f"{e.baseline:.4f} → {e.current:.4f}  "
                f"({e.delta:+.4f}, {e.pct_change:+.1f}%)"
            )
        return "\n".join(lines)


class RegressionChecker:
    """Compare current eval results against a baseline.

    Parameters
    ----------
    tolerance : float
        Maximum absolute delta before a metric is flagged as a regression.
        Default 0.05 (5 percentage points for 0‑1 metrics).
    """

    def __init__(self, tolerance: float = 0.05) -> None:
        if tolerance < 0:
            raise ValueError("tolerance must be non-negative")
        self.tolerance = tolerance

    def check(
        self,
        baseline: EvalResult,
        current: EvalResult,
    ) -> RegressionReport:
        """Compare current results to baseline.

        Returns
        -------
        RegressionReport
        """
        report = RegressionReport()

        all_metrics: list[tuple[str, float, float, str]] = []
        for key, b_val in baseline.retrieval_scores.items():
            c_val = current.retrieval_scores.get(key, b_val)
            all_metrics.append((key, b_val, c_val, "retrieval"))
        for key, b_val in baseline.generation_scores.items():
            c_val = current.generation_scores.get(key, b_val)
            all_metrics.append((key, b_val, c_val, "generation"))

        for metric, b_val, c_val, kind in all_metrics:
            delta = c_val - b_val
            if abs(delta) <= self.tolerance:
                direction: Literal["improved", "regressed", "unchanged"] = "unchanged"
                report.num_unchanged += 1
            elif delta > 0:
                direction = "improved"
                report.num_improvements += 1
            else:
                direction = "regressed"
                report.num_regressions += 1

            report.entries.append(
                RegressionEntry(
                    metric=metric,
                    baseline=b_val,
                    current=c_val,
                    delta=delta,
                    direction=direction,
                    kind=kind,  # type: ignore[arg-type]
                )
            )

        return report

    def check_and_exit(
        self,
        baseline: EvalResult,
        current: EvalResult,
    ) -> RegressionReport:
        """Same as ``check()`` but raises ``RegressionError`` on failure.

        This is the CI-friendly entry point.
        """
        report = self.check(baseline, current)
        if report.has_regressions:
            raise RegressionError(report)
        return report


class RegressionError(Exception):
    """Raised when a regression check detects a degradation."""

    def __init__(self, report: RegressionReport) -> None:
        self.report = report
        super().__init__(report.summary())