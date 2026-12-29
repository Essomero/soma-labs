# Module 1: Multi-Provider LLM Proxy

Build the core infrastructure for routing requests across multiple LLM providers,
managing conversation state, validating structured outputs, and handling streaming
responses.

## Learning Objectives

By the end of this lab you will be able to:

- Model LLM capabilities and select the best provider for a given task
- Manage conversation history with automatic compaction
- Validate structured outputs from LLMs with Pydantic and business rules
- Parse Server-Sent Events (SSE) streams and track token usage

## Structure

```
m1-multi-provider-proxy/
├── README.md
├── pyproject.toml
├── src/
│   ├── provider_router.py   # LLM Router with ModelConfig, Capability enum
│   ├── conversation.py       # Conversation state manager with compaction
│   ├── structured_output.py  # Pydantic models with post-schema validation
│   └── stream_handler.py     # SSE streaming handler with token tracking
└── tests/
    ├── test_router.py
    ├── test_conversation.py
    └── test_structured_output.py
```

## Setup

```bash
uv sync
```

Run the tests:

```bash
uv run pytest -v tests/
```

## Modules

### 1. Provider Router (`src/provider_router.py`)

The `Router` maintains a registry of `ModelConfig` entries — each describing
a model's capabilities, cost, and provider.  The `select()` method finds the
best match given a set of required `Capability` values.

**What it exercises:**

| Test | What it covers |
|---|---|
| `test_select_chat_models` | Basic capability matching |
| `test_select_sorted_by_cost` | Cost-aware sorting (cheapest first) |
| `test_select_by_provider` | Provider filtering |
| `test_select_by_max_cost` | Budget-constrained selection |
| `test_fallback_drops_vision` | Automatic capability fallback |
| `test_register_and_select_custom` | Extending the registry at runtime |

**Key concepts:**

- `Capability` enum: `CHAT`, `COMPLETION`, `EMBEDDING`, `FUNCTION_CALLING`, `STREAMING`, `VISION`, `JSON_MODE`
- Fallback drops non-essential capabilities in priority order when no model
  satisfies the strict requirement set
- Built-in registry of 8 models across 5 providers (OpenAI, Anthropic, Google,
  Together, DeepSeek)

### 2. Conversation Manager (`src/conversation.py`)

`ConversationState` holds an ordered list of `Message` objects and tracks
cumulative token usage.  When the conversation grows beyond a configurable
budget, `compact()` summarises older turns while preserving the system prompt
and recent context.

**What it exercises:**

| Test | What it covers |
|---|---|
| `test_compact_removes_tokens` | Basic compaction |
| `test_compact_preserves_system_prompt` | System prompt survives trimming |
| `test_compact_preserves_recent_turns` | Recent messages kept intact |
| `test_compact_with_summary_placeholder` | Old turns become a summary message |
| `test_to_openai_messages` | Export to OpenAI API format |
| `test_to_anthropic_messages` | Export to Anthropic API format (separate system) |

**Key concepts:**

- Token estimation: character-based heuristic (~4 chars per token)
- Compaction strategy: summarise oldest turns, then drop pairs if still over budget
- Export helpers: `to_openai_messages()` and `to_anthropic_messages()` for
  provider-specific API formats

### 3. Structured Output (`src/structured_output.py`)

Three Pydantic models with business-rule validation beyond type annotations:

- **`CodeReviewFinding`** — severity-based rules (critical/high must include a
  suggestion; low/info line-end constraints; severity-category consistency)
- **`ClassificationResult`** — confidence-dependent rules (high confidence needs
  supporting evidence; negative + high confidence requires criticism flag)
- **`QueryPlan`** — decomposition validation (parallel steps cannot have
  dependencies)

**What it exercises:**

| Test | What it covers |
|---|---|
| `test_critical_requires_suggestion` | Post-schema validation fires |
| `test_low_with_line_end_equal_to_start_raises` | Range business rule |
| `test_high_confidence_needs_evidence` | Confidence-dependent constraint |
| `test_parallel_with_depends_on_raises` | Query plan consistency |
| `test_validate_or_errors_utility` | Safe parsing without exceptions |

**Key concepts:**

- Pydantic `@field_validator` for per-field checks
- `@model_validator(mode="after")` for cross-field business rules
- `validate_or_errors()` utility returns either a model or structured errors
  (never raises)

### 4. Stream Handler (`src/stream_handler.py`)

The `StreamHandler` wraps an `httpx` streaming response, parses SSE events,
and yields `StreamToken` objects.  A `TokenTracker` accumulates statistics
(chunks, characters, estimated tokens, duration, tokens/second).

**Key components:**

- `parse_sse_lines()` — raw SSE parser conforming to the
  `text/event-stream` specification
- `StreamHandler.stream()` — async generator yielding tokens
- `accumulate_text()` / `accumulate_tool_calls()` — convenience helpers
- `TokenTracker.summary()` — dictionary of performance metrics

## Extension Ideas

- Add a `tokenizer` parameter to `ConversationState` so callers can plug in
  real tokenizers (tiktoken, Anthropic's tokeniser)
- Implement rate-limit awareness in `Router.select()` — prefer models that
  haven't hit their RPM/TPM limit
- Add caching to the router so repeated selections are O(1)
- Implement a `StreamHandler` that reconnects on transient errors