/**
 * agent-loop.ts — Bounded Agent Loop
 *
 * The central abstraction for Module 3: an agentic loop that separates
 * proposal from execution, observes its own results, and terminates
 * under bounded conditions.
 *
 * Concepts illustrated:
 *   - Bounded iteration: maxSteps, maxTokens, convergence check
 *   - Phase distinction: propose → approve → execute → observe → reflect
 *   - Human-in-the-loop: an approval gate between proposal and execution
 *   - Error recovery: structured errors trigger retry, abort, or escalate
 */

import { ApprovalGate } from "./approval.ts";
import { ErrorRecoveryHandler, ToolError } from "./errors.ts";

// ─── Configuration ───────────────────────────────────────────────────────────

/** Error strategy when a tool execution fails */
export type ErrorStrategy = "retry" | "abort" | "escalate";

/** Configuration for the bounded agent loop */
export interface AgentConfig {
  /** Maximum number of propose-execute cycles */
  maxSteps: number;
  /** Maximum total tokens (estimate: characters / 4) allowed across the run */
  maxTokens: number;
  /** Whether to pause for human approval between proposal and execution */
  humanInLoop: boolean;
  /** How to handle tool execution errors */
  errorStrategy: ErrorStrategy;
  /** Model identifier (informational / for routing) */
  model: string;
}

// ─── Agent Phase ─────────────────────────────────────────────────────────────

/**
 * The distinct phases of one agentic cycle.
 *
 *   propose  →  approve  →  execute  →  observe  →  reflect  →  propose (next)
 *                                                              →  terminate
 */
export enum AgentPhase {
  Idle = "idle",
  Propose = "propose",
  Approve = "approve",
  Execute = "execute",
  Observe = "observe",
  Reflect = "reflect",
  Done = "done",
  Error = "error",
}

// ─── Agent State ─────────────────────────────────────────────────────────────

/** Runtime state of the agent loop */
export interface AgentState {
  /** Current phase the loop is in */
  phase: AgentPhase;
  /** Which iteration (0-based) this state belongs to */
  step: number;
  /** The most recent proposal text (if any) */
  proposal: string | null;
  /** The most recent execution result (if any) */
  result: unknown | null;
  /** Structured error from the last failed execution (if any) */
  error: ToolError | null;
  /** Human-readable transcript of everything that happened */
  history: string[];
  /** Whether the loop has decided to terminate */
  done: boolean;
  /** Explanation of why the loop terminated (if done) */
  terminationReason: string | null;
  /** Running token estimate */
  totalTokens: number;
}

// ─── Utility ─────────────────────────────────────────────────────────────────

/** Rough token estimate: ~4 characters per token */
export function estimateTokens(text: string): number {
  return Math.ceil(text.length / 4);
}

// ─── Defaults ────────────────────────────────────────────────────────────────

export const DEFAULT_CONFIG: AgentConfig = {
  maxSteps: 5,
  maxTokens: 4096,
  humanInLoop: false,
  errorStrategy: "retry",
  model: "gpt-4",
};

export function createInitialState(): AgentState {
  return {
    phase: AgentPhase.Idle,
    step: 0,
    proposal: null,
    result: null,
    error: null,
    history: [],
    done: false,
    terminationReason: null,
    totalTokens: 0,
  };
}

// ─── Bounded Agent ───────────────────────────────────────────────────────────

/**
 * A bounded, state-machine-driven agent loop.
 *
 * Each call to `run(task)` yields a sequence of `AgentState` snapshots so
 * callers (or the lab REPL) can observe every phase transition in real time.
 *
 * The loop separates **proposal** (what to do) from **execution** (doing it)
 * and provides hooks for approval and error recovery.
 */
export class BoundedAgent {
  public config: AgentConfig;
  public state: AgentState;
  public approvalGate: ApprovalGate;
  public errorHandler: ErrorRecoveryHandler;

