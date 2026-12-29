/**
 * judge.ts — LLM-as-Judge with rubrics, scoring, and calibration.
 *
 * A deterministic in-process judge that simulates an LLM evaluator.
 * In production you would call an actual LLM API; here we use pattern-matching
 * against rubrics so the lab is testable and self-contained.
 */

export interface RubricCriterion {
  /** Name of the dimension (e.g. "clarity", "correctness"). */
  name: string;
  /** Weight in final score (0-1, sum for all criteria should be 1). */
  weight: number;
  /** Keywords that signal a PASS (any match scores 1). */
  passKeywords: string[];
  /** Keywords that signal a FAIL (any match scores 0). */
  failKeywords: string[];
}

export interface ScoringConfig {
  maxScore: number;
  passThreshold: number;
}

export interface Judgment {
  criterion: string;
  score: number;
  weight: number;
  weightedScore: number;
  rationale: string;
}

export interface Evaluation {
  overallScore: number;
  normalizedScore: number;
  passed: boolean;
  judgments: Judgment[];
}

export type CalibrationSample = {
  input: string;
  rubricScores: Record<string, number>;
};

/**
 * Deterministic LLM-as-Judge.
 *
 * Scores each rubric criterion by searching the input for pass/fail keywords.
 * Supports calibration: if you provide gold-standard samples with expected
 * scores, the judge reports calibration error so you can tune rubrics.
 */
export class LLMJudge {
  private criteria: RubricCriterion[];
  private config: ScoringConfig;

  constructor(criteria: RubricCriterion[], config?: Partial<ScoringConfig>) {
    this.criteria = criteria;
    this.config = {
      maxScore: config?.maxScore ?? 10,
      passThreshold: config?.passThreshold ?? 0.7,
    };
    this.validateRubric();
  }

  /** Ensure weights sum to ~1. */
  private validateRubric(): void {
    const total = this.criteria.reduce((s, c) => s + c.weight, 0);
    if (Math.abs(total - 1) > 0.01) {
      console.warn(
        `[LLMJudge] Rubric weights sum to ${total.toFixed(3)}; expected 1.`,
      );
    }
  }

  /**
   * Evaluate a piece of text (e.g. an LLM response) against the rubric.
   */
  evaluate(input: string): Evaluation {
    const lower = input.toLowerCase();
    const judgments: Judgment[] = [];
    let totalWeighted = 0;

    for (const c of this.criteria) {
      const passed = c.passKeywords.some((kw) => lower.includes(kw));
      const failed = c.failKeywords.some((kw) => lower.includes(kw));

      let score: number;
      let rationale: string;
      if (failed && !passed) {
        score = 0;
        rationale = `Failed criterion "${c.name}" — matched fail keywords`;
      } else if (passed && !failed) {
        score = 1;
        rationale = `Passed criterion "${c.name}" — matched pass keywords`;
      } else if (passed && failed) {
        // Ambiguous — penalise slightly
        score = 0.5;
        rationale = `Ambiguous for "${c.name}" — both pass and fail keywords matched`;
      } else {
        // No keywords matched — treat as neutral
        score = 0.5;
        rationale = `No keywords matched for "${c.name}" — neutral score`;
      }

      const weightedScore = score * c.weight * this.config.maxScore;
      totalWeighted += weightedScore;
      judgments.push({ criterion: c.name, score, weight: c.weight, weightedScore, rationale });
    }

    const overallScore = totalWeighted;
    const normalizedScore = overallScore / this.config.maxScore;
    const passed = normalizedScore >= this.config.passThreshold;

    return { overallScore, normalizedScore, passed, judgments };
  }

  /**
   * Calibration: compare judge scores to gold-standard rubric scores.
   * Returns a per-criterion MAE and overall accuracy.
   */
  calibrate(samples: CalibrationSample[]): CalibrationReport {
    const criterionErrors: Record<string, number[]> = {};
    let totalAbsError = 0;
    let totalSamples = 0;
    let correctPassFail = 0;
    let totalDecisions = 0;

    for (const c of this.criteria) {
      criterionErrors[c.name] = [];
    }

    for (const sample of samples) {
      const result = this.evaluate(sample.input);
      const passed = result.passed;

      // Compute ground-truth pass/fail from rubric scores
      const gtTotal = Object.values(sample.rubricScores).reduce((a, b) => a + b, 0);
      const gtNormalized = gtTotal / Object.keys(sample.rubricScores).length;
      const gtPassed = gtNormalized >= this.config.passThreshold;

      if (passed === gtPassed) correctPassFail++;
      totalDecisions++;

      for (const judgment of result.judgments) {
        const gt = sample.rubricScores[judgment.criterion] ?? 0;
        const err = Math.abs(judgment.score - gt);
        criterionErrors[judgment.criterion].push(err);
        totalAbsError += err;
        totalSamples++;
      }
    }

    const perCriterionMAE: Record<string, number> = {};
    for (const [name, errors] of Object.entries(criterionErrors)) {
      perCriterionMAE[name] = errors.length > 0
        ? errors.reduce((a, b) => a + b, 0) / errors.length
        : 0;
    }

    return {
      perCriterionMAE,
      overallMAE: totalSamples > 0 ? totalAbsError / totalSamples : 0,
      passFailAccuracy: totalDecisions > 0
        ? correctPassFail / totalDecisions
        : 0,
      sampleCount: samples.length,
    };
  }

  /** Access rubric criteria (read-only). */
  getCriteria(): readonly RubricCriterion[] {
    return this.criteria;
  }

  getConfig(): Readonly<ScoringConfig> {
    return this.config;
  }
}

export interface CalibrationReport {
  perCriterionMAE: Record<string, number>;
  overallMAE: number;
  passFailAccuracy: number;
  sampleCount: number;
}

// ── Pre-built rubric presets ─────────────────────────────────────

/** Standard QA rubric: correctness + clarity + conciseness. */
export const QA_RUBRIC: RubricCriterion[] = [
  {
    name: "correctness",
    weight: 0.5,
    passKeywords: ["correct", "accurate", "right", "yes", "is"],
    failKeywords: ["incorrect", "wrong", "false", "not", "inaccurate"],
  },
  {
    name: "clarity",
    weight: 0.3,
    passKeywords: ["clear", "explain", "understand", "concise"],
    failKeywords: ["unclear", "confusing", "vague", "wordy"],
  },
  {
    name: "conciseness",
    weight: 0.2,
    passKeywords: ["concise", "brief", "short", "direct"],
    failKeywords: ["verbose", "rambling", "too long", "repetitive"],
  },
];

/** Retrieval quality rubric. */
export const RETRIEVAL_RUBRIC: RubricCriterion[] = [
  {
    name: "relevance",
    weight: 0.6,
    passKeywords: ["relevant", "related", "pertinent", "on-topic"],
    failKeywords: ["irrelevant", "unrelated", "off-topic"],
  },
  {
    name: "coverage",
    weight: 0.4,
    passKeywords: ["covers", "includes", "mentions", "addresses"],
    failKeywords: ["missing", "omits", "lacks", "incomplete"],
  },
];