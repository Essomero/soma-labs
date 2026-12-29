/**
 * tests/test.ts — Full test suite for M5: Evals & CI.
 *
 * Uses node:test and node:assert/strict.  Run with:
 *   deno test -A tests/test.ts
 *   deno test -A tests/test.ts --filter=<pattern>
 */

import { test } from "node:test";
import assert from "node:assert/strict";

// ── Source imports ──────────────────────────────────────────────

import {
  recallAtK,
  precisionAtK,
  MRR,
  NDCG,
  faithfulness,
  completeness,
  evaluateAll,
} from "../src/metrics.ts";

import {
  LLMJudge,
  QA_RUBRIC,
  RETRIEVAL_RUBRIC,
} from "../src/judge.ts";
import type { CalibrationSample } from "../src/judge.ts";

import {
  RegressionChecker,
  DEFAULT_BASELINES,
} from "../src/regression.ts";
import type { BaselineEntry } from "../src/regression.ts";

import { Tracer } from "../src/tracer.ts";
import type { Trace } from "../src/tracer.ts";

// ── Probe imports (lab.ts) ──────────────────────────────────────

import {
  probeRecallPrecision,
  probeRanking,
  probeContentEval,
  probeJudge,
  probeRegression,
  probeTracer,
  runFullTour,
} from "../lab.ts";

// =================================================================
//  METRICS — recallAtK / precisionAtK
// =================================================================

test("recallAtK: all relevant in top-K", () => {
  const relevant = new Set(["a", "b"]);
  const retrieved = ["a", "b", "c", "d"];
  assert.equal(recallAtK(relevant, retrieved, 2), 1);
  assert.equal(recallAtK(relevant, retrieved, 4), 1);
});

test("recallAtK: partial recall", () => {
  const relevant = new Set(["a", "b", "c"]);
  const retrieved = ["a", "d", "e", "f"];
  assert.equal(recallAtK(relevant, retrieved, 1), 1 / 3);
  assert.equal(recallAtK(relevant, retrieved, 2), 1 / 3);
});

test("recallAtK: zero relevant returns 0", () => {
  const relevant = new Set<string>();
  const retrieved = ["a", "b"];
  assert.equal(recallAtK(relevant, retrieved, 2), 0);
});

test("recallAtK: no matches returns 0", () => {
  const relevant = new Set(["x", "y"]);
  const retrieved = ["a", "b", "c"];
  assert.equal(recallAtK(relevant, retrieved, 3), 0);
});

test("precisionAtK: all top-K relevant", () => {
  const relevant = new Set(["a", "b", "c"]);
  const retrieved = ["a", "b", "c", "d"];
  assert.equal(precisionAtK(relevant, retrieved, 2), 1);
  assert.equal(precisionAtK(relevant, retrieved, 3), 1);
});

test("precisionAtK: partial precision", () => {
  const relevant = new Set(["a", "c"]);
  const retrieved = ["a", "b", "c", "d"];
  assert.equal(precisionAtK(relevant, retrieved, 3), 2 / 3);
});

test("precisionAtK: k=0 returns 0", () => {
  const relevant = new Set(["a"]);
  assert.equal(precisionAtK(relevant, ["a"], 0), 0);
});

test("precisionAtK: no matches returns 0", () => {
  const relevant = new Set(["x"]);
  assert.equal(precisionAtK(relevant, ["a", "b"], 2), 0);
});

// =================================================================
//  METRICS — MRR / NDCG
// =================================================================

test("MRR: perfect first-hit ranks", () => {
  assert.equal(MRR([1, 1, 1]), 1);
});

test("MRR: mixed ranks", () => {
  const result = MRR([1, 3, 5]);
  const expected = (1 / 1 + 1 / 3 + 1 / 5) / 3;
  assert.ok(Math.abs(result - expected) < 0.001);
});

test("MRR: some queries without results", () => {
  const result = MRR([1, 0, 2]);
  const expected = (1 / 1 + 0 + 1 / 2) / 3;
  assert.ok(Math.abs(result - expected) < 0.001);
});

test("MRR: empty input returns 0", () => {
  assert.equal(MRR([]), 0);
});

test("NDCG: perfect ranking scores 1", () => {
  const result = NDCG([3, 2, 1]);
  assert.equal(result, 1);
});

test("NDCG: imperfect ranking less than 1", () => {
  const result = NDCG([1, 2, 3]);
  assert.ok(result < 1);
});

