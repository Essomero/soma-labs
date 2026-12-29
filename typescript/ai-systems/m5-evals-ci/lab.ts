#!/usr/bin/env -S deno run -A
/**
 * lab.ts — Interactive lab for Module 5: Evals & CI (m5-evals-ci).
 *
 * Probes:
 *   1 — recallAtK & precisionAtK
 *   2 — MRR & NDCG
 *   3 — faithfulness & completeness
 *   4 — LLM-as-Judge with rubrics
 *   5 — RegressionChecker & baselines
 *   6 — Tracer & spans
 *
 * Each probe exports a pure string result and can be run standalone.
 */

import readline from "node:readline";
import {
  recallAtK,
  precisionAtK,
  MRR,
  NDCG,
  faithfulness,
  completeness,
  evaluateAll,
} from "./src/metrics.ts";
import { LLMJudge, QA_RUBRIC, RETRIEVAL_RUBRIC } from "./src/judge.ts";
import { RegressionChecker, DEFAULT_BASELINES } from "./src/regression.ts";
import { Tracer } from "./src/tracer.ts";
import type { CalibrationSample } from "./src/judge.ts";

// ── Maths formatting helper ──────────────────────────────────────

function pct(n: number): string {
  return (n * 100).toFixed(1) + "%";
}

function frac(n: number, decimals = 3): string {
  return n.toFixed(decimals);
}

// ── Probe 1: recallAtK & precisionAtK ────────────────────────────

export function probeRecallPrecision(): string {
  const relevant = new Set(["doc1", "doc3", "doc5"]);
  const retrieved = ["doc1", "doc2", "doc3", "doc4", "doc5"];

  const r3 = recallAtK(relevant, retrieved, 3);
  const p3 = precisionAtK(relevant, retrieved, 3);
  const r5 = recallAtK(relevant, retrieved, 5);
  const p5 = precisionAtK(relevant, retrieved, 5);

  const lines: string[] = [];
  lines.push("╔══════════════════════════════════════════════╗");
  lines.push("║  Probe 1 — Recall & Precision @K            ║");
  lines.push("╚══════════════════════════════════════════════╝");
  lines.push("");
  lines.push("  Relevant set = {doc1, doc3, doc5}");
  lines.push("  Retrieved    = [doc1, doc2, doc3, doc4, doc5]");
  lines.push("");

  lines.push(`  recall@3    = ${pct(r3)}   (2 of 3 relevant in top 3)`);
  lines.push(`  precision@3 = ${pct(p3)}   (2 of 3 top results relevant)`);
  lines.push(`  recall@5    = ${pct(r5)}   (3 of 3 relevant in full set)`);
  lines.push(`  precision@5 = ${pct(p5)}   (3 of 5 results relevant)`);
  lines.push("");

  lines.push("  ── Key insight ──");
  lines.push("  recall and precision trade off: as K grows, recall");
  lines.push("  rises (more relevant found) but precision may fall");
  lines.push("  (more irrelevant results let in).");
  lines.push("");

  return lines.join("\n");
}

// ── Probe 2: MRR & NDCG ─────────────────────────────────────────

export function probeRanking(): string {
  // Three queries: first relevant at rank 1, 3, and 0 (not found)
  const ranks = [1, 3, 0];
  const mrr = MRR(ranks);

  // Graded relevance for NDCG
  const graded = [3, 2, 1, 0, 1];
  const ndcg3 = NDCG(graded, 3);
  const ndcg5 = NDCG(graded, 5);

  const lines: string[] = [];
  lines.push("╔══════════════════════════════════════════════╗");
  lines.push("║  Probe 2 — MRR & NDCG                       ║");
  lines.push("╚══════════════════════════════════════════════╝");
  lines.push("");
  lines.push("  Query first-relevant ranks: [1, 3, 0 (none)]");
  lines.push(`  MRR  = ${frac(mrr)}   (1/1 + 1/3 + 0) / 3`);
  lines.push("");
  lines.push("  Graded relevance: [3, 2, 1, 0, 1]");
  lines.push(`  NDCG@3  = ${frac(ndcg3)}   (DCG / IDCG at depth 3)`);
  lines.push(`  NDCG@5  = ${frac(ndcg5)}   (DCG / IDCG at depth 5)`);
  lines.push("");
  lines.push("  ── Key insight ──");
  lines.push("  MRR cares only about the FIRST relevant hit.");
  lines.push("  NDCG handles graded relevance and penalises");
  lines.push("  relevant results that appear lower in the list.");
  lines.push("");

  return lines.join("\n");
}

