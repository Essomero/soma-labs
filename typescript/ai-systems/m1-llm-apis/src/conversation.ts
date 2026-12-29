// ── Conversation state with turn management, compaction, and token estimation ──

export interface Message {
  role: "system" | "user" | "assistant";
  content: string;
}

export interface ConversationOptions {
  /** Token budget for the context window (default: 128_000 for most LLMs). */
  contextWindow?: number;
  /** Rough tokens per character estimate (default: 0.25 ≈ 4 chars/token). */
  charsPerToken?: number;
  /** Number of most-recent turns to keep during compaction (default: 10). */
  keepRecentTurns?: number;
  /** Whether to always keep the system message (default: true). */
  preserveSystem?: boolean;
}

const DEFAULT_OPTIONS: Required<ConversationOptions> = {
  contextWindow: 128_000,
  charsPerToken: 0.25,
  keepRecentTurns: 10,
  preserveSystem: true,
};

export class ConversationState {
  private messages: Message[] = [];
  private options: Required<ConversationOptions>;

  constructor(options?: ConversationOptions) {
    this.options = { ...DEFAULT_OPTIONS, ...options };
    this.messages = [];
    this.estimateTokens = this.estimateTokens.bind(this);
    this.compact = this.compact.bind(this);
    this.toMessages = this.toMessages.bind(this);
  }

  // ── Token estimation ──

  /**
   * Estimate token count for a text string.
   * Uses the configured `charsPerToken` heuristic.
   * Non-ASCII characters (CJK, emoji) are weighted at ~1.5×.
   */
  estimateTokens(text: string): number {
    if (text.length === 0) return 0;
    let asciiCount = 0;
    let nonAsciiCount = 0;
    for (const ch of text) {
      if (ch.charCodeAt(0) <= 127) asciiCount += ch.length;
      else nonAsciiCount += ch.length;
    }
    // Non-ASCII characters are more token-dense (~1.5 chars per token vs ~4)
    const effectiveChars = asciiCount + nonAsciiCount * 2.7;
    return Math.max(1, Math.ceil(effectiveChars * this.options.charsPerToken));
  }

  /**
   * Estimate total tokens across all stored messages.
   * Includes a per-message overhead (role markers, formatting).
   */
  estimateTotalTokens(): number {
    let total = 0;
    for (const msg of this.messages) {
      total += this.estimateTokens(msg.content);
      // overhead for role label, formatting tokens
      total += 4;
    }
    return total;
  }

  // ── Turn management ──

  /** Add a message (turn) to the conversation. */
  addTurn(role: Message["role"], content: string): this {
    this.messages.push({ role, content });
    return this;
  }

  /** Add a system message (replaces existing system messages if any). */
  setSystem(content: string): this {
    // Remove existing system messages
    this.messages = this.messages.filter((m) => m.role !== "system");
    this.messages.unshift({ role: "system", content });
    return this;
  }

  /** Get the raw message list (immutable snapshot). */
  toMessages(): readonly Message[] {
    return this.messages.map((m) => ({ ...m }));
  }

  /** Number of stored turns (messages). */
  get turnCount(): number {
    return this.messages.length;
  }

  // ── Compaction ──

  /**
   * Compact the conversation to fit within the context window.
   * Strategy: keep the system prompt + the N most recent turns.
   * If those still exceed the context window, progressively drop
   * the oldest assistant/user pairs until it fits.
   *
   * Returns the number of turns removed.
   */
  compact(): number {
    const removed = this.messages.length - this.trimToBudget().length;
    this.messages = this.trimToBudget();
    return removed;
  }

  private trimToBudget(): Message[] {
    const { preserveSystem, keepRecentTurns, contextWindow } = this.options;

    // Separate system message(s)
    const systemMessages: Message[] = [];
    const nonSystem: Message[] = [];
    for (const m of this.messages) {
      if (preserveSystem && m.role === "system") {
        systemMessages.push(m);
      } else {
        nonSystem.push(m);
      }
    }

    // If non-system messages alone exceed budget, keep only recent turns
    let candidate: Message[];
    if (this.tokensOf(systemMessages) + this.tokensOf(nonSystem) <= contextWindow) {
      return this.messages; // fits as-is
    }

    // Sliding window: keep the system + last `keepRecentTurns`
    const recent = nonSystem.slice(-keepRecentTurns * 2); // each turn = user+assistant
    candidate = [...systemMessages, ...recent];

    // If still over budget, drop oldest pairs until it fits
    while (this.tokensOf(candidate) > contextWindow && candidate.length > systemMessages.length + 1) {
      // Find the first non-system message and drop it
      const firstNonSystemIdx = candidate.findIndex((m) => !(preserveSystem && m.role === "system"));
      if (firstNonSystemIdx === -1) break;
      candidate.splice(firstNonSystemIdx, 1);
    }

    return candidate;
  }

  private tokensOf(msgs: Message[]): number {
    let t = 0;
    for (const m of msgs) {
      t += this.estimateTokens(m.content) + 4;
    }
    return t;
  }

  // ── Helpers ──

  /** Visualize the conversation cost multiplier relative to a single-turn exchange. */
  costMultiplier(turns: number): number {
    if (turns <= 0) return 1;
    // Each new turn includes the full history in the prompt.
    // Cost ≈ sum_{i=1}^{turns} (1 + 2*(i-1)) tokens sent per turn
    // Roughly: O(n²) growth.
    let cumulativeTokens = 0;
    for (let i = 1; i <= turns; i++) {
      cumulativeTokens += 1 + 2 * (i - 1);
    }
    return cumulativeTokens / 1; // relative to 1 turn
  }

  /** Reset conversation. */
  clear(): void {
    this.messages = [];
  }

  /** Get current options (read-only). */
  getOptions(): Readonly<Required<ConversationOptions>> {
    return { ...this.options };
  }
}