test("NDCG: truncated at K", () => {
  const full = NDCG([3, 2, 1, 0], 3);
  const truncated = NDCG([3, 2, 1], 3);
  assert.equal(full, truncated);
});

test("NDCG: all zero scores returns 0", () => {
  assert.equal(NDCG([0, 0, 0]), 0);
});

test("NDCG: single element", () => {
  assert.equal(NDCG([2], 1), 1);
});

// =================================================================
//  METRICS — faithfulness / completeness
// =================================================================

test("faithfulness: all claims supported", () => {
  const claims = ["capital of France", "orbits the Sun"];
  const ctx = ["Paris is the capital of France.", "Earth orbits the Sun."];
  assert.equal(faithfulness(claims, ctx), 1);
});

test("faithfulness: partial support", () => {
  const claims = ["capital of France", "Mars is made of cheese"];
  const ctx = ["Paris is the capital of France."];
  assert.equal(faithfulness(claims, ctx), 0.5);
});

test("faithfulness: no claims returns 1 (vacuous truth)", () => {
  assert.equal(faithfulness([], ["some context"]), 1);
});

test("faithfulness: no support returns 0", () => {
  const claims = ["Unicorns exist"];
  assert.equal(faithfulness(claims, ["About horses."]), 0);
});

test("completeness: all required info present", () => {
  const required = ["Paris", "capital"];
  const output = ["Paris is the capital of France."];
  assert.equal(completeness(required, output), 1);
});

test("completeness: partial coverage", () => {
  const required = ["Paris", "population", "GDP"];
  const output = ["Paris is the capital."];
  assert.equal(completeness(required, output), 1 / 3);
});

test("completeness: no required info returns 1", () => {
  assert.equal(completeness([], ["anything"]), 1);
});

test("completeness: nothing covered returns 0", () => {
  assert.equal(completeness(["GDP"], ["Paris is capital."]), 0);
});

// =================================================================
//  METRICS — evaluateAll aggregator
// =================================================================

test("evaluateAll: aggregates all metrics", () => {
  const result = evaluateAll({
    relevantItems: new Set(["a"]),
    retrievedItems: ["a", "b"],
    rankScores: [1, 0, 2],
    k: 1,
    claims: ["Paris"],
    context: ["Paris is capital"],
    requiredInfo: ["Paris"],
    generatedContent: ["Paris is capital"],
  });
  assert.equal(result.recallAtK, 1);
  assert.equal(result.precisionAtK, 1);
  assert.ok(result.MRR > 0);
  assert.equal(result.faithfulness, 1);
  assert.equal(result.completeness, 1);
});

// =================================================================
//  JUDGE — LLMJudge with rubrics
// =================================================================

test("Judge: good response passes", () => {
  const judge = new LLMJudge(QA_RUBRIC);
  const result = judge.evaluate(
    "The correct answer is yes. Clear and concise.",
  );
  assert.equal(result.passed, true);
  assert.ok(result.overallScore > 0);
});

test("Judge: bad response fails", () => {
  const judge = new LLMJudge(QA_RUBRIC);
  const result = judge.evaluate(
    "The wrong answer is unclear. Incorrect statement here.",
  );
  assert.equal(result.passed, false);
});

test("Judge: all judgments have correct structure", () => {
  const judge = new LLMJudge(QA_RUBRIC);
  const result = judge.evaluate("The accurate response is clear.");
  assert.equal(result.judgments.length, QA_RUBRIC.length);
  for (const j of result.judgments) {
    assert.ok(typeof j.score === "number");
    assert.ok(j.score >= 0 && j.score <= 1);
    assert.ok(typeof j.criterion === "string");
    assert.ok(typeof j.rationale === "string");
    assert.ok(typeof j.weightedScore === "number");
  }
});

test("Judge: calibration returns metrics", () => {
  const judge = new LLMJudge(QA_RUBRIC);
  const samples: CalibrationSample[] = [
    {
      input: "Correct and clear.",
      rubricScores: { correctness: 1, clarity: 1, conciseness: 1 },
    },
  ];
  const report = judge.calibrate(samples);
  assert.equal(report.sampleCount, 1);
  assert.ok(report.overallMAE >= 0);
  assert.ok(report.passFailAccuracy >= 0);
  assert.ok("correctness" in report.perCriterionMAE);
});

