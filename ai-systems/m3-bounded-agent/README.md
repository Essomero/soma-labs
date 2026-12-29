# Module 3: Bounded Agent Framework

Build a framework that keeps autonomous LLM agents inside hard operational bounds. You will design an agent loop that enforces step limits, token budgets, wall-clock timeouts, and phase ordering — and a permission-aware tool executor that separates *proposal* from *execution* through a human-in-the-loop approval gate.

## Learning Objectives

- Implement a phased agent loop with hard resource bounds
- Design model-friendly tool schemas with rich descriptions
- Separate tool proposal from execution through validation and approval
- Build a human-in-the-loop gate that prevents unauthorised actions
- Test edge cases: infinite loops, permission violations, and error recovery

## Background

An autonomous agent without bounds is a liability. The LLM may:

- Loop forever on a task it cannot complete
- Spend more tokens (and money) than expected
- Run a destructive tool without oversight

This lab gives you the scaffolding to contain those risks. The core insight: **every tool call is a proposal first**. Before execution, the proposal must pass schema validation *and* an approval gate. Only then does the executor run it.

## Architecture

```
                    ┌─────────────┐
                    │   PLANNING  │ ◄── LLM decides next action
                    └──────┬──────┘
                           │ ToolProposal
                           ▼
                    ┌─────────────┐
                    │  PROPOSING  │
                    └──────┬──────┘
                           │
                           ▼
                    ┌─────────────┐
                    │  APPROVING  │ ◄── ApprovalGate rules
                    └──────┬──────┘
                           │
                    ┌──────┴──────┐
                    ▼             ▼
             APPROVED          DENIED
                 │                │
                 ▼                ▼
          ┌────────��────┐   ┌──────────┐
          │ EXECUTING   │   │  FAILED  │
          └──────┬──────┘   └──────────┘
                 │ result
                 ▼
          ┌─────────────┐
          │ REFLECTING  │ ◄── LLM sees result
          └──────┬──────┘
                 │
                 ▼
          (repeat or COMPLETED)
```

## Files

| File | Purpose |
|------|---------|
| `src/tool_schemas.py` | `ToolSchema`, `ToolPermission`, `BUILTIN_TOOLS` catalogue |
| `src/executor.py` | `ToolProposal`, `ToolExecutor`, `ExecutionResult`, tool implementations |
| `src/human_in_loop.py` | `ApprovalGate`, `AutoApprovalGate`, `PolicyGate`, `ConsoleApprovalGate` |
| `src/agent_loop.py` | `AgentPhase`, `AgentConfig`, `AgentState`, `BoundedAgent` |
| `tests/test_agent_loop.py` | Step limit, token budget, timeout, state tracking |
| `tests/test_executor.py` | Validation, approval gates, executor integration |
| `tests/test_edge_cases.py` | Infinite loops, permission violations, error recovery |

## Running

```bash
cd m3-bounded-agent
uv sync
uv run pytest -v
```

## Key Concepts

### Bounds

The `AgentConfig` defines four hard limits:

- **`max_steps`**: Maximum planning→execution cycles before forced completion
- **`max_tokens`**: Cumulative token cost across all tool executions
- **`timeout_seconds`**: Wall-clock timeout from loop start
- **`phase_timeout_seconds`**: Maximum time spent in a single phase

The loop checks all bounds at every phase entry and after each reflection step. If any is exceeded, the agent transitions to `FAILED`.

### Phase Cycle

The agent moves through a strict sequence: `PLANNING → PROPOSING → APPROVING → EXECUTING → REFLECTING → (repeat or COMPLETED)`. Phases cannot be skipped or reordered. The transcript logs every transition with a timestamp.

### Tool Schemas

Each tool has a `ToolSchema` with:

- `name` and `description` (written for an LLM)
- `input_properties` (JSON Schema-style)
- `required_inputs`
- `permission` level (`ALWAYS_ALLOW`, `PROMPT_ONCE`, `PROMPT_EVERY`, `FORBIDDEN`)
- `cost_estimate` (arbitrary units for budgeting)

### Approval Gates

The `ApprovalGate` interface decouples permission logic from tool execution:

- **`AutoApprovalGate`**: Approves everything except `FORBIDDEN` tools (for testing)
- **`PolicyGate`**: Driven by a configurable callback for custom logic
- **`ConsoleApprovalGate`**: Prompts a human on the terminal

Gates use an `ApprovalCache` so `PROMPT_ONCE` tools need only one approval per session.

## Your Task

The provided code is a complete framework. Your job is to:

1. **Read and understand** every source file and test
2. **Run the tests** to confirm everything works (`uv run pytest -v`)
3. **Extend the framework** by adding a new tool (e.g., `delete_file`) with an appropriate permission level
4. **Write a custom policy** using `PolicyGate` that denies all tools operating outside `/tmp/`
5. **Run the full suite** — your additions must not break existing tests

### Stretch Goals

- Implement `BudgetGate` that tracks a monetary budget and denies tools that would exceed it
- Add an `AuditLogger` that writes every proposal, decision, and result to a file
- Build a `RetryGate` that re-proposes denied tools with a modified rationale

## Debugging Tips

- Tests that hang usually mean the step limit or timeout isn't being checked
- `AgentState.transcript` is your trace — print it to see exactly what happened
- Use `AutoApprovalGate` during development, switch to `PolicyGate` for production
- A `FORBIDDEN` tool should never reach execution — check the gate, not the executor