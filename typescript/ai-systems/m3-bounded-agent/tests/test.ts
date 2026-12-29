/**
 * tests.ts — Comprehensive tests for Module 3: Bounded Agent Loops
 *
 * Covers: BoundedAgent phases, loop bounds, ToolExecutor pipeline,
 * approval gates, error types, and error recovery.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import {
  BoundedAgent,
  AgentPhase,
  AgentConfig,
  estimateTokens,
  DEFAULT_CONFIG,
} from "../src/agent-loop.ts";
import { ToolExecutor, SafetyValidator, SchemaValidator } from "../src/executor.ts";
import {
  PolicyGate,
  ThresholdGate,
  ConsoleApprovalGate,
} from "../src/approval.ts";
import {
  ToolError,
  rateLimitError,
  timeoutError,
  authError,
  validationError,
  notFoundError,
  internalError,
  RetryHandler,
  BackoffRetryHandler,
  groupErrors,
  summarizeErrors,
} from "../src/errors.ts";

// ══════════════════════════════════════════════════════════════════════════════
// Lesson Tests — validate the conceptual foundations
// ══════════════════════════════════════════════════════════════════════════════

test("Lesson: BoundedAgent enforces maxSteps bound", async () => {
  const agent = new BoundedAgent({ maxSteps: 2 });
  const states: unknown[] = [];
  for await (const s of agent.run("test task")) {
    states.push({ step: s.step, phase: s.phase, done: s.done });
  }
  const last = states[states.length - 1] as { step: number; done: boolean; phase: string };

  assert.equal(
    last.done,
    true,
    "Agent should terminate when maxSteps is reached",
  );
  assert.ok(
    last.step <= 2,
    `Agent should not exceed maxSteps=2; got step ${last.step}`,
  );
});

test("Lesson: BoundedAgent phases flow propose→approve→execute→observe→reflect", async () => {
  const agent = new BoundedAgent({ maxSteps: 1 });
  const phases: string[] = [];
  for await (const s of agent.run("simple task")) {
    if (!phases.includes(s.phase)) phases.push(s.phase);
  }

  assert.ok(phases.includes(AgentPhase.Propose), "Should enter Propose phase");
  assert.ok(phases.includes(AgentPhase.Approve), "Should enter Approve phase");
  assert.ok(phases.includes(AgentPhase.Execute), "Should enter Execute phase");
  assert.ok(phases.includes(AgentPhase.Observe), "Should enter Observe phase");
  assert.ok(phases.includes(AgentPhase.Reflect), "Should enter Reflect phase");
});

test("Lesson: BoundedAgent terminates when task is complete", async () => {
  const agent = new BoundedAgent({ maxSteps: 10 });
  let lastState;
  for await (const s of agent.run("research query")) {
    lastState = s;
  }
  assert.equal(lastState!.done, true);
  assert.equal(lastState!.phase, AgentPhase.Done);
});

test("Lesson: estimateTokens counts ~4 chars per token", () => {
  assert.equal(estimateTokens("hello world"), 3); // 11 chars / 4 = 2.75 → 3
  assert.equal(estimateTokens("a"), 1); // 1 char / 4 = 0.25 → 1
  assert.equal(estimateTokens(""), 0); // 0 chars → 0
});

test("Lesson: BoundedAgent starts with correct initial state", () => {
  const agent = new BoundedAgent();
  assert.equal(agent.state.phase, AgentPhase.Idle);
  assert.equal(agent.state.step, 0);
  assert.equal(agent.state.done, false);
  assert.equal(agent.state.history.length, 0);
});

// ══════════════════════════════════════════════════════════════════════════════
// BoundedAgent Tests
// ══════════════════════════════════════════════════════════════════════════════

test("BoundedAgent: terminates early when maxTokens is exceeded", async () => {
  const agent = new BoundedAgent({ maxTokens: 10 });
  let lastState;
  for await (const s of agent.run("a")) {
    lastState = s;
  }
  assert.equal(lastState!.done, true);
  assert.ok(
    lastState!.terminationReason?.includes("Max tokens"),
    `Expected token limit message, got: ${lastState!.terminationReason}`,
  );
});

test("BoundedAgent: error strategy 'abort' stops on error", async () => {
  // The agent simulates an error at step 2
  const agent = new BoundedAgent({ maxSteps: 10, errorStrategy: "abort" });
  let lastState;
  for await (const s of agent.run("will error")) {
    lastState = s;
  }
  assert.equal(lastState!.done, true);
  assert.equal(lastState!.phase, AgentPhase.Error);
  assert.ok(lastState!.error !== null, "Should have recorded an error");
});

test("BoundedAgent: error strategy 'retry' continues past errors", async () => {
  const agent = new BoundedAgent({ maxSteps: 10, errorStrategy: "retry" });
  let lastState;
  for await (const s of agent.run("retry test")) {
    lastState = s;
  }
  // With retry strategy, the agent should eventually complete successfully
  // because the simulation error at step 2 just increments step and continues
  assert.equal(lastState!.done, true);
  assert.equal(lastState!.phase, AgentPhase.Done);
});

test("BoundedAgent: reset clears state", () => {
  const agent = new BoundedAgent();
  agent.state.history.push("something");
  agent.state.step = 5;
  agent.reset();
  assert.equal(agent.state.step, 0);
  assert.equal(agent.state.history.length, 0);
  assert.equal(agent.state.done, false);
});

test("BoundedAgent: config merges with defaults", () => {
  const agent = new BoundedAgent({ maxSteps: 3, model: "claude-3" });
  assert.equal(agent.config.maxSteps, 3);
  assert.equal(agent.config.model, "claude-3");
  assert.equal(agent.config.maxTokens, DEFAULT_CONFIG.maxTokens);
  assert.equal(agent.config.errorStrategy, DEFAULT_CONFIG.errorStrategy);
});

test("BoundedAgent: yields state for every phase transition", async () => {
  const agent = new BoundedAgent({ maxSteps: 1 });
  const states: string[] = [];
  for await (const s of agent.run("track phases")) {
    states.push(s.phase);
  }
  // Should see each phase at least once: propose → approve → execute → observe → reflect → done
  assert.ok(states.includes("propose"));
  assert.ok(states.includes("approve"));
  assert.ok(states.includes("execute"));
  assert.ok(states.includes("observe"));
  assert.ok(states.includes("reflect"));
  assert.ok(states.includes("done") || states.includes("error"));
});

// ══════════════════════════════════════════════════════════════════════════════
// ToolExecutor Tests (Proposal vs Execution)
// ══════════════════════════════════════════════════════════════════════════════

test("ToolExecutor: validate rejects blocklisted tools", () => {
  const executor = new ToolExecutor();
  executor.addValidator(new SafetyValidator(["rm_rf"]));

  const results = executor.validate({ tool: "rm_rf", args: {}, justification: "oops" });
  assert.equal(results.length, 1);
  assert.equal(results[0].valid, false);
  assert.ok(results[0].reason?.includes("blocklisted"));
});

test("ToolExecutor: validate allows safe tools", () => {
  const executor = new ToolExecutor();
  executor.addValidator(new SafetyValidator());

  const results = executor.validate({ tool: "read_file", args: { path: "/tmp/test" }, justification: "read" });
  assert.equal(results[0].valid, true);
});

test("ToolExecutor: SchemaValidator rejects missing args", () => {
  const schema = { search_db: { query: "string", limit: "number" } };
  const validator = new SchemaValidator(schema);

  const result = validator.validate({ tool: "search_db", args: { query: "hello" }, justification: "search" });
  assert.equal(result.valid, false);
  assert.ok(result.reason?.includes("limit"));
});

test("ToolExecutor: SchemaValidator accepts valid args", () => {
  const schema = { search_db: { query: "string", limit: "number" } };
  const validator = new SchemaValidator(schema);

  const result = validator.validate({ tool: "search_db", args: { query: "hello", limit: 10 }, justification: "search" });
  assert.equal(result.valid, true);
});

test("ToolExecutor: SchemaValidator accepts tools without schema", () => {
  const validator = new SchemaValidator({});

  const result = validator.validate({ tool: "unknown_tool", args: { anything: true }, justification: "test" });
  assert.equal(result.valid, true);
});

test("ToolExecutor: execute runs full pipeline on valid proposal", async () => {
  const executor = new ToolExecutor();
  executor.addValidator(new SafetyValidator());

  const result = await executor.execute({
    tool: "search_db",
    args: { q: "test" },
    justification: "testing the executor",
  });

  assert.equal(result.success, true);
  assert.ok(typeof result.data === "string");
  assert.ok(result.data!.includes("search_db"));
});

test("ToolExecutor: execute throws on blocklisted tool", async () => {
  const executor = new ToolExecutor();
  executor.addValidator(new SafetyValidator(["delete_file"]));

  await assert.rejects(
    () => executor.execute({ tool: "delete_file", args: {}, justification: "" }),
    { code: "VALIDATION_FAILED" },
  );
});

test("ToolExecutor: preflight runs validate + approve without executing", async () => {
  const executor = new ToolExecutor();
  executor.addValidator(new SafetyValidator());

  const result = await executor.preflight({
    tool: "safe_tool",
    args: {},
    justification: "preflight test",
  });

  assert.equal(result.validation.length, 1);
  assert.equal(result.validation[0].valid, true);
  assert.equal(result.approved, true);
});

test("ToolExecutor: preflight returns approved=false on validation failure", async () => {
  const executor = new ToolExecutor();
  executor.addValidator(new SafetyValidator(["bad_tool"]));

  const result = await executor.preflight({
    tool: "bad_tool",
    args: {},
    justification: "preflight rejection test",
  });

  assert.equal(result.approved, false);
});

// ══════════════════════════════════════════════════════════════════════════════
// Approval Gate Tests
// ══════════════════════════════════════════════════════════════════════════════

test("PolicyGate: rejects blocklisted tools", async () => {
  const gate = new PolicyGate([
    { toolPattern: "delete_*", action: "reject", reason: "Dangerous" },
  ]);

  const approved = await gate.approve("delete_file");
  assert.equal(approved, false);
});

test("PolicyGate: approves allowed tools", async () => {
  const gate = new PolicyGate([
    { toolPattern: "delete_*", action: "reject", reason: "Dangerous" },
    { toolPattern: "read_*", action: "approve", reason: "Read-only" },
  ]);

  const approved = await gate.approve("read_file");
  assert.equal(approved, true);
});

test("PolicyGate: defaults to approve when no rule matches", async () => {
  const gate = new PolicyGate([]);
  const approved = await gate.approve("some_tool");
  assert.equal(approved, true);
});

test("PolicyGate: defaults to reject when configured", async () => {
  const gate = new PolicyGate([], "reject");
  const approved = await gate.approve("any_tool");
  assert.equal(approved, false);
});

test("PolicyGate: 'escalate' rules require approval", () => {
  const gate = new PolicyGate([
    { toolPattern: "delete_*", action: "escalate", reason: "Dangerous — needs human" },
  ]);

  assert.equal(gate.requiresApproval("delete_everything"), true);
});

test("PolicyGate: glob pattern matching", () => {
  const gate = new PolicyGate([
    { toolPattern: "read_*", action: "approve", reason: "Read-only" },
  ]);

  assert.equal(gate.requiresApproval("read_file"), false);  // matches rule → auto-approved
  assert.equal(gate.requiresApproval("write_file"), false); // no rule match → default approve
});

test("PolicyGate: tool object extraction", () => {
  const gate = new PolicyGate([
    { toolPattern: "danger_zone", action: "reject", reason: "No" },
  ]);

  assert.equal(gate.requiresApproval({ tool: "danger_zone", args: {} }), true); // match reject → needs manual block
  assert.equal(gate.requiresApproval({ toolName: "safe_stuff", args: {} }), false); // no match → default approve
});

test("ThresholdGate: auto-approves low-risk proposals", async () => {
  const gate = new ThresholdGate(0.5);
  assert.equal(gate.requiresApproval({ tool: "read", risk: 0.1 }), false);
  const approved = await gate.approve({ tool: "read", risk: 0.1 });
  assert.equal(approved, true);
});

test("ThresholdGate: rejects high-risk proposals", async () => {
  const gate = new ThresholdGate(0.5);
  assert.equal(gate.requiresApproval({ tool: "delete", risk: 0.9 }), true);
  const approved = await gate.approve({ tool: "delete", risk: 0.9 });
  assert.equal(approved, false);
});

test("ThresholdGate: requires approval when score field missing", () => {
  const gate = new ThresholdGate(0.5);
  assert.equal(gate.requiresApproval({ tool: "unknown" }), true);
});

test("ThresholdGate: blocks proposals above escalate threshold", async () => {
  const gate = new ThresholdGate(0.5, { escalateAbove: 0.8 });
  const approved = await gate.approve({ tool: "nuke", risk: 0.9 });
  assert.equal(approved, false);
});

// ══════════════════════════════════════════════════════════════════════════════
// ToolError Tests
// ══════════════════════════════════════════════════════════════════════════════

test("ToolError: constructs with all fields", () => {
  const err = new ToolError({
    code: "TEST",
    message: "test error",
    severity: "error",
    recoverable: true,
    retryAfterMs: 500,
    meta: { key: "value" },
  });

  assert.equal(err.code, "TEST");
  assert.equal(err.message, "test error");
  assert.equal(err.severity, "error");
  assert.equal(err.recoverable, true);
  assert.equal(err.retryAfterMs, 500);
  assert.deepEqual(err.meta, { key: "value" });
});

test("ToolError: toJSON returns serializable object", () => {
  const err = rateLimitError(2000);
  const json = err.toJSON();

  assert.equal(json.code, "RATE_LIMITED");
  assert.equal(json.name, "ToolError");
  assert.ok(json.message.includes("2000"));
});

test("ToolError: is instanceof Error", () => {
  const err = new ToolError({
    code: "X",
    message: "y",
    severity: "error",
    recoverable: false,
  });

  assert.ok(err instanceof Error);
  assert.ok(err instanceof ToolError);
});

test("ToolError: rateLimitError template", () => {
  const err = rateLimitError(3000);
  assert.equal(err.code, "RATE_LIMITED");
  assert.equal(err.severity, "warning");
  assert.equal(err.recoverable, true);
  assert.equal(err.retryAfterMs, 3000);
});

test("ToolError: timeoutError template", () => {
  const err = timeoutError(5000);
  assert.equal(err.code, "TIMEOUT");
  assert.equal(err.severity, "warning");
  assert.equal(err.recoverable, true);
  assert.ok(err.meta?.durationMs === 5000);
});

test("ToolError: authError template", () => {
  const err = authError("Token expired");
  assert.equal(err.code, "AUTH_FAILED");
  assert.equal(err.severity, "error");
  assert.equal(err.recoverable, false);
});

test("ToolError: validationError template", () => {
  const err = validationError("Missing required field: email");
  assert.equal(err.code, "VALIDATION_FAILED");
  assert.equal(err.recoverable, false);
});

test("ToolError: notFoundError template", () => {
  const err = notFoundError("user/123");
  assert.equal(err.code, "NOT_FOUND");
  assert.ok(err.message.includes("user/123"));
});

test("ToolError: internalError template", () => {
  const err = internalError("Stack overflow");
  assert.equal(err.code, "INTERNAL_ERROR");
  assert.equal(err.severity, "critical");
});

// ══════════════════════════════════════════════════════════════════════════════
// Error Recovery Tests
// ══════════════════════════════════════════════════════════════════════════════

test("RetryHandler: handles recoverable errors", () => {
  const handler = new RetryHandler(3);
  const err = rateLimitError(100);
  assert.equal(handler.canHandle(err), true);
});

test("RetryHandler: does not handle non-recoverable errors", () => {
  const handler = new RetryHandler(3);
  const err = authError();
  assert.equal(handler.canHandle(err), false);
});

test("RetryHandler: does not handle CANCELLED errors", () => {
  const handler = new RetryHandler(3);
  const err = new ToolError({
    code: "CANCELLED",
    message: "Cancelled",
    severity: "info",
    recoverable: true,
  });
  assert.equal(handler.canHandle(err), false);
});

test("RetryHandler: recover returns a RecoveryResult", async () => {
  const handler = new RetryHandler(2);
  const err = rateLimitError(10);
  const result = await handler.recover(err);
  assert.ok(result !== null);
  assert.ok(typeof result.result === "string");
  assert.ok(result.explanation.includes("Rate limit exceeded"));
});

test("BackoffRetryHandler: rejects non-recoverable errors", () => {
  const handler = new BackoffRetryHandler(3, 200);
  const err = authError();
  assert.equal(handler.canHandle(err), false);
});

test("BackoffRetryHandler: recover with exponential backoff", async () => {
  const handler = new BackoffRetryHandler(3, 100);
  const err = rateLimitError(0);
  const result = await handler.recover(err, 1);
  assert.ok(result !== null);
  assert.ok(result.explanation.includes("Backoff delay 100ms"));
});

test("BackoffRetryHandler: returns null when exceeding maxRetries", async () => {
  const handler = new BackoffRetryHandler(1, 10);
  const err = timeoutError(100);
  const result = await handler.recover(err, 2);
  assert.equal(result, null);
});

test("Error Recovery: maxRetries property", () => {
  assert.equal(new RetryHandler(5).maxRetries, 5);
  assert.equal(new RetryHandler().maxRetries, 3);
  assert.equal(new BackoffRetryHandler(7).maxRetries, 7);
});

// ══════════════════════════════════════════════════════════════════════════���═══
// Error Utilities
// ══════════════════════════════════════════════════════════════════════════════

test("groupErrors: groups by code", () => {
  const errors = [
    rateLimitError(),
    rateLimitError(),
    timeoutError(1000),
    authError(),
  ];

  const groups = groupErrors(errors);
  assert.equal(groups["RATE_LIMITED"]?.length, 2);
  assert.equal(groups["TIMEOUT"]?.length, 1);
  assert.equal(groups["AUTH_FAILED"]?.length, 1);
});

test("summarizeErrors: builds correct summary", () => {
  const errors = [
    rateLimitError(100),
    rateLimitError(200),
    timeoutError(3000),
    authError(),
    new ToolError({
      code: "CUSTOM",
      message: "test",
      severity: "critical",
      recoverable: false,
    }),
  ];

  const summary = summarizeErrors(errors);
  assert.equal(summary.total, 5);
  assert.equal(summary.byCode["RATE_LIMITED"], 2);
  assert.equal(summary.byCode["TIMEOUT"], 1);
  assert.equal(summary.recoverableCount, 3);
  assert.equal(summary.bySeverity["warning"], 3);
  assert.equal(summary.bySeverity["error"], 1);
  assert.equal(summary.bySeverity["critical"], 1);
});