test("Judge: custom rubric", () => {
  const judge = new LLMJudge(RETRIEVAL_RUBRIC);
  const result = judge.evaluate("This result is relevant and on-topic.");
  assert.equal(result.passed, true);
});

test("Judge: config overrides respected", () => {
  const judge = new LLMJudge(QA_RUBRIC, { maxScore: 5, passThreshold: 0.5 });
  assert.equal(judge.getConfig().maxScore, 5);
  assert.equal(judge.getConfig().passThreshold, 0.5);
});

// =================================================================
//  REGRESSION — RegressionChecker
// =================================================================

test("Regression: detects regression when score drops below tolerance", () => {
  const checker = new RegressionChecker([
    { metric: "accuracy", baseline: 0.9, tolerance: 0.05 },
  ]);
  const report = checker.check({ accuracy: 0.8 });
  assert.equal(report.anyRegression, true);
  assert.equal(report.results[0].regressed, true);
});

test("Regression: passes when score within tolerance", () => {
  const checker = new RegressionChecker([
    { metric: "accuracy", baseline: 0.9, tolerance: 0.05 },
  ]);
  const report = checker.check({ accuracy: 0.87 });
  assert.equal(report.anyRegression, false);
});

test("Regression: passes when score exceeds baseline", () => {
  const checker = new RegressionChecker([
    { metric: "accuracy", baseline: 0.9, tolerance: 0.05 },
  ]);
  const report = checker.check({ accuracy: 0.95 });
  assert.equal(report.anyRegression, false);
});

test("Regression: missing metric is reported as regression", () => {
  const checker = new RegressionChecker([
    { metric: "accuracy", baseline: 0.9, tolerance: 0.05 },
  ]);
  const report = checker.check({});
  assert.equal(report.anyRegression, true);
});

test("Regression: no baselines returns clean report", () => {
  const checker = new RegressionChecker();
  const report = checker.check({ accuracy: 0.9 });
  assert.equal(report.anyRegression, false);
  assert.equal(report.results.length, 0);
});

test("Regression: setBaseline and getBaseline round-trip", () => {
  const checker = new RegressionChecker();
  checker.setBaseline({ metric: "f1", baseline: 0.85, tolerance: 0.1 });
  const entry = checker.getBaseline("f1");
  assert.ok(entry !== undefined);
  assert.equal(entry!.baseline, 0.85);
});

test("Regression: removeBaseline returns true and removes", () => {
  const checker = new RegressionChecker(DEFAULT_BASELINES);
  const removed = checker.removeBaseline("recall@3");
  assert.equal(removed, true);
  assert.equal(checker.getBaseline("recall@3"), undefined);
});

test("Regression: updateIfImproved raises baseline", () => {
  const checker = new RegressionChecker([
    { metric: "f1", baseline: 0.8, tolerance: 0.1 },
  ]);
  const updated = checker.updateIfImproved("f1", 0.9);
  assert.equal(updated, true);
  assert.equal(checker.getBaseline("f1")!.baseline, 0.9);
});

test("Regression: updateIfImproved does NOT lower baseline", () => {
  const checker = new RegressionChecker([
    { metric: "f1", baseline: 0.8, tolerance: 0.1 },
  ]);
  const updated = checker.updateIfImproved("f1", 0.7);
  assert.equal(updated, false);
  assert.equal(checker.getBaseline("f1")!.baseline, 0.8);
});

test("Regression: updateIfImproved creates baseline if missing", () => {
  const checker = new RegressionChecker();
  const updated = checker.updateIfImproved("new", 0.75);
  assert.equal(updated, true);
  assert.equal(checker.getBaseline("new")!.baseline, 0.75);
});

test("Regression: count property", () => {
  const checker = new RegressionChecker(DEFAULT_BASELINES);
  assert.equal(checker.count, DEFAULT_BASELINES.length);
});

test("Regression: clear removes all", () => {
  const checker = new RegressionChecker(DEFAULT_BASELINES);
  checker.clear();
  assert.equal(checker.count, 0);
});

test("Regression: getAllBaselines returns all entries", () => {
  const checker = new RegressionChecker(DEFAULT_BASELINES);
  const all = checker.getAllBaselines();
  assert.equal(all.length, DEFAULT_BASELINES.length);
});

// =================================================================
//  TRACER — Tracer with spans
// =================================================================