  constructor(
    config: Partial<AgentConfig> = {},
    approvalGate?: ApprovalGate,
    errorHandler?: ErrorRecoveryHandler,
  ) {
    this.config = { ...DEFAULT_CONFIG, ...config };
    this.state = createInitialState();
    this.approvalGate = approvalGate ?? {
      name: "auto-approve",
      requiresApproval: () => false,
      approve: async () => true,
      reset: () => {},
    };
    this.errorHandler = errorHandler ?? {
      name: "no-recovery",
      canHandle: () => false,
      recover: async () => null,
      maxRetries: 0,
    };
  }

  /** Reset the agent to its initial state */
  reset(): void {
    this.state = createInitialState();
  }

  /**
   * Run the agent on a task, yielding state snapshots.
   *
   * The loop proceeds through phases until one of the bounds is hit:
   *   - maxSteps reached
   *   - maxTokens exceeded
   *   - An unhandled error occurs
   *   - The task is considered complete (result is satisfactory)
   */
  async *run(task: string): AsyncGenerator<AgentState> {
    this.reset();
    this.state.history.push(`[init] Task: ${task}`);

    // Estimate initial token cost of the task description
    this.state.totalTokens += estimateTokens(task);
    this.state.phase = AgentPhase.Propose;

    while (!this.state.done) {
      // ── Check bounds ──────────────────────────────────────────────────
      if (this.state.step >= this.config.maxSteps) {
        this.terminate(AgentPhase.Done, `Max steps (${this.config.maxSteps}) reached`);
        yield this.snapshot();
        return;
      }
      if (this.state.totalTokens >= this.config.maxTokens) {
        this.terminate(AgentPhase.Done, `Max tokens (${this.config.maxTokens}) exceeded`);
        yield this.snapshot();
        return;
      }

      // ── PROPOSE ───────────────────────────────────────────────────────
      this.state.phase = AgentPhase.Propose;
      this.state.proposal = this.simulatePropose(task);
      this.state.totalTokens += estimateTokens(this.state.proposal ?? "");
      this.state.history.push(
        `[step ${this.state.step}] Proposed: ${this.state.proposal ?? "N/A"}`,
      );
      yield this.snapshot();

      // ── APPROVE ───────────────────────────────────────────────────────
      this.state.phase = AgentPhase.Approve;

      if (this.config.humanInLoop || this.approvalGate.requiresApproval(this.state.proposal)) {
        const approved = await this.approvalGate.approve(this.state.proposal);
        if (!approved) {
          this.state.history.push(`[step ${this.state.step}] Proposal rejected by gate`);
          this.terminate(AgentPhase.Done, "Proposal rejected by approval gate");
          yield this.snapshot();
          return;
        }
        this.state.history.push(`[step ${this.state.step}] Proposal approved`);
      } else {
        this.state.history.push(`[step ${this.state.step}] Auto-approved (gate skipped)`);
      }
      yield this.snapshot();

      // ── EXECUTE ───────────────────────────────────────────────────────
      this.state.phase = AgentPhase.Execute;
      const execution = await this.executeWithRecovery(task);

      if (execution.error) {
        this.state.error = execution.error;
        this.state.history.push(
          `[step ${this.state.step}] Execution error: ${execution.error.message}`,
        );

        if (this.config.errorStrategy === "abort") {
          this.terminate(AgentPhase.Error, `Aborted due to error: ${execution.error.message}`);
          yield this.snapshot();
          return;
        }
        // "retry" or "escalate" — for retry the state stays in Error,
        // and the loop will re-enter Propose on the next iteration.
        // For "escalate" we finish but record the error.
        if (this.config.errorStrategy === "escalate") {
          this.terminate(AgentPhase.Error, `Escalated error: ${execution.error.message}`);
          yield this.snapshot();
          return;
        }
        // retry: increment step and loop back
        this.state.step++;
        continue;
      }

      this.state.result = execution.result;
      this.state.totalTokens += estimateTokens(
        typeof execution.result === "string"
          ? execution.result
          : JSON.stringify(execution.result),
      );
      this.state.error = null;
      this.state.history.push(
        `[step ${this.state.step}] Result: ${JSON.stringify(execution.result)}`,
      );
      yield this.snapshot();

      // ── OBSERVE ───────────────────────────────────────────────────────
      this.state.phase = AgentPhase.Observe;
      const observation = this.simulateObserve(task, this.state.result);
      this.state.history.push(`[step ${this.state.step}] Observation: ${observation}`);
      yield this.snapshot();

      // ── REFLECT ──────────────────────────────────���────────────────────
      this.state.phase = AgentPhase.Reflect;
      const reflection = this.simulateReflect(task, this.state.result, observation);
      this.state.history.push(`[step ${this.state.step}] Reflection: ${reflection}`);
      yield this.snapshot();

      // Check for convergence — if the result is satisfactory we're done
      if (this.isTaskComplete(task, this.state.result, reflection)) {
        this.terminate(AgentPhase.Done, "Task completed successfully");
        yield this.snapshot();
        return;
      }

      this.state.step++;
    }

    this.terminate(AgentPhase.Done, "Loop ended (state.done was true)");
    yield this.snapshot();
    return;
  }

