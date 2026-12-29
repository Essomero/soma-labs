/**
 * regression.ts — Regression detection for CI/CD evaluation pipelines.
 *
 * Stores baselines (expected metric floors) and compares new runs against them.
 * A regression fires when a metric drops below its baseline by more than the
 * allowed tolerance.
 */

export interface BaselineEntry {
  /** Metric name, e.g. "faithfulness", "precision@3". */
  metric: string;
  /** Baseline value (expected minimum). */
  baseline: number;
  /** Absolute tolerance — regression fires if newScore < (baseline - tolerance). */
  tolerance: number;
}

export interface RegressionResult {
  metric: string;
  baseline: number;
  newScore: number;
  toleratedFloor: number;
  regressed: boolean;
  delta: number;
}

export interface RegressionReport {
  results: RegressionResult[];
  anyRegression: boolean;
  summary: string;
}

/**
 * Holds a set of baselines and provides regression checks.
 *
 * Baselines are stored in memory.  In production you would persist to
 * R2 / KV / a database so they survive deploys.
 */
export class RegressionChecker {
  private baselines: Map<string, BaselineEntry> = new Map();

  constructor(entries?: BaselineEntry[]) {
    if (entries) {
      for (const e of entries) {
        this.baselines.set(e.metric, e);
      }
    }
  }

  /** Add or update a baseline. */
  setBaseline(entry: BaselineEntry): void {
    this.baselines.set(entry.metric, entry);
  }

  /** Remove a baseline. */
  removeBaseline(metric: string): boolean {
    return this.baselines.delete(metric);
  }

  /** Get a single baseline entry. */
  getBaseline(metric: string): BaselineEntry | undefined {
    return this.baselines.get(metric);
  }

  /** Get all baselines as an array. */
  getAllBaselines(): BaselineEntry[] {
    return Array.from(this.baselines.values());
  }

  /** Number of tracked baselines. */
  get count(): number {
    return this.baselines.size;
  }

  /**
   * Check whether a set of new scores regresses against stored baselines.
   *
   * Unknown metrics (no baseline) are ignored and do not cause regression.
   */
  check(scores: Record<string, number>): RegressionReport {
    const results: RegressionResult[] = [];

    for (const [metric, entry] of this.baselines) {
      const newScore = scores[metric];
      if (newScore === undefined) {
        // Metric not present in new run — treat as regression
        results.push({
          metric,
          baseline: entry.baseline,
          newScore: NaN,
          toleratedFloor: entry.baseline - entry.tolerance,
          regressed: true,
          delta: NaN,
        });
        continue;
      }

      const toleratedFloor = entry.baseline - entry.tolerance;
      const regressed = newScore < toleratedFloor;
      results.push({
        metric,
        baseline: entry.baseline,
        newScore,
        toleratedFloor,
        regressed,
        delta: newScore - entry.baseline,
      });
    }

    const anyRegression = results.some((r) => r.regressed);
    const regressedCount = results.filter((r) => r.regressed).length;

    let summary: string;
    if (results.length === 0) {
      summary = "No baselines configured — nothing to check.";
    } else if (anyRegression) {
      const list = results
        .filter((r) => r.regressed)
        .map((r) => `${r.metric} (was ${r.baseline.toFixed(3)}, got ${r.newScore.toFixed(3)}, floor ${r.toleratedFloor.toFixed(3)})`)
        .join(", ");
      summary = `REGRESSION DETECTED: ${regressedCount}/${results.length} metric(s) below tolerance — ${list}`;
    } else {
      summary = `All ${results.length} metric(s) meet baselines.`;
    }

    return { results, anyRegression, summary };
  }

  /**
   * Update a baseline to the current score if it is higher (improvement).
   * Returns true if the baseline was updated.
   */
  updateIfImproved(metric: string, newScore: number): boolean {
    const entry = this.baselines.get(metric);
    if (!entry) {
      this.setBaseline({ metric, baseline: newScore, tolerance: 0.05 });
      return true;
    }
    if (newScore > entry.baseline) {
      entry.baseline = newScore;
      return true;
    }
    return false;
  }

  /** Reset all baselines. */
  clear(): void {
    this.baselines.clear();
  }
}

// ── Preset baselines for common eval scenarios ───────────────────

/** Default tolerances for retrieval metrics (absolute). */
export const RETRIEVAL_BASELINES: BaselineEntry[] = [
  { metric: "recall@3", baseline: 0.6, tolerance: 0.1 },
  { metric: "precision@3", baseline: 0.5, tolerance: 0.1 },
  { metric: "MRR", baseline: 0.7, tolerance: 0.1 },
  { metric: "NDCG", baseline: 0.7, tolerance: 0.1 },
];

/** Default tolerances for content evaluation metrics. */
export const CONTENT_BASELINES: BaselineEntry[] = [
  { metric: "faithfulness", baseline: 0.8, tolerance: 0.1 },
  { metric: "completeness", baseline: 0.7, tolerance: 0.1 },
];

/** Full eval baseline set. */
export const DEFAULT_BASELINES: BaselineEntry[] = [
  ...RETRIEVAL_BASELINES,
  ...CONTENT_BASELINES,
];