// ── Probe 3: faithfulness & completeness ────────────────────────

export function probeContentEval(): string {
  const claims = [
    "The capital of France is Paris",
    "Paris has a population of 2 million",
    "The Eiffel Tower is in London",
  ];
  const context = [
    "The capital of France is Paris. It is the largest city in France.",
    "Paris has a population of approximately 2.1 million within city limits.",
  ];
  const faithful = faithfulness(claims, context);

  const required = ["Paris", "capital of France", "population"];
  const generated = [
    "Paris is the capital of France. It is a beautiful city.",
  ];
  const complete = completeness(required, generated);

  const lines: string[] = [];
  lines.push("╔══════════════════════════════════════════════╗");
  lines.push("║  Probe 3 — Faithfulness & Completeness      ║");
  lines.push("╚══════════════════════════════════════════════╝");
  lines.push("");
  lines.push("  Faithfulness:");
  lines.push("    Claims:  [capital-of-France, population-2M, London-tower]");
  lines.push("    Context: capital-of-France ✓, population-2.1M ✓, London ✗");
  lines.push(`    Score:   ${pct(faithful)}  (2/3 supported)`);
  lines.push("");
  lines.push("  Completeness:");
  lines.push("    Required: [Paris, capital of France, population]");
  lines.push("    Output:   Paris ✓, capital of France ✓, population ✗");
  lines.push(`    Score:    ${pct(complete)}  (2/3 covered)`);
  lines.push("");
  lines.push("  ── Key insight ──");
  lines.push("  Faithfulness: does the output HALLUCINATE?");
  lines.push("  Completeness: does the output OMIT anything critical?");
  lines.push("  Together they catch the two failure modes of RAG.");
  lines.push("");

  return lines.join("\n");
}

// ── Probe 4: LLM-as-Judge ───────────────────────────────────────

export function probeJudge(): string {
  const judge = new LLMJudge(QA_RUBRIC);

  const good = "The correct answer is 42. This is a clear and concise response.";
  const bad = "The wrong answer is unclear and too long. Not accurate at all.";

  const goodResult = judge.evaluate(good);
  const badResult = judge.evaluate(bad);

  // Calibration samples
  const calSamples: CalibrationSample[] = [
    {
      input: "The correct answer is yes. Clear and brief.",
      rubricScores: { correctness: 1, clarity: 1, conciseness: 1 },
    },
    {
      input: "Wrong. The answer is not mentioned. Vague and rambling text.",
      rubricScores: { correctness: 0, clarity: 0, conciseness: 0 },
    },
    {
      input: "The accurate response covers the topic clearly.",
      rubricScores: { correctness: 1, clarity: 1, conciseness: 0.5 },
    },
  ];
  const calReport = judge.calibrate(calSamples);

  const lines: string[] = [];
  lines.push("╔══════════════════════════════════════════════╗");
  lines.push("║  Probe 4 — LLM-as-Judge                     ║");
  lines.push("╚══════════════════════════════════════════════╝");
  lines.push("");
  lines.push("  Rubric: QA_RUBRIC (correctness × 0.5, clarity × 0.3, conciseness × 0.2)");
  lines.push("");

  lines.push("  ── Good response ──");
  lines.push(`    "${good}"`);
  lines.push(`    Score: ${frac(goodResult.overallScore)}/${judge.getConfig().maxScore}`);
  lines.push(`    Pass:  ${goodResult.passed}`);
  for (const j of goodResult.judgments) {
    lines.push(`    ${j.criterion}: ${j.score} (×${j.weight}) → ${frac(j.weightedScore)}`);
  }
  lines.push("");

  lines.push("  ── Bad response ──");
  lines.push(`    "${bad}"`);
  lines.push(`    Score: ${frac(badResult.overallScore)}/${judge.getConfig().maxScore}`);
  lines.push(`    Pass:  ${badResult.passed}`);
  for (const j of badResult.judgments) {
    lines.push(`    ${j.criterion}: ${j.score} (×${j.weight}) → ${frac(j.weightedScore)}`);
  }
  lines.push("");

  lines.push("  ── Calibration ──");
  lines.push(`    Samples:  ${calReport.sampleCount}`);
  lines.push(`    Overall MAE:  ${frac(calReport.overallMAE)}`);
  lines.push(`    Pass/fail accuracy: ${pct(calReport.passFailAccuracy)}`);
  for (const [name, mae] of Object.entries(calReport.perCriterionMAE)) {
    lines.push(`    MAE (${name}): ${frac(mae)}`);
  }
  lines.push("");
  lines.push("  ── Key insight ──");
  lines.push("  LLM-as-Judge needs calibrated rubrics. Track MAE");
  lines.push("  per criterion and pass/fail accuracy against gold");
  lines.push("  labels to know if your judge is reliable.");
  lines.push("");

  return lines.join("\n");
}