  // ── Internal helpers ─────────────────────────────────────────────────────

  private snapshot(): AgentState {
    return { ...this.state };
  }

  private terminate(phase: AgentPhase.Error | AgentPhase.Done, reason: string): void {
    this.state.phase = phase;
    this.state.done = true;
    this.state.terminationReason = reason;
    this.state.history.push(`[end] ${reason}`);
  }

  /**
   * Run execute + observe, with error recovery.
   * Returns either a successful result or a structured error.
   */
  private async executeWithRecovery(
    task: string,
  ): Promise<{ result: unknown; error: null } | { result: null; error: ToolError }> {
    try {
      const result = await this.simulateExecute(task, this.state.proposal!);
      return { result, error: null };
    } catch (err) {
      const toolError =
        err instanceof ToolError
          ? err
          : new ToolError({
              code: "EXECUTION_FAILED",
              message: err instanceof Error ? err.message : String(err),
              severity: "error",
              recoverable: true,
            });

      // Attempt recovery
      if (this.errorHandler.canHandle(toolError)) {
        const recovery = await this.errorHandler.recover(toolError);
        if (recovery && recovery.result !== undefined) {
          this.state.history.push(
            `[recovery] Error recovered via ${this.errorHandler.name}: ${recovery.explanation}`,
          );
          return { result: recovery.result, error: null };
        }
      }

      return { result: null, error: toolError };
    }
  }

  // ── Simulation methods (replace with real LLM calls in production) ────

  /**
   * Simulate proposing a next action based on the task and current step.
   * In a real agent this would call an LLM.
   */
  private simulatePropose(task: string): string {
    const proposals = [
      `Search knowledge base for relevant information on "${task}"`,
      `Analyze the retrieved data against known patterns`,
      `Formulate a response synthesising findings`,
      `Validate the answer against constraints`,
      `Prepare final formatted output`,
    ];
    return proposals[this.state.step % proposals.length];
  }

  /**
   * Simulate executing a tool call.
   * In a real agent this would invoke a function/tool.
   */
  private async simulateExecute(
    _task: string,
    proposal: string,
  ): Promise<unknown> {
    // Simulate occasional failures (step 2)
    if (this.state.step === 2) {
      throw new ToolError({
        code: "RATE_LIMITED",
        message: "API rate limit exceeded. Retry after 1 second.",
        severity: "warning",
        recoverable: true,
        retryAfterMs: 1000,
      });
    }
    return `Executed: ${proposal}`;
  }

  /**
   * Simulate observing the result.
   * In a real agent this might involve reading output, parsing, etc.
   */
  private simulateObserve(_task: string, result: unknown): string {
    return `Observed result: ${JSON.stringify(result)}`;
  }

  /**
   * Simulate reflecting on whether the result is sufficient.
   * In a real agent this would be an LLM call.
   */
  private simulateReflect(_task: string, _result: unknown, _observation: string): string {
    return "Result appears satisfactory for this cycle";
  }

  /**
   * Check whether the task is complete based on result and reflection.
   * In a real agent this would use an LLM judge.
   */
  private isTaskComplete(
    _task: string,
    _result: unknown,
    _reflection: string,
  ): boolean {
    // Complete after 3 successful steps in simulation
    return this.state.step >= 2;
  }
}