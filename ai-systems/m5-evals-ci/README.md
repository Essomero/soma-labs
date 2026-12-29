# Module 5 — Evaluation Suites & CI for AI Systems

**Goal**: Build an evaluation harness for an AI system (retriever + generator),
compute standard information-retrieval and text-generation metrics, and wire
everything into a CI pipeline that catches regressions.

## What you'll learn

- How to define a **golden set** of ground-truth test cases.
- **Retrieval metrics**: Recall@k, Precision@k, Mean Reciprocal Rank (MRR),
  Normalised Discounted Cumulative Gain (NDCG@k).
- **Generation metrics**: Exact match, token-level F1, BLEU, ROUGE-L.
- How to build a configurable **eval runner** that exercises the system and
  aggregates scores.
- How to add **end-to-end tracing** so every query's path through the system
  is observable.
- How to implement **regression detection** — comparing a new run against a
  stored baseline.
- How to wire everything into **GitHub Actions** so evals run on every push
  and PR.

## Project structure

```
m5-evals-ci/
├── README.md
├── pyproject.toml
├── src/
│   ├── golden_set.py        # GoldenTestCase, sample golden set
│   ├── metrics.py           # retrieval & generation metric functions
│   ├── evaluator.py         # EvalRunner, EvalResult
│   ├── tracer.py            # Tracer, TraceSpan
│   └── regression_check.py  # RegressionChecker, RegressionReport
├── tests/
│   ├── test_metrics.py      # unit tests for every metric
│   └── test_evaluator.py    # tests for the eval runner
└── .github/workflows/
    └── evals.yml            # CI workflow (unit tests + eval run + regression)
```

## Setup

```bash
cd m5-evals-ci
uv sync
```

## Running tests

```bash
uv run pytest tests/ -v
```

## Running evals

```bash
uv run python -c "
from src.evaluator import EvalRunner
from src.golden_set import SAMPLE_GOLDEN_SET

doc_map = {tc.query: list(tc.expected_doc_ids) for tc in SAMPLE_GOLDEN_SET}
answer_map = {tc.query: tc.expected_answer for tc in SAMPLE_GOLDEN_SET
              if tc.expected_answer is not None}

def stub_retrieve(query, *, top_k=10):
    return doc_map.get(query, [])[:top_k]

def stub_generate(prompt):
    return answer_map.get(prompt, '')

runner = EvalRunner()
result = runner.evaluate(SAMPLE_GOLDEN_SET, retrieve=stub_retrieve, generate=stub_generate)
print(result.summary())
result.save('eval-results.json')
"
```

## Tracing

Each eval run can collect fine-grained trace spans that capture every stage
of the pipeline. Spans nest, record inputs and outputs, and serialise to
newline-delimited JSON:

```python
from src.tracer import Tracer

tracer = Tracer()
with tracer.span("eval_pipeline") as root:
    with tracer.span("retrieve", parent=root) as span:
        span.set_input(query="…")
        docs = retriever("…")
        span.set_output(docs=docs)
tracer.dump("trace.jsonl")
```

## Regression detection

Run evals, then compare the result against a stored baseline:

```python
from src.evaluator import EvalResult
from src.regression_check import RegressionChecker

baseline = EvalResult.load("baseline.json")
current = EvalResult.load("eval-results.json")

checker = RegressionChecker(tolerance=0.05)
report = checker.check(baseline, current)
print(report.summary())

if report.has_regressions:
    exit(1)
```

## CI workflow (`.github/workflows/evals.yml`)

Three jobs:

| Job | Trigger | What it does |
|-----|---------|-------------|
| `test` | push, PR | Runs `pytest` unit tests |
| `eval-run` | push, PR | Runs evals against golden set, checks regressions, uploads artifacts |
| `regression-check` | scheduled (add `on: schedule: …`) | Re-runs evals and compares against stored baseline |

## Exercise

1. **Add a new metric**: Implement `Precision` (macro-averaged across queries)
   in `src/metrics.py` and wire it into `EvalRunner._compute_retrieval`.
2. **Break the stub**: Modify `stub_retrieve` to return the wrong docs for one
   query. Run the evals and confirm the regression check catches it.
3. **Add your own golden set**: Create a `SAMPLE_GOLDEN_SET` for a domain you
   care about (e.g. finance, legal, medicine). Run evals against it.
4. **Visualise traces**: Write a small script that reads `trace.jsonl` and
   produces a timeline or tree diagram of spans.
5. **CI integration**: Point the workflow at your own retriever/generator
   (e.g. via a REST API) and run evals against production.