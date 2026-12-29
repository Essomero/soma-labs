// ── Provider router with capability-based model selection and fallback ──

export type ModelCapability =
  | "chat"
  | "structured-output"
  | "function-calling"
  | "vision"
  | "audio"
  | "code-generation"
  | "reasoning"
  | "high-throughput"
  | "low-latency"
  | "large-context";

export interface ModelConfig {
  /** Provider name (e.g., "openai", "anthropic", "google"). */
  provider: string;
  /** Model identifier (e.g., "gpt-4o", "claude-3-opus"). */
  model: string;
  /** Capabilities this model supports. */
  capabilities: ModelCapability[];
  /** Relative cost ranking: 1 = cheapest (preferred), higher = more expensive. */
  costRank?: number;
  /** Relative speed ranking: 1 = fastest, higher = slower. */
  speedRank?: number;
  /** Context window size in tokens. */
  contextWindow?: number;
  /** Optional label for display. */
  label?: string;
}

export interface RouterOptions {
  /** When true, prefer the cheapest matching model. Default: false (prefer fastest). */
  preferCheapest?: boolean;
  /** Minimum capability match score (0-1) to consider a model viable. Default: 0.5. */
  minMatchScore?: number;
}

export interface SelectResult {
  selected: ModelConfig | null;
  /** Score 0-1 for how well the model matched. */
  score: number;
  /** All models that were considered, with their scores. */
  candidates: Array<{ model: ModelConfig; score: number; reason: string }>;
  /** The fallback chain that was explored, in order. */
  fallbackChain: ModelConfig[];
}

export class LLMRouter {
  private models: ModelConfig[] = [];
  private options: Required<RouterOptions>;

  constructor(options?: RouterOptions) {
    this.options = {
      preferCheapest: false,
      minMatchScore: 0.5,
      ...options,
    };
  }

  // ── Model registry ──

  /** Register one or more models with the router. */
  register(...models: ModelConfig[]): this {
    this.models.push(...models);
    return this;
  }

  /** Remove all registered models. */
  clear(): void {
    this.models = [];
  }

  /** Get the list of registered models. */
  listModels(): readonly ModelConfig[] {
    return this.models.map((m) => ({ ...m }));
  }

  /**
   * Select the best model for the required capabilities.
   *
   * @param required - Capabilities that the model MUST support.
   * @param preferred - Capabilities that are nice to have.
   * @returns Selection result with the best model and fallback chain.
   */
  select(
    required: ModelCapability[],
    preferred: ModelCapability[] = [],
  ): SelectResult {
    const requiredSet = new Set(required);
    const preferredSet = new Set(preferred);

    const candidates: Array<{ model: ModelConfig; score: number; reason: string }> = [];
    for (const model of this.models) {
      const capSet = new Set(model.capabilities);

      // Check required capabilities
      const missingRequired = [...requiredSet].filter((c) => !capSet.has(c));
      if (missingRequired.length > 0) {
        candidates.push({
          model: { ...model },
          score: 0,
          reason: `Missing required: ${missingRequired.join(", ")}`,
        });
        continue;
      }

      // Score: ratio of preferred capabilities matched
      let score: number;
      if (preferredSet.size === 0) {
        score = 1;
      } else {
        const matched = [...preferredSet].filter((c) => capSet.has(c)).length;
        score = matched / preferredSet.size;
      }

      // Bonus for context window size
      const ctxBonus = model.contextWindow && model.contextWindow >= 100_000 ? 0.1 : 0;

      // Bonus for cost/speed rank
      const costBonus = model.costRank !== undefined
        ? Math.max(0, 0.1 - (model.costRank - 1) * 0.02)
        : 0;

      const finalScore = Math.min(1, score + ctxBonus + costBonus);

      candidates.push({
        model: { ...model },
        score: finalScore,
        reason: `Matched ${required.length} required + ${[...preferredSet].filter((c) => capSet.has(c)).length}/${preferredSet.size} preferred`,
      });
    }

    // Filter viable candidates
    const viable = candidates.filter((c) => c.score >= this.options.minMatchScore);

    // Sort by score desc, then by cost/speed preference
    viable.sort((a, b) => {
      const scoreDiff = b.score - a.score;
      if (scoreDiff !== 0) return scoreDiff;

      // Tiebreaker: cheaper or faster
      if (this.options.preferCheapest) {
        const aCost = a.model.costRank ?? 999;
        const bCost = b.model.costRank ?? 999;
        return aCost - bCost;
      } else {
        const aSpeed = a.model.speedRank ?? 999;
        const bSpeed = b.model.speedRank ?? 999;
        return aSpeed - bSpeed;
      }
    });

    const selected = viable.length > 0 ? viable[0].model : null;

    // Build fallback chain (all viable, ordered by score)
    const fallbackChain = viable.map((c) => c.model);

    return {
      selected,
      score: selected ? viable[0].score : 0,
      candidates,
      fallbackChain,
    };
  }

  /**
   * Select a model with an automatic fallback: if the primary selection
   * doesn't have a specific capability, try the next candidate.
   * Returns an array of models to try in order.
   */
  selectWithFallback(
    required: ModelCapability[],
    preferred: ModelCapability[] = [],
  ): ModelConfig[] {
    const result = this.select(required, preferred);
    return result.fallbackChain;
  }
}