// ── Probe 5: RegressionChecker ──────────────────────────────────

export function probeRegression(): string {
  const checker = new RegressionChecker(DEFAULT_BASELINES);

  // Simulate a successful run
  const goodScores = {
    "recall@3": 0.65,
    "precision@3": 0.55,
    "MRR": 0.72,
    "NDCG": 0.74,
    "faithfulness": 0.85,
    "completeness": 0.72,
  };
  const goodReport = checker.check(goodScores);

  // Simulate a bad run (faithfulness and completeness dropped)
  const badScores = {
    "recall@3": 0.55,
    "precision@3": 0.45,
    "MRR": 0.68,
    "NDCG": 0.60,
    "faithfulness": 0.55,
    "completeness": 0.40,
  };
  const badReport = checker.check(badScores);

  // Update a baseline on improvement
  checker.updateIfImproved("faithfulness", 0.92);
  const updatedBaseline = checker.getBaseline("faithfulness");

  const lines: string[] = [];
  lines.push("╔══════════════════════════════════════════════╗");
  lines.push("║  Probe 5 — Regression Checker               ║");
  lines.push("╚══════════════════════════════════════════════╝");
  lines.push("");
  lines.push("  ── Baselines ──");
  for (const b of DEFAULT_BASELINES) {
    lines.push(`    ${b.metric}: ${frac(b.baseline)} ± ${frac(b.tolerance)}`);
  }
  lines.push("");

  lines.push("  ── All metrics within tolerance ──");
  lines.push(`    ${goodReport.summary}`);
  lines.push("");

  lines.push("  ── Regression detected ──");
  lines.push(`    ${badReport.summary}`);
  for (const r of badReport.results.filter((r) => r.regressed)) {
    lines.push(`    ${r.metric}: baseline ${frac(r.baseline)}, got ${frac(r.newScore)}, tolerated floor ${frac(r.toleratedFloor)}`);
  }
  lines.push("");

  lines.push("  ── Auto-update baseline ──");
  lines.push(`    Improved faithfulness from 0.8 → ${frac(updatedBaseline?.baseline ?? 0)}`);
  lines.push("");

  lines.push("  ── Key insight ──");
  lines.push("  Regression checks in CI prevent silent degradation.");
  lines.push("  Use tolerances to allow natural variance; auto-update");
  lines.push("  baselines when scores genuinely improve.");
  lines.push("");

  return lines.join("\n");
}

// ── Probe 6: Tracer ─────────────────────────────────────────────

export function probeTracer(): string {
  const tracer = new Tracer("demo-eval");
  tracer.start("eval-run", { model: "gpt-4", dataset: "test-v1" });

  tracer.start("retrieval");
  tracer.addEvent("query-embed", { latencyMs: 45 });
  tracer.addEvent("vector-search", { results: 5 });
  tracer.end();

  tracer.start("faithfulness-check");
  tracer.setAttribute("claims", 3);
  tracer.addEvent("check-claim", { index: 0, supported: true });
  tracer.addEvent("check-claim", { index: 1, supported: true });
  tracer.addEvent("check-claim", { index: 2, supported: false });
  tracer.setStatus("warn");
  tracer.end();

  tracer.start("scoring");
  tracer.setAttribute("threshold", 0.7);
  tracer.end();

  const trace = tracer.finish();

  function renderSpan(s: typeof trace.rootSpan, depth = 0): string[] {
    const indent = "  ".repeat(depth);
    const dur = s.durationMs !== null ? `${s.durationMs.toFixed(1)}ms` : "–";
    const lines: string[] = [
      `${indent}[${s.spanId}] ${s.name} (${dur}) [${s.status}]`,
    ];
    for (const evt of s.events) {
      lines.push(`${indent}  → event: ${evt.name}`);
    }
    for (const child of s.children) {
      lines.push(...renderSpan(child, depth + 1));
    }
    return lines;
  }

  const lines: string[] = [];
  lines.push("╔══════════════════════════════════════════════╗");
  lines.push("║  Probe 6 — Tracer & Spans                   ║");
  lines.push("╚══════════════════════════════════════════════╝");
  lines.push("");
  lines.push(`  Trace ID: ${trace.traceId}`);
  lines.push(`  Total:    ${trace.totalDurationMs?.toFixed(1)}ms`);
  lines.push(`  Spans:    ${trace.spans.length}`);
  lines.push("");
  lines.push(...renderSpan(trace.rootSpan));
  lines.push("");
  lines.push("  ── Key insight ──");
  lines.push("  Every eval run should be traced: which stage");
  lines.push("  failed? Which stage is slow? The tracer gives");
  lines.push("  you the observability to answer these in CI.");
  lines.push("");

  return lines.join("\n");
}

