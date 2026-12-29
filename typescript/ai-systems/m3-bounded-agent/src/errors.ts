/**
 * errors.ts — Structured Error Handling and Recovery
 *
 * Agentic systems encounter errors constantly: rate limits, timeouts,
 * schema violations, missing data. This module provides:
 *
 *   - ToolError: a structured error with code, severity, and recovery hints
 *   - Error templates: pre-built errors for common failure modes
 *   - ErrorRecoveryHandler: interface and implementations for retry logic
 */

// ─── Error Severity ──────────────────────────────────────────────────────────

export type ErrorSeverity = "debug" | "info" | "warning" | "error" | "critical";

// ─── Tool Error ──────────────────────────────────────────────────────────────

/** Options for constructing a ToolError */
export interface ToolErrorOptions {
  /** Machine-readable error code, e.g. "RATE_LIMITED", "TIMEOUT" */
  code: string;
  /** Human-readable description */
  message: string;
  /** How bad is this? */
  severity: ErrorSeverity;
  /** Can the system recover and retry? */
  recoverable: boolean;
  /** Suggested delay before retry, in milliseconds */
  retryAfterMs?: number;
  /** Arbitrary metadata for error handlers */
  meta?: Record<string, unknown>;
}

/**
 * A structured, machine-readable error for tool execution failures.
 *
 * Unlike a plain `Error`, ToolError carries:
 *   - A `code` for programmatic handling
 *   - A `severity` for triage
 *   - A `recoverable` flag for the error recovery handler
 *   - A `retryAfterMs` hint for rate-limit backoff
 */
export class ToolError extends Error {
  readonly code: string;
  readonly severity: ErrorSeverity;
  readonly recoverable: boolean;
  readonly retryAfterMs?: number;
  readonly meta?: Record<string, unknown>;

  constructor(options: ToolErrorOptions) {
    super(options.message);
    this.name = "ToolError";
    this.code = options.code;
    this.severity = options.severity;
    this.recoverable = options.recoverable;
    this.retryAfterMs = options.retryAfterMs;
    this.meta = options.meta;
  }

  /** Create a plain object representation (useful for serialization) */
  toJSON(): ToolErrorOptions & { name: string } {
    return {
      name: this.name,
      code: this.code,
      message: this.message,
      severity: this.severity,
      recoverable: this.recoverable,
      retryAfterMs: this.retryAfterMs,
      meta: this.meta,
    };
  }
}

// ─── Error Templates ─────────────────────────────────────────────────────────

/** Pre-built ToolError for rate-limit scenarios */
export function rateLimitError(
  retryAfterMs = 1000,
  meta?: Record<string, unknown>,
): ToolError {
  return new ToolError({
    code: "RATE_LIMITED",
    message: `Rate limit exceeded. Retry after ${retryAfterMs}ms.`,
    severity: "warning",
    recoverable: true,
    retryAfterMs,
    meta,
  });
}

/** Pre-built ToolError for timeout scenarios */
export function timeoutError(
  durationMs: number,
  meta?: Record<string, unknown>,
): ToolError {
  return new ToolError({
    code: "TIMEOUT",
    message: `Tool execution timed out after ${durationMs}ms.`,
    severity: "warning",
    recoverable: true,
    retryAfterMs: 0,
    meta: { ...meta, durationMs },
  });
}

/** Pre-built ToolError for authentication failures */
export function authError(
  detail?: string,
  meta?: Record<string, unknown>,
): ToolError {
  return new ToolError({
    code: "AUTH_FAILED",
    message: detail ?? "Authentication failed. Check credentials.",
    severity: "error",
    recoverable: false,
    meta,
  });
}

/** Pre-built ToolError for invalid inputs */
export function validationError(
  reason: string,
  meta?: Record<string, unknown>,
): ToolError {
  return new ToolError({
    code: "VALIDATION_FAILED",
    message: reason,
    severity: "error",
    recoverable: false,
    meta,
  });
}

/** Pre-built ToolError for missing resources */
export function notFoundError(
  resource: string,
  meta?: Record<string, unknown>,
): ToolError {
  return new ToolError({
    code: "NOT_FOUND",
    message: `Resource not found: ${resource}`,
    severity: "error",
    recoverable: false,
    meta,
  });
}

