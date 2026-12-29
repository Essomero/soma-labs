# Architecture Document: AI Systems Capstone

## 1. System Overview

The capstone integrates five independent AI system modules into one cohesive
architecture. Each module addresses a distinct concern in production AI systems,
and the integration layer (`AiSystem`) provides a single entry point.

### Design Goals

- **Modularity**: Each module is independently testable and swappable.
- **Defence in depth**: Safety boundaries, input validation, and output
  sanitisation at every layer.
- **Observability**: Every module exposes inspectable state and produces
  structured results.
- **Rollback safety**: All configuration is snapshotable and recoverable.

---

## 2. Module Responsibilities & Interfaces

### Module 1 — Multi-Provider Proxy (`ProviderRouter`)

**Responsibility**: Abstract LLM dispatch with retry, rate limiting, and
fallback across multiple backends.

**Interface**:
```
complete(messages, model?, temperature?, max_tokens?, tools?) → Message
```

**Trade-offs**:
| Choice | Rationale | Cost |
|--------|-----------|------|
| Synchronous API | Simpler testing and reasoning | Blocks caller; no streaming |
| In-process rate limiter | No external dependency | Lost on restart; not distributed |
| Simple fallback chain | Deterministic ordering | No weighted or adaptive routing |

**Failure modes**:
- All providers exhausted → `RuntimeError` after all retries.
- Rate limiter starvation → legitimate requests fail under burst.
- Provider timeout → blocks the caller for the entire timeout duration.

---

### Module 2 — RAG Pipeline (`RagPipeline`)

**Responsibility**: Ingest documents, chunk them, compute embeddings, store
vectors, and retrieve relevant context.

**Interface**:
```
ingest(document) → int (chunk count)
retrieve(query, top_k?) → list[(Chunk, float)]
query(query, top_k?) → str (formatted context)
```

**Trade-offs**:
| Choice | Rationale | Cost |
|--------|-----------|------|
| In-memory vector store | Zero setup, fast tests | No persistence; limited scale |
| Cosine similarity | Simple, well-understood | Sensitive to embedding quality |
| Fixed chunk size + overlap | Predictable behaviour | Suboptimal for heterogeneous docs |

**Failure modes**:
- Empty store → graceful "No relevant documents" response.
- Very large documents → memory pressure from embeddings.
- Deterministic mock embedder → collisions on identical text.

---

### Module 3 — Bounded Agent (`BoundedAgent`)

**Responsibility**: ReAct-style agent that calls tools within safety constraints.

**Interface**:
```
run(user_input, max_steps?) → str
```

**Trade-offs**:
| Choice | Rationale | Cost |
|--------|-----------|------|
| Keyword-based safety filter | Fast, interpretable | Bypassable with clever phrasing |
| Max depth / max calls limits | Prevents runaway loops | Truncates legitimate long tasks |
| Tool allowlist | Explicit capability control | Requires pre-registration |

**Failure modes**:
- Injection bypass via encoding → attacker circumvents keyword filter.
- Infinite tool loop → stopped by depth/call caps, but wastes quota.
- Tool returns dangerous content → output redaction may still show partial data.

---

### Module 4 — MCP Server (`McpServer`)

**Responsibility**: Expose system capabilities via JSON-RPC following the Model
Context Protocol.

**Interface**:
```
handle(request: McpRequest) → McpResponse
handle_json(raw: str) → str
```

**Trade-offs**:
| Choice | Rationale | Cost |
|--------|-----------|------|
| In-process server | No network overhead | Single-process only |
| Synchronous handlers | Simple call chain | Blocks while tools run |
| JSON-RPC 2.0 | Standard, minimal | No transport abstraction |

**Failure modes**:
- Unknown method → structured JSON-RPC error response.
- Handler exception → caught and returned as internal error.
- Large resource payload → memory spike on read.

---

### Module 5 — Evals / CI (`EvaluationSuite`)

**Responsibility**: Define and run evaluation cases, score results, produce
summary reports.

**Interface**:
```
add_case(case: EvalCase)
run_all() → list[EvalResult]
summary() → dict
```

**Trade-offs**:
| Choice | Rationale | Cost |
|--------|-----------|------|
| Default case library | Ships with batteries | May not match domain |
| Simple scorers (exact, contains) | Deterministic, debuggable | No semantic similarity |
| Synchronous evaluation | Predictable CI runs | Slow for large suites |

