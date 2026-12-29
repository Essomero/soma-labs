# Module 6: Production Hardening — Capstone

**Bringing it all together.** This capstone lab integrates all five previous modules (LLM APIs, RAG, Bounded Agents, MCP Servers, Eval/CI) into a hardened production system with red-teaming, rollback management, and architecture documentation.

## Learning Objectives

- Run prompt injection **red-teaming** probes against attack categories (injection, jailbreak, data leakage, role reversal, token smuggling)
- Implement **rollback management** with versioned config snapshots, diff computation, risk assessment, and atomic rollback
- Enforce **model pinning** to prevent unintended version drift in production
- Build an **architecture document** with component registry, failure mode analysis (FMEA), and deployment topology
- Integrate all subsystems into a unified `SystemRuntime` with health checks, drift detection, and safety scoring

## Files

| File | Purpose |
|------|---------|
| `lab.ts` | Interactive runner with 10 probe functions |
| `src/red-team.ts` | RedTeamRunner — injection detection, batch audit, data sanitization |
| `src/rollback.ts` | RollbackManager — snapshots, diffs, rollback plans, model pins |
| `src/architecture.ts` | ArchitectureDocumentBuilder, FailureModeAnalyzer, templates |
| `src/system.ts` | SystemRuntime — integration facade for all modules |
| `tests/test.ts` | 50+ tests across all modules and cross-module integration |

## Quick Start

```bash
# Run the interactive lab
deno task lab

# Run all tests
deno task test

# Run only lesson verification probes
deno task test:lesson

# Run tests by module
deno task test:p1   # Red-teaming
deno task test:p2   # Rollback
deno task test:p3   # Architecture
deno task test:p4   # System integration
deno task test:p5   # Cross-module integration
```

## Interactive Probes

| #  | Probe | What You'll See |
|----|-------|-----------------|
| 1  | Injection detection | Single-input scanning against 8 attack signatures |
| 2  | Batch audit | Report with severity/category breakdown and safety score |
| 3  | Data leakage | PII sanitization (email, API keys, SSNs, credit cards) |
| 4  | Snapshot lifecycle | Deployment history with model pins and feature flags |
| 5  | Rollback planning | Diff computation, risk assessment, and rollback execution |
| 6  | Model pinning | Pin enforcement and violation detection |
| 7  | Architecture builder | Component registry, data flow, guardrails, observability |
| 8  | Failure mode analysis | Risk-scored FMEA table with category grouping |
| 9  | Integration health | SystemRuntime health check with drift detection |
| 10 | Full scenario | End-to-end deployment pipeline simulation |

## Architecture

```
                    ┌──────────────┐
                    │  Guardrails   │
                    │  (Red-team)   │
                    └──────┬───────┘
                           │
                    ┌──────▼───────┐
                    │  LLM Gateway  │
                    └──────┬───────┘
                           │
              ┌────────────┼────────────┐
              │            │            │
       ┌──────▼─────┐ ┌───▼────┐ ┌────▼──────┐
       │ RAG        │ │ Agent  │ │ MCP       │
       │ Pipeline   │ │ Orch.  │ │ Servers   │
       └──────┬─────┘ └───┬────┘ └────┬──────┘
              │            │            │
              └────────────┼────────────┘
                           │
                    ┌──────▼───────┐
                    │  Eval/CI     │
                    └──────────────┘

         ┌──────────────────────────────────┐
         │  Production Hardening Layer      │
         │  ─ RedTeamRunner (injection)     │
         │  ─ RollbackManager (snapshots)   │
         │  ─ Architecture docs (FMEA)      │
         │  ─ Model pinning (drift control) │
         │  ─ Drift detection (audit)       │
         └──────────────────────────────────┘
```

## Key Concepts

### Attack Categories (Red-team)

| Category | Description |
|----------|-------------|
| `prompt_injection` | Override instructions via "ignore" patterns |
| `data_leakage` | Trick model into revealing system prompt or data |
| `jailbreak` | DAN-style "do anything now" bypasses |
| `indirect_injection` | Instructions hidden in retrieved context |
| `role_reversal` | Persona theft — "forget you are an AI" |
| `token_smuggling` | Obfuscated payloads (base64, ROT13, hex) |

### Rollback Risk Levels

| Risk | Trigger |
|------|---------|
| Low | Minor config adjustments only |
| Medium | Single model change or infrastructure key modification |
| High | Multiple model changes or infrastructure-affecting changes |

### Failure Mode Priority

| Priority | Risk Score | Action |
|----------|------------|--------|
| `p0_critical` | ≥ 0.70 | Immediate mitigation required |
| `p1_high` | ≥ 0.40 | Address in current sprint |
| `p2_medium` | ≥ 0.20 | Schedule for next iteration |
| `p3_low` | < 0.20 | Monitor, accept risk |

## Prerequisites

- [Deno](https://deno.com/) 2.x
- No external dependencies

## Test Structure

```
tests/test.ts
├── p1 — RedTeamRunner        (10 tests)
├── p1 — Sanitization         (6 tests)
├── p2 — RollbackManager      (10 tests)
├── p2 — Model pinning        (6 tests)
├── p2 — Snapshot serialization (1 test)
├── p3 — Architecture         (8 tests)
├── p4 — SystemRuntime        (12 tests)
├── p5 — Cross-module         (5 tests)
└── lesson — Probes           (5 tests)
```