/** Pre-built ToolError for unexpected internal failures */
export function internalError(
  detail?: string,
  meta?: Record<string, unknown>,
): ToolError {
  return new ToolError({
    code: "INTERNAL_ERROR",
    message: detail ?? "An unexpected internal error occurred.",
    severity: "critical",
    recoverable: false,
    meta,
  });
}

// ─── Recovery Result ─────────────────────────────────────────────────────────

/** The outcome of an error recovery attempt */
export interface RecoveryResult {
  /** The recovered result (replaces the failed execution's result) */
  result: unknown;
  /** Human-readable explanation of what the recovery did */
  explanation: string;
}

// ─── Error Recovery Handler ──────────────────────────────────────────────────

/**
 * An ErrorRecoveryHandler attempts to fix or work around a ToolError.
 *
 * If `canHandle` returns true, the agent loop calls `recover(error)`.
 * If recovery succeeds, the loop gets a RecoveryResult and continues.
 * If recovery returns null, the loop treats the error as unhandled.
 */
export interface ErrorRecoveryHandler {
  /** Human-readable name of this handler */
  name: string;
  /** Whether this handler can attempt recovery for the given error */
  canHandle(error: ToolError): boolean;
  /**
   * Attempt to recover from the error.
   * Returns a RecoveryResult on success, or null if recovery is not possible.
   */
  recover(error: ToolError): Promise<RecoveryResult | null>;
  /** Maximum number of retry attempts before giving up */
  maxRetries: number;
}

// ─── RetryHandler ────────────────────────────────────────────────────────────

/** Simple retry handler for recoverable errors */
export class RetryHandler implements ErrorRecoveryHandler {
  name = "retry-handler";
  maxRetries: number;

  constructor(maxRetries = 3) {
    this.maxRetries = maxRetries;
  }

  canHandle(error: ToolError): boolean {
    return error.recoverable && error.code !== "CANCELLED";
  }

  async recover(error: ToolError): Promise<RecoveryResult | null> {
    if (error.retryAfterMs && error.retryAfterMs > 0) {
      await sleep(error.retryAfterMs);
    }

    return {
      result: `[retry] Recovered from ${error.code}`,
      explanation: `Retried after ${error.retryAfterMs ?? 0}ms backoff. Error: ${error.message}`,
    };
  }
}

/** Backoff-based retry handler with exponential backoff */
export class BackoffRetryHandler implements ErrorRecoveryHandler {
  name = "backoff-retry";
  maxRetries: number;
  private baseDelayMs: number;

  constructor(maxRetries = 3, baseDelayMs = 200) {
    this.maxRetries = maxRetries;
    this.baseDelayMs = baseDelayMs;
  }

  canHandle(error: ToolError): boolean {
    return error.recoverable;
  }

  async recover(error: ToolError, attempt = 1): Promise<RecoveryResult | null> {
    if (attempt > this.maxRetries) return null;

    const delay = this.baseDelayMs * Math.pow(2, attempt - 1);
    await sleep(delay);

    return {
      result: `[backoff-retry attempt ${attempt}] Recovered from ${error.code}`,
      explanation: `Backoff delay ${delay}ms. Remaining retries: ${this.maxRetries - attempt}`,
    };
  }
}

// ─── Utility ─────────────────────────────────────────────────────────────────

function sleep(ms: number): Promise<void> {
  const { promise, resolve } = Promise.withResolvers<void>();
  setTimeout(resolve, ms);
  return promise;
}

/** Group errors by code for analysis */
export function groupErrors(errors: ToolError[]): Record<string, ToolError[]> {
  const groups: Record<string, ToolError[]> = {};
  for (const err of errors) {
    if (!groups[err.code]) groups[err.code] = [];
    groups[err.code].push(err);
  }
  return groups;
}

/** Summarise error stats for display */
export interface ErrorSummary {
  total: number;
  byCode: Record<string, number>;
  bySeverity: Record<string, number>;
  recoverableCount: number;
}

/** Build a summary from an array of errors */
export function summarizeErrors(errors: ToolError[]): ErrorSummary {
  const byCode: Record<string, number> = {};
  const bySeverity: Record<string, number> = {};
  let recoverableCount = 0;

  for (const err of errors) {
    byCode[err.code] = (byCode[err.code] ?? 0) + 1;
    bySeverity[err.severity] = (bySeverity[err.severity] ?? 0) + 1;
    if (err.recoverable) recoverableCount++;
  }

  return {
    total: errors.length,
    byCode,
    bySeverity,
    recoverableCount,
  };
}