// ── Guided tour ───────────────────────────────────────────────

export function runFullTour(): string {
  return [
    probeRecallPrecision(),
    "",
    probeRanking(),
    "",
    probeContentEval(),
    "",
    probeJudge(),
    "",
    probeRegression(),
    "",
    probeTracer(),
  ].join("\n");
}

// ── CLI dispatcher ──────────────────────────────────────────────

function printProbe(n: number): void {
  switch (n) {
    case 1:
      console.log(probeRecallPrecision());
      break;
    case 2:
      console.log(probeRanking());
      break;
    case 3:
      console.log(probeContentEval());
      break;
    case 4:
      console.log(probeJudge());
      break;
    case 5:
      console.log(probeRegression());
      break;
    case 6:
      console.log(probeTracer());
      break;
    default:
      console.log(`Unknown probe: ${n}. Valid: 1–6.`);
  }
}

function waitForEnter(
  rl: readline.Interface,
  promptText: string,
): Promise<void> {
  const { promise, resolve } = Promise.withResolvers<void>();
  rl.question(promptText, () => resolve());
  return promise;
}

export async function runSteppedSession(): Promise<void> {
  const rl = readline.createInterface({
    input: process.stdin,
    output: process.stdout,
  });

  console.log("\n🧪  M5: Evals & CI — Stepped Lab Session\n");
  console.log("Press Enter after each probe to continue.\n");

  for (let i = 1; i <= 6; i++) {
    console.log(`\n── Probe ${i} ──\n`);
    printProbe(i);
    await waitForEnter(rl, "\n[Enter] → next probe ");
  }

  console.log("\n✅ Lab complete. Run `deno test -A tests/test.ts` to verify.\n");
  rl.close();
}

export async function startRepl(): Promise<void> {
  const rl = readline.createInterface({
    input: process.stdin,
    output: process.stdout,
  });

  console.log("\n🧪  M5: Evals & CI — Interactive REPL");
  console.log("Type a probe number (1–6) or 'all' or 'quit'.\n");
  console.log("  1  recall@K / precision@K");
  console.log("  2  MRR / NDCG");
  console.log("  3  Faithfulness / Completeness");
  console.log("  4  LLM-as-Judge");
  console.log("  5  Regression Checker");
  console.log("  6  Tracer");
  console.log("  all     Full tour");
  console.log("  quit    Exit\n");

  const ask = (): void => {
    rl.question("probe> ", (input) => {
      const trimmed = input.trim();
      if (trimmed === "quit" || trimmed === "q" || trimmed === "exit") {
        rl.close();
        return;
      }
      if (trimmed === "all" || trimmed === "tour") {
        console.log(runFullTour());
      } else {
        const n = parseInt(trimmed, 10);
        if (n >= 1 && n <= 6) printProbe(n);
        else console.log("Enter a number 1–6, 'all', or 'quit'.");
      }
      ask();
    });
  };
  ask();
}

function dispatchTopic(topic: string): void {
  switch (topic) {
    case "metrics":
      console.log(probeRecallPrecision());
      console.log("\n" + probeRanking());
      console.log("\n" + probeContentEval());
      break;
    case "judge":
      console.log(probeJudge());
      break;
    case "regression":
      console.log(probeRegression());
      break;
    case "tracer":
      console.log(probeTracer());
      break;
    default:
      console.log(`Unknown topic: ${topic}. Valid: metrics, judge, regression, tracer.`);
  }
}

// ── Entry point ─────────────────────────────────────────────────

const args = process.argv.slice(2);
const firstArg = args[0];

if (firstArg === "--step" || firstArg === "step") {
  await runSteppedSession();
} else if (firstArg === "probe" && args[1]) {
  printProbe(parseInt(args[1], 10));
} else if (firstArg === "--tour" || firstArg === "tour") {
  console.log(runFullTour());
} else if (firstArg?.startsWith("--topic=")) {
  const topic = firstArg.slice("--topic=".length);
  void dispatchTopic(topic);
} else if (firstArg === "--topic" && args[1]) {
  void dispatchTopic(args[1]);
} else {
  await startRepl();
}