/**
 * metrics.ts — Ranking & content evaluation metrics for AI Systems.
 *
 * Covers:
 *   recallAtK, precisionAtK  — retrieval quality
 *   MRR, NDCG               — ranking quality
 *   faithfulness             — claims grounded in source context
 *   completeness             — context covers required information
 */

// ── Ranking Metrics ──────────────────────────────────────────────

/** Fraction of truly-relevant items found in the top-k of a retrieval. */
export function recallAtK(
  relevantItems: Set<string>,
  retrievedItems: readonly string[],
  k: number,
): number {
  if (relevantItems.size === 0) return 0;
  const topK = retrievedItems.slice(0, k);
  const hits = topK.filter((item) => relevantItems.has(item)).length;
  return hits / relevantItems.size;
}

/** Fraction of the top-k results that are relevant. */
export function precisionAtK(
  relevantItems: Set<string>,
  retrievedItems: readonly string[],
  k: number,
): number {
  if (k <= 0) return 0;
  const topK = retrievedItems.slice(0, k);
  const hits = topK.filter((item) => relevantItems.has(item)).length;
  return hits / k;
}

/**
 * Mean Reciprocal Rank — the average of 1/rank for each query's first relevant hit.
 * `relevanceScores[i]` = rank of first relevant hit (1-based), or 0 if none found.
 */
export function MRR(relevanceScores: readonly number[]): number {
  if (relevanceScores.length === 0) return 0;
  const sum = relevanceScores.reduce(
    (acc, rank) => acc + (rank > 0 ? 1 / rank : 0),
    0,
  );
  return sum / relevanceScores.length;
}

/**
 * Normalised Discounted Cumulative Gain @ k.
 * `relevanceScores` — graded relevance (>= 0); higher is more relevant.
 */
export function NDCG(
  relevanceScores: readonly number[],
  k?: number,
): number {
  const depth = k ?? relevanceScores.length;
  const actual = relevanceScores.slice(0, depth);
  const ideal = [...actual].sort((a, b) => b - a);

  function dcg(scores: number[]): number {
    return scores.reduce(
      (acc, rel, i) => acc + (rel / Math.log2(i + 2)),
      0,
    );
  }

  const dcgActual = dcg(actual);
  const dcgIdeal = dcg(ideal);
  return dcgIdeal > 0 ? dcgActual / dcgIdeal : 0;
}

// ── Content Evaluation Metrics ───────────────────────────────────

/**
 * Faithfulness — fraction of claims that are directly supported by the provided context.
 *
 * Each claim is a string.  A claim is "supported" if the context (concatenated) contains
 * its core text as a substring (a proxy; in production you'd use NLI or an LLM judge).
 */
export function faithfulness(
  claims: readonly string[],
  context: readonly string[],
): number {
  if (claims.length === 0) return 1; // vacuously faithful
  const corpus = context.join(" ").toLowerCase();
  const supported = claims.filter((c) => corpus.includes(c.toLowerCase())).length;
  return supported / claims.length;
}

/**
 * Completeness — fraction of required information items that appear in the generated context.
 *
 * `requiredInfo` — list of concepts/facts that should appear.
 * `generatedContent` — the output to evaluate.
 */
export function completeness(
  requiredInfo: readonly string[],
  generatedContent: readonly string[],
): number {
  if (requiredInfo.length === 0) return 1;
  const output = generatedContent.join(" ").toLowerCase();
  const covered = requiredInfo.filter((info) =>
    output.includes(info.toLowerCase())
  ).length;
  return covered / requiredInfo.length;
}

// ── Convenience aggregator ───────────────────────────────────────

export interface EvaluationResult {
  recallAtK: number;
  precisionAtK: number;
  MRR: number;
  NDCG: number;
  faithfulness: number;
  completeness: number;
}

export function evaluateAll(params: {
  relevantItems: Set<string>;
  retrievedItems: readonly string[];
  rankScores: readonly number[];
  k: number;
  claims: readonly string[];
  context: readonly string[];
  requiredInfo: readonly string[];
  generatedContent: readonly string[];
}): EvaluationResult {
  return {
    recallAtK: recallAtK(params.relevantItems, params.retrievedItems, params.k),
    precisionAtK: precisionAtK(params.relevantItems, params.retrievedItems, params.k),
    MRR: MRR(params.rankScores),
    NDCG: NDCG(params.rankScores),
    faithfulness: faithfulness(params.claims, params.context),
    completeness: completeness(params.requiredInfo, params.generatedContent),
  };
}