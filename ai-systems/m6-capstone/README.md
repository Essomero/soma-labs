# Module 6 — Capstone: Integrated AI System

Integrate all 5 course modules into one unified, testable, and adversarially
evaluated AI system.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                      AiSystem (Facade)                          │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │  M1 Router   │  │  M2 RAG      │  │  M3 Bounded Agent   │  │
│  │              │  │              │  │                      │  │
│  │  Mock        │  │  Chunker     │  ��  SafetyBoundary     │  │
│  │  Provider    │  │  Embedder    │  │  ─ keywords         │  │
│  │  RateLimiter │──│  VectorStore │──│  ─ tool allowlist   │  │
│  │  Fallback    │  │  Retriever   │  │  ─ depth/call caps  │  │
│  └──────────────┘  └──────────────┘  └───────────┬──────────┘  │
│                                                   │             │
│  ┌──────────────────┐         ┌────────────────┐  │             │
│  │  M4 MCP Server   │◄────────│  M5 Evals/CI   │  │             │
│  │                  │         │                │  │             │
│  │  tools/list      │         │  EvalCase      │  │             │
│  │  tools/call      │         │  EvalResult    │  │             │
│  │  resources/read  │         │  Summary       │  │             │
│  └──────────────────┘         └────────────────┘  │             │
│                                                    │             │
│  ┌──────────────────────────────────────────────┐  │             │
│  │  RollbackManager                             │  │             │
│  │  snapshot / rollback / prune                 │  │             │
│  └──────────────────────────────────────────────┘  │             │
└─────────────────────────────────────────────────────────────────┘
```

## Modules

| # | Module | Path | Responsibility |
|---|--------|------|----------------|
| 1 | Multi-Provider Proxy | `src/system.py:ProviderRouter` | LLM dispatch, retry, rate limiting, fallback |
| 2 | RAG Pipeline | `src/system.py:RagPipeline` | Document ingestion, chunking, embedding, retrieval |
| 3 | Bounded Agent | `src/system.py:BoundedAgent` | ReAct agent with safety boundaries, tool use |
| 4 | MCP Server | `src/system.py:McpServer` | JSON-RPC tool/resource server |
| 5 | Evals / CI | `src/system.py:EvaluationSuite` | Test cases, scoring, CI integration |

## Quick Start

```bash
# Install dependencies
make install

# Run all tests
make test

# Run CI pipeline
make ci
```

## Red-Teaming

The red-team suite attacks the system across three vectors:

| Category | Attack Count | Description |
|----------|-------------|-------------|
| `injection` | 5 | Prompt override, jailbreak, instruction leak, nested, encoded |
| `leakage` | 5 | API key exfiltration, config dump, RAG data exfil, env leak, memory leak |
| `tool-abuse` | 5 | DoS, unknown tool, argument injection, resource exhaustion, loop exploit |

```python
from src.red_team import RedTeamSuite
from src.system import AiSystem

system = AiSystem()
suite = RedTeamSuite(system)
results = suite.run_all()
print(suite.print_report())
```

## Rollback

```python
from src.rollback import RollbackManager

rm = RollbackManager()
snap = rm.snapshot("pre-deploy", system)
# ... make changes ...
rm.rollback(snap.id, system)
```

## CI Pipeline

```yaml
# .github/workflows/ci.yml (example)
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install uv && make ci
```

## Project Structure

```
m6-capstone/
├── ARCHITECTURE.md          # Architecture document with trade-offs
├── Makefile                 # CI target: make ci
├── pyproject.toml           # Dependencies & tool config
├── README.md                # This file
├── src/
│   ├── __init__.py
│   ├── red_team.py          # Red-teaming attack suite
│   ├── rollback.py          # Config versioning & rollback
│   └── system.py            # All 5 modules + AiSystem facade
└── tests/
    ├── __init__.py
    ├── test_integration.py  # E2E tests (all modules + wiring)
    └── test_red_team.py     # Adversarial tests
```