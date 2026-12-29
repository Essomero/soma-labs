# Module 1: LLM APIs

Four core skills for building reliable LLM-powered applications: token management, conversation compaction, structured output, and provider routing.

## Structure

```
m1-llm-apis/
├── lab.ts                    # Interactive lab runner with 4 probes
├── package.json              # Scripts: lab, test, test:lesson, etc.
├── README.md
├── src/
│   ├── conversation.ts       # ConversationState: addTurn, compact, estimateTokens
│   ├── structured-output.ts  # parseAndValidate: JSON schema + business rules
│   └── router.ts             # LLMRouter: capability-based model selection + fallback
└── tests/
    ├── conversation.test.ts
    ├── structured-output.test.ts
    └── router.test.ts
```

## Quick Start

```bash
# Run the interactive lab
deno task lab

# Run all tests
deno task test

# Run tests for a single module
deno task test:conversation
deno task test:structured-output
deno task test:router
```

## Probes

### 1 — Token Estimation & Context Window Math

Why sending 15 chat turns costs ~44× more than a single turn — not 15×. Every turn includes the full history, so token usage grows `O(n²)`.

**Key concepts**: token estimation heuristics, context windows, cost awareness before sending.

### 2 — Conversation Compaction with Sliding Window

When a conversation exceeds the context window, you need to drop old turns while keeping the system prompt and recent context.

**Key concepts**: sliding window, `keepRecentTurns`, compaction triggers, token budget enforcement.

### 3 — Structured Output Parsing & Validation

LLMs output text, not JSON. `parseAndValidate` parses the raw response, validates against a JSON Schema, then runs business-rule checks.

**Key concepts**: JSON parsing resilience, schema validation, type/bound checking, post-validation business rules.

### 4 — Provider Router with Capability Matching

Don't hardcode model names. Register models with their capabilities; the router selects the best model for the task.

**Key concepts**: capability-based routing, required vs preferred capabilities, fallback chains, cost-aware selection.

## Running Tests

```bash
deno task test              # All tests
deno task test:conversation
deno task test:structured-output
deno task test:router
```

## Module Structure

| File | Exports | Purpose |
|---|---|---|
| `src/conversation.ts` | `ConversationState`, `Message`, `ConversationOptions` | Turn management, token estimation, compaction |
| `src/structured-output.ts` | `parseAndValidate`, `JsonSchema`, `ParseResult`, `BusinessRule` | Schema validation + business rule checking |
| `src/router.ts` | `LLMRouter`, `ModelConfig`, `ModelCapability`, `SelectResult` | Capability matching, model selection, fallback |
| `lab.ts` | — | Interactive REPL with all 4 probes |