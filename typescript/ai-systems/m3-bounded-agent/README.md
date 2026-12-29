# Module 3: Agentic Loops

Build a **bounded agent loop** that separates proposal from execution, supports human-in-the-loop approval, and handles errors with structured recovery.

## Concepts

| Concept | What You'll Build |
|---------|------------------|
| **Bounded iteration** | An agent loop that terminates after `maxSteps` cycles or `maxTokens` budget |
| **Proposal vs execution** | A three-stage pipeline: validate → approve → execute |
| **Human-in-the-loop** | Approval gates (policy-based, threshold-based, interactive) |
| **Error recovery** | Structured `ToolError` types, retry handlers, backoff strategies |

## Files

| File | Purpose |
|------|---------|
| `src/agent-loop.ts` | `BoundedAgent` class, `AgentPhase`, `AgentConfig`, `AgentState` |
| `src/executor.ts` | `ToolExecutor` with validate → approve → execute pipeline |
| `src/approval.ts` | `PolicyGate`, `ThresholdGate`, `ConsoleApprovalGate` |
| `src/errors.ts` | `ToolError`, error templates, `RetryHandler`, `BackoffRetryHandler` |
| `lab.ts` | Interactive REPL, probes, and tours |
| `tests/test.ts` | Full test suite |

## Quick Start

```bash
# Start the interactive lab
deno run -A lab.ts

# Run a specific probe
deno run -A lab.ts probe 1
deno run -A lab.ts probe 2
deno run -A lab.ts probe 3
deno run -A lab.ts probe 4

# Run a guided tour
deno run -A lab.ts --step

# Run the simulation
deno run -A lab.ts simulate 5

# Run all tests
deno test -A tests/test.ts

# Run tests by topic
deno test -A tests/test.ts --filter '/BoundedAgent/'
deno test -A tests/test.ts --filter '/ToolExecutor/'
deno test -A tests/test.ts --filter '/Approval/'
deno test -A tests/test.ts --filter '/ToolError/'

# Or use npm scripts
npm run test:agent
npm run test:executor
npm run test:approval
npm run test:errors
```

## Architecture

### Agent Loop Phases

```
Idle → Propose → Approve → Execute → Observe → Reflect → (loop or Done)
                          ↓                             ↑
                       Error ──── ErrorRecovery ────────┘
```

Each `yield` from `BoundedAgent.run()` emits a snapshot of `AgentState` so callers can observe every transition in real time.

### Tool Execution Pipeline

```
ToolProposal → [Validator 1..N] → [ApprovalGate] → execute()
                  ↓ fail              ↓ deny
               ToolError           ToolError
```

### Approval Flow

```
Proposal ──→ PolicyGate ──→ ThresholdGate ──→ ConsoleApprovalGate
                │                 │                   │
           auto-approve      auto-approve         y/n/a input
           auto-reject       requires human       (interactive)
           escalate          block if too risky
```

### Error Recovery Decision Tree

```
Error occurred
  ├─ recoverable?
  │   ├─ Yes → handler.canHandle(error)?
  │   │   ├─ Yes → recover() → RecoveryResult | null
  │   │   │   ├─ result → agent continues
  │   │   │   └─ null → agent aborts
  │   │   └─ No → agent aborts
  │   └─ No → apply errorStrategy (retry | abort | escalate)
  └─ Not recoverable → terminal
```

## Lab Exercises

### 1. Bounded Loop (Probe 1)

Explore how `maxSteps` and `maxTokens` bound an agent's execution. The loop terminates when either limit is reached or the task completes.

**Experiment:**
```bash
deno run -A lab.ts probe 1
deno run -A lab.ts simulate 3
deno run -A lab.ts simulate 10
```

### 2. Proposal vs Execution (Probe 2)

See how the `ToolExecutor` validates proposals before executing them. Blocklisted tools are rejected, missing required arguments are caught, and only valid proposals reach execution.

**Experiment:**
```bash
deno run -A lab.ts probe 2
```

### 3. Human-in-the-Loop (Probe 3)

Approval gates sit between proposal and execution. Policy gates auto-approve safe tools and reject dangerous ones. Threshold gates use a risk score. Interactive gates ask a human.

**Experiment:**
```bash
deno run -A lab.ts probe 3
```

### 4. Error Recovery (Probe 4)

Structured `ToolError` types carry codes, severity levels, and recovery hints. Retry handlers attempt recovery with configurable backoff.

**Experiment:**
```bash
deno run -A lab.ts probe 4
```