test("Tracer: basic span lifecycle", () => {
  const tracer = new Tracer("test-1");
  tracer.start("root");
  tracer.end();
  const trace = tracer.finish();
  assert.equal(trace.traceId, "test-1");
  assert.equal(trace.rootSpan.name, "root");
  assert.ok(trace.rootSpan.durationMs! >= 0);
});

test("Tracer: nested spans form a tree", () => {
  const tracer = new Tracer();
  tracer.start("root");
  tracer.start("child");
  tracer.end(); // child
  tracer.end(); // root
  const trace = tracer.finish();
  assert.equal(trace.rootSpan.children.length, 1);
  assert.equal(trace.rootSpan.children[0].name, "child");
  assert.equal(trace.spans.length, 2);
});

test("Tracer: events recorded on spans", () => {
  const tracer = new Tracer();
  tracer.start("op");
  tracer.addEvent("chunk", { size: 1024 });
  tracer.end();
  const trace = tracer.finish();
  assert.equal(trace.rootSpan.events.length, 1);
  assert.equal(trace.rootSpan.events[0].name, "chunk");
});

test("Tracer: setAttribute on active span", () => {
  const tracer = new Tracer();
  tracer.start("op");
  tracer.setAttribute("model", "gpt-4");
  tracer.end();
  const trace = tracer.finish();
  assert.equal(trace.rootSpan.attributes.model, "gpt-4");
});

test("Tracer: setStatus changes status", () => {
  const tracer = new Tracer();
  tracer.start("op");
  tracer.setStatus("error");
  tracer.end();
  const trace = tracer.finish();
  assert.equal(trace.rootSpan.status, "error");
});

test("Tracer: finish ends all open spans", () => {
  const tracer = new Tracer();
  tracer.start("root");
  tracer.start("orphan-child");
  const trace = tracer.finish();
  assert.equal(trace.spans.length, 2);
  assert.ok(trace.rootSpan.endTime !== null);
  assert.ok(trace.totalDurationMs! >= 0);
});

test("Tracer: reset clears state", () => {
  const tracer = new Tracer("old");
  tracer.start("root");
  tracer.end();
  tracer.finish();
  tracer.reset("new-trace");
  tracer.start("fresh");
  tracer.end();
  const trace = tracer.finish();
  assert.equal(trace.traceId, "new-trace");
  assert.equal(trace.rootSpan.name, "fresh");
});

test("Tracer: depth tracks nesting", () => {
  const tracer = new Tracer();
  assert.equal(tracer.depth, 0);
  tracer.start("a");
  assert.equal(tracer.depth, 1);
  tracer.start("b");
  assert.equal(tracer.depth, 2);
  tracer.end();
  assert.equal(tracer.depth, 1);
  tracer.end();
  assert.equal(tracer.depth, 0);
});

// =================================================================
//  PROBES — lab interactive probes produce expected output
// =================================================================

test("probeRecallPrecision: returns formatted output", () => {
  const result = probeRecallPrecision();
  assert.match(result, /recall@3/);
  assert.match(result, /precision@3/);
  assert.ok(result.length > 100);
});

test("probeRanking: returns formatted output", () => {
  const result = probeRanking();
  assert.match(result, /MRR/);
  assert.match(result, /NDCG/);
  assert.ok(result.length > 100);
});

test("probeContentEval: returns formatted output", () => {
  const result = probeContentEval();
  assert.match(result, /Faithfulness/);
  assert.match(result, /Completeness/);
  assert.ok(result.length > 100);
});

test("probeJudge: returns formatted output", () => {
  const result = probeJudge();
  assert.match(result, /LLM-as-Judge/);
  assert.match(result, /Calibration/);
  assert.ok(result.length > 200);
});

test("probeRegression: returns formatted output", () => {
  const result = probeRegression();
  assert.match(result, /Regression/);
  assert.match(result, /baseline/);
  assert.ok(result.length > 200);
});

test("probeTracer: returns formatted output", () => {
  const result = probeTracer();
  assert.match(result, /Tracer/);
  assert.match(result, /Span/);
  assert.ok(result.length > 100);
});

test("runFullTour: includes all probe sections", () => {
  const result = runFullTour();
  assert.ok(result.length > 500);
  assert.match(result, /recall@3/);
  assert.match(result, /MRR/);
  assert.match(result, /Faithfulness/);
  assert.match(result, /LLM-as-Judge/);
  assert.match(result, /Regression/);
  assert.match(result, /Tracer/);
});