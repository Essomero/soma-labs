# Lab: Evals & CI (`m5-evals-ci`)

Hands-on workbench for **Module 5: Evals & CI**.

A lab exists so you drive experiments, not just watch tests pass.
In this lab you build and probe the evaluation infrastructure every
production AI system needs:

1. **Ranking Metrics** — `recallAtK`, `precisionAtK`, `MRR`, `NDCG`
2. **Content Evaluation** — `faithfulness`, `completeness`
3. **LLM-as-Judge** — rubric-driven scoring with calibration
4. **Regression Detection** — baseline tracking for CI pipelines
5. **Tracing** — span-based observability for eval runs

## Quick Start

### Option A: Deno (Recommended)

This workspace uses native TypeScript driven directly by Deno.
No build steps, no `tsconfig`, no `node_modules` required.

```bash
npm run lab          # interactive REPL (type a probe number)
npm run lab:step     # stepped walkthrough of all 6 probes
npm run tour         # full guided tour (all probes at once)

npm run lab:probe-1  # recall@K / precision@K
npm run lab:probe-2  # MRR / NDCG
npm run lab:probe-3  # Faithfulness / Completeness
npm run lab:probe-4  # LLM-as-Judge
npm run lab:probe-5  # Regression Checker
npm run lab:probe-6  # Tracer

npm run lab:metrics      # all metrics probes (1-3)
npm run lab:judge        # LLM-as-Judge probe (4)
npm run lab:regression   # regression probe (5)
npm run lab:tracer       # tracer probe (6)

npm test             # full test suite
npm run test:p1      # recallAtK only
npm run test:p2      # precisionAtK only
npm run test:p3      # MRR + NDCG
npm run test:p4      # faithfulness + completeness
npm run test:judge   # Judge tests
npm run test:regression  # Regression tests
npm run test:tracer      # Tracer tests
npm run test:lesson      # all lesson-relevant tests

npm run typecheck    # static type checking
```

### Option B: Docker Compose

```bash
docker compose run --rm test            # all tests
docker compose run --rm test npm run test:lesson
docker compose run --rm test npm run test:p1
```

## The Drills

### Demo Probes (read, then run)

Each probe is a pure function you can inspect and run:

| Probe | File | Topic |
|-------|------|-------|
| 1 | `src/metrics.ts` | `recallAtK`, `precisionAtK` |
| 2 | `src/metrics.ts` | `MRR`, `NDCG` |
| 3 | `src/metrics.ts` | `faithfulness`, `completeness` |
| 4 | `src/judge.ts` | `LLMJudge` with rubrics and calibration |
| 5 | `src/regression.ts` | `RegressionChecker` with baselines |
| 6 | `src/tracer.ts` | `Tracer` with spans |

### Source Map

```
m5-evals-ci/
├── lab.ts            Interactive runner (REPL, stepped, probe dispatch)
├── src/
│   ├── metrics.ts    Ranking & content evaluation metrics
│   ├── judge.ts      LLM-as-Judge with rubrics, scoring, calibration
│   ├── regression.ts Regression detection with baselines
│   └── tracer.ts     Span-based tracer for eval observability
├── tests/
│   └── test.ts       Full test suite (node:test + node:assert)
├── package.json
└── README.md
```

## Tear Down & Cleanup

```bash
docker compose down --volumes --remove-orphans
docker image prune -f
```

## Key Concepts

### Ranking Metrics
- **recall@K**: fraction of *all relevant items* found in the top-K results
- **precision@K**: fraction of the *top-K results* that are relevant
- **MRR**: average of 1/rank(first relevant hit) across queries — measures how quickly the first good result appears
- **NDCG**: graded relevance normalised by ideal ranking — accounts for multiple levels of relevance

### Content Evaluation
- **Faithfulness**: does the output *hallucinate*? Each claim is checked against source context.
- **Completeness**: does the output *omit* anything critical? Required information is checked for coverage.

### LLM-as-Judge
- Rubrics define weighted criteria with pass/fail keywords
- Each criterion is scored 0–1, then weighted and summed
- Calibration compares judge scores against gold-standard labels
- Track MAE per criterion and pass/fail accuracy over time

### Regression Detection
- Baselines define *expected minimum* scores with tolerance
- CI pipeline checks every run against baselines
- Auto-update baselines when scores genuinely improve
- Tolerances allow natural variance without false alarms

### Tracing
- Spans form a parent-child tree representing an eval run
- Each span records duration, status, attributes, and events
- Finish produces a serialisable trace for storage or display