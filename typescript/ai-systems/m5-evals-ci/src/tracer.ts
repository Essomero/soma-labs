/**
 * tracer.ts — Lightweight span-based tracer for evaluation pipelines.
 *
 * Provides nested spans with timing, metadata, and structured export.
 * Modelled after OpenTelemetry spans but self-contained for the lab.
 */

export type SpanStatus = "ok" | "error" | "warn";

export interface Span {
  name: string;
  spanId: string;
  parentId: string | null;
  startTime: number;
  endTime: number | null;
  durationMs: number | null;
  status: SpanStatus;
  attributes: Record<string, unknown>;
  events: SpanEvent[];
  children: Span[];
}

export interface SpanEvent {
  name: string;
  timestamp: number;
  attributes: Record<string, unknown>;
}

export interface Trace {
  traceId: string;
  rootSpan: Span;
  startTime: number;
  endTime: number | null;
  totalDurationMs: number | null;
  spans: Span[];
}

let spanCounter = 0;

function nextSpanId(): string {
  return `span-${++spanCounter}`;
}

/**
 * Minimal tracer — create spans, nest them, and export the trace as JSON.
 *
 * Usage:
 * ```ts
 * const tracer = new Tracer("my-eval");
 * tracer.start("retrieval");
 * // ... work ...
 * tracer.end(); // closes "retrieval"
 * tracer.start("faithfulness-check");
 * // ... work ...
 * tracer.end(); // closes "faithfulness-check"
 * const trace = tracer.finish();
 * ```
 */
export class Tracer {
  readonly traceId: string;
  private root: Span | null = null;
  private stack: Span[] = [];
  private allSpans: Span[] = [];
  private traceStart: number = 0;
  private open: boolean = false;

  constructor(traceId?: string) {
    this.traceId = traceId ?? `trace-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  }

  /** Start a new span, nesting under the current top-of-stack span. */
  start(
    name: string,
    attributes?: Record<string, unknown>,
  ): string {
    const spanId = nextSpanId();
    const parentId = this.stack.length > 0
      ? this.stack[this.stack.length - 1].spanId
      : null;

    if (!this.open) {
      this.open = true;
      this.traceStart = performance.now();
    }

    const span: Span = {
      name,
      spanId,
      parentId,
      startTime: performance.now(),
      endTime: null,
      durationMs: null,
      status: "ok",
      attributes: { ...attributes },
      events: [],
      children: [],
    };

    if (parentId === null) {
      this.root = span;
    } else {
      this.stack[this.stack.length - 1].children.push(span);
    }

    this.stack.push(span);
    this.allSpans.push(span);
    return spanId;
  }

  /** Add an event to the current span. */
  addEvent(name: string, attributes?: Record<string, unknown>): void {
    if (this.stack.length === 0) {
      console.warn("[Tracer] No active span to add event to.");
      return;
    }
    this.stack[this.stack.length - 1].events.push({
      name,
      timestamp: performance.now(),
      attributes: { ...attributes },
    });
  }

  /**
   * Set an attribute on the current span.
   */
  setAttribute(key: string, value: unknown): void {
    if (this.stack.length === 0) return;
    this.stack[this.stack.length - 1].attributes[key] = value;
  }

  /** Set the status of the current span. */
  setStatus(status: SpanStatus): void {
    if (this.stack.length === 0) return;
    this.stack[this.stack.length - 1].status = status;
  }

  /**
   * End the current span.
   * If no name is given, ends the most recently started span.
   * If a name is given, walks the stack to find and close it.
   */
  end(spanName?: string): void {
    if (this.stack.length === 0) {
      console.warn("[Tracer] No active span to end.");
      return;
    }

    let idx: number;
    if (spanName) {
      idx = this.stack.map((s) => s.name).lastIndexOf(spanName);
      if (idx === -1) {
        console.warn(`[Tracer] No active span named "${spanName}".`);
        return;
      }
    } else {
      idx = this.stack.length - 1;
    }

    const span = this.stack[idx];
    const now = performance.now();
    span.endTime = now;
    span.durationMs = now - span.startTime;

    // Remove from stack (close all nested spans above it too)
    this.stack.splice(idx);
  }

  /**
   * Finish the entire trace.  Ends any still-open spans and returns the
   * structured trace object.
   */
  finish(): Trace {
    // End any remaining open spans
    while (this.stack.length > 0) {
      this.end();
    }

    const traceEnd = performance.now();
    this.open = false;

    if (!this.root) {
      throw new Error("[Tracer] Cannot finish — no root span was ever created.");
    }

    return {
      traceId: this.traceId,
      rootSpan: this.root,
      startTime: this.traceStart,
      endTime: traceEnd,
      totalDurationMs: traceEnd - this.traceStart,
      spans: this.allSpans,
    };
  }

  /** Get the current span depth (0 = no span active). */
  get depth(): number {
    return this.stack.length;
  }

  /** Serialise the completed trace to JSON. */
  toJSON(): string {
    const trace = this.finish();
    return JSON.stringify(trace, null, 2);
  }

  /** Reset the tracer to a clean state. */
  reset(newTraceId?: string): void {
    this.root = null;
    this.stack = [];
    this.allSpans = [];
    this.traceStart = 0;
    this.open = false;
    spanCounter = 0;
    if (newTraceId) {
      (this as { traceId: string }).traceId = newTraceId;
    }
  }
}