**Failure modes**:
- Flaky tests from non-deterministic LLM output → use `contains` scorer.
- Evaluation exception → logged as failed case (graceful degradation).
- Large suite → long CI pipeline times.

---

## 3. Inter-Module Wiring

```
User Input
    │
    ▼
┌─────────────────────────────────────────────┐
│  AiSystem.query(input)                       │
│    └─ BoundedAgent.run(input)               │
│         ├─ SafetyBoundary.check_input()      │  M3
│         ├─ ProviderRouter.complete()          │  M1
│         ├─ [Tool execution]                  │
│         │    ├─ SearchTool → RagPipeline     │  M2
│         │    └─ CalculatorTool               │  M3
│         └─ SafetyBoundary.check_output()     │  M3
└─────────────────────────────────────────────┘
    │
    ▼
  Response

─── MCP Server ────
  Request  ──→  McpServer.handle()
                   ├─ tools/call "query"  ──→ AiSystem.query()
                   ├─ tools/call "ingest"  ──→ RagPipeline.ingest()
                   └─ tools/call "evaluate"──→ EvaluationSuite.run_all()

─── Rollback ────
  RollbackManager.snapshot(system)  →  ConfigSnapshot
  RollbackManager.rollback(id, system) →  restores config from snapshot
```

### Data Flow

1. User calls `AiSystem.query(input)`.
2. `SafetyBoundary.check_input()` filters the raw input.
3. `BoundedAgent` orchestrates: LLM call via `ProviderRouter`, tool execution,
   result accumulation.
4. Each tool call goes through `SafetyBoundary.check_tool()`.
5. Each output passes through `SafetyBoundary.check_output()`.
6. The MCP server wraps this flow behind JSON-RPC.
7. The evaluation suite drives it with predefined cases.
8. The rollback manager captures and restores configuration snapshots.

---

## 4. Failure Mode Catalogue

| Failure | Detection | Mitigation | Recovery |
|---------|-----------|------------|----------|
| All providers down | Router raises after retries | Fallback chain, rate limiting | Monitor and re-register |
| RAG store empty | Empty result from retrieve | Graceful message | Ingest documents |
| Injection bypass | Safety boundary misses | Add patterns, harden filter | Human review |
| MCP handler crash | Caught exception → error response | Defensive coding | Restart server |
| Flaky eval | Non-deterministic output | Use `contains` scorer | Pin LLM version |
| Rollback to bad state | System misbehaves | Snapshots are immutable | Roll forward to known-good |

---

## 5. Testing Strategy

| Layer | Scope | Tests |
|-------|-------|-------|
| Unit | Single class/method | All `Test*` classes in `test_integration.py` |
| Integration | Cross-module wiring | `TestInterModuleIntegration` |
| Adversarial | Attack surface | `test_red_team.py` (15 attack cases) |
| Edge cases | Boundaries | `TestEdgeCases` (unicode, empty, long, special chars) |
| Rollback | State recovery | `TestRollbackManager` (snapshot, rollback, prune) |

---

## 6. Key Decisions

1. **Mock provider by default** — Tests must run without network dependencies.
2. **Keyword safety filter** — Fast and transparent, traded off against
   adversarial robustness. A production system would add ML-based detection.
3. **In-memory vector store** — Suitable for testing and prototyping; replace
   with pgvector, Pinecone, or Cloudflare Vectorize for production.
4. **Synchronous everything** — Keeps the codebase simple and testable. Real
   deployments should add async paths for concurrency.
5. **JSON-RPC for MCP** — Minimal protocol overhead, widely supported. No
   transport binding (could be stdio, HTTP, or WebSocket).
6. **Rollback by config snapshot** — Captures only configuration, not
   conversation state. For full recovery, add database snapshots.

---

## 7. Production Considerations

- **Persistence**: Replace `VectorStore` with a real vector database.
  Persist `RollbackManager` snapshots to S3/R2.
- **Async**: Add `async def` paths to `ProviderRouter.complete()` and
  `BoundedAgent.run()` for concurrent request handling.
- **Observability**: Add OpenTelemetry spans at every module boundary.
- **Authentication**: Add API key validation to the MCP server and
  `AiSystem.query()`.
- **Scaling**: Move `SafetyBoundary` to a sidecar process for hot-reload
  of rule sets.
- **Streaming**: Replace single `Message` responses with streaming tokens
  for better UX.
- **Distributed rate limiting**: Replace in-memory `RateLimiter` with Redis
  or Cloudflare Durable Objects for multi-instance deployments.