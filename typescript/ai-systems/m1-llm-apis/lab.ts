#!/usr/bin/env -S deno run --allow-read --allow-env
// ── Module 1: LLM APIs — Interactive Lab ─────────────────────────────────
//
//  Explore token management, conversation compaction, structured output,
//  and provider routing — four core skills for building reliable LLM apps.
//
//  Run:  deno task lab
//  Or:   deno run --allow-read --allow-env lab.ts
// ─────────────────────────────────────────────────────────────────────────────

import { ConversationState } from "./src/conversation.ts";
import {
  parseAndValidate,
  summarySchema,
  summaryBusinessRules,
} from "./src/structured-output.ts";
import { LLMRouter, type ModelConfig } from "./src/router.ts";

const encoder = new TextEncoder();
let stdinBuf = "";

async function prompt(q: string): Promise<string> {
  await Deno.stdout.write(encoder.encode(q));
  while (!stdinBuf.includes("\n")) {
    const chunk = new Uint8Array(1024);
    const n = await Deno.stdin.read(chunk);
    if (n === null || n === 0) {
      const remaining = stdinBuf;
      stdinBuf = "";
      return remaining;
    }
    stdinBuf += new TextDecoder().decode(chunk.subarray(0, n));
  }
  const idx = stdinBuf.indexOf("\n");
  const line = stdinBuf.slice(0, idx);
  stdinBuf = stdinBuf.slice(idx + 1);
  return line.replace(/\r$/, "");
}

// ─────────────────────────────────────────────────────────────────────────────
//  Probe 1 — Token estimation & context window math
// ─────────────────────────────────────────────────────────────────────────────

async function probe_token_estimation(): Promise<void> {
  console.log("\n" + "=".repeat(72));
  console.log("  PROBE 1: Token Estimation & Context Window Math");
  console.log("=".repeat(72));

  const conv = new ConversationState();
  const tokensPerTurn = 100; // arbitrary "typical" turn size

  console.log("\n  ── The Hidden Cost of Long Conversations ──\n");
  console.log("  Every turn in a chat includes the full history in the prompt.");
  console.log("  This means the cost grows O(n²), not O(n).\n");

  console.log(`  ${"Turns".padEnd(10)} ${"Tokens Sent".padEnd(16)} ${"Cost vs 1 Turn".padEnd(16)} ${"Multiplier".padEnd(10)}`);
  console.log(`  ${"─".repeat(8)}   ${"─".repeat(14)}   ${"─".repeat(14)}   ${"─".repeat(10)}`);

  for (const turns of [1, 5, 10, 15, 20]) {
    const costMult = conv.costMultiplier(turns);
    const tokensSent = Math.round(conv.estimateTokens("x".repeat(tokensPerTurn)) * turns * (turns + 1) / 2 / 10);
    console.log(
      `  ${String(turns).padEnd(10)} ${String(tokensSent).padEnd(16)} ${"1 turn".padEnd(16)} ${costMult.toFixed(1).padEnd(10)}`,
    );
  }

  console.log("\n  ⚡ 15 turns send ~44× more tokens than 1 turn — not 15×.");
  console.log("  Token estimation helps you budget before you send.\n");

  // Interactive demo
  const text = await prompt("  Enter some text to estimate its token count: ");
  if (text.trim()) {
    const tokens = conv.estimateTokens(text);
    console.log(`  → ~${tokens} tokens (${tokens * 4} character-equivalents at 4 chars/token)\n`);
  }
}

// ─────────────────────────────────────��───────────────────────────────────────
//  Probe 2 — Conversation compaction
// ─────────────────────────────────────────────────────────────────────────────

async function probe_conversation_compaction(): Promise<void> {
  console.log("\n" + "=".repeat(72));
  console.log("  PROBE 2: Conversation Compaction with Sliding Window");
  console.log("=".repeat(72));

  const conv = new ConversationState({ contextWindow: 350 });
  conv.setSystem("You are a concise assistant. Respond briefly and accurately.");

  console.log("\n  ── Before compaction ──\n");

  // Simulate a long conversation that exceeds budget
  for (let i = 1; i <= 12; i++) {
    conv.addTurn("user", `What is the capital of country ${i}?`);
    conv.addTurn(
      "assistant",
      `The capital of country ${i} is CapitalCity${i}, a city known for its landmarks and cultural heritage.`,
    );
  }

  console.log(`  Turns:        ${conv.turnCount}`);
  console.log(`  Token budget: ${conv.getOptions().contextWindow}`);
  console.log(`  Est. tokens:  ${conv.estimateTotalTokens()}`);

  const removed = conv.compact();

  console.log(`\n  ── After compaction (sliding window, keepRecentTurns=10) ──\n`);
  console.log(`  Turns removed: ${removed}`);
  console.log(`  Turns kept:    ${conv.turnCount}`);
  console.log(`  Est. tokens:   ${conv.estimateTotalTokens()}`);

  const msgs = conv.toMessages();
  console.log(`\n  Kept messages (${msgs.length}):`);
  for (const m of msgs) {
    const preview = m.content.length > 50 ? m.content.slice(0, 47) + "..." : m.content;
    console.log(`    [${m.role.padEnd(9)}] ${preview}`);
  }

  console.log("\n  ✅ Compaction keeps system prompt + most recent turns.");
  console.log("  Adjust keepRecentTurns or contextWindow per model.\n");
}

// ─────────────────────────────────────────────────────────────────────────────
//  Probe 3 — Structured output
// ─────────────────────────────────────────────────────────────────────────────

async function probe_structured_output(): Promise<void> {
  console.log("\n" + "=".repeat(72));
  console.log("  PROBE 3: Structured Output Parsing & Validation");
  console.log("=".repeat(72));

  // Good output
  const goodJson = JSON.stringify({
    title: "LLM APIs in Practice",
    key_points: [
      "Token estimation prevents budget surprises",
      "Sliding window compaction keeps context fresh",
      "Schema validation catches LLM hallucinations early",
    ],
    confidence: 0.92,
    category: "technical",
  });

  console.log("\n  ── Example 1: Valid structured output ──\n");
  console.log(`  Raw: ${goodJson}\n`);
  const r1 = parseAndValidate(goodJson, summarySchema, summaryBusinessRules);
  console.log(`  Valid:          ${r1.valid}`);
  console.log(`  Schema errors:  ${r1.errors.length}`);
  console.log(`  Business rule violations: ${r1.businessErrors.length}`);
  console.log(`  Parsed title:   ${(r1.value as Record<string, unknown>).title}`);

  // Broken output
  const brokenJson = `Here's my analysis: { title: AI, key_points: "just one point", confidence: 2.5, category: "science" }`;

  console.log("\n  ── Example 2: Invalid output (common LLM slip-ups) ──\n");
  console.log(`  Raw: ${brokenJson}\n`);
  const r2 = parseAndValidate(brokenJson, summarySchema, summaryBusinessRules);
  console.log(`  Valid:          ${r2.valid}`);
  console.log(`  Schema errors:`);
  for (const e of r2.errors) {
    console.log(`    ✗ ${e}`);
  }
  console.log(`  Business rule violations:`);
  for (const e of r2.businessErrors) {
    console.log(`    ✗ ${e}`);
  }

  console.log("\n  ✅ Structured output = shape validation + business rules.");
  console.log("  Never trust raw LLM JSON — always parse and validate.\n");
}

// ─────────────────────────────────────────────────────────────────────────────
//  Probe 4 — Provider router
// ─────────────────────────────────────────────────────────────────────────────

async function probe_provider_router(): Promise<void> {
  console.log("\n" + "=".repeat(72));
  console.log("  PROBE 4: Provider Router with Capability Matching");
  console.log("=".repeat(72));

  const models: ModelConfig[] = [
    {
      provider: "openai",
      model: "gpt-4o",
      capabilities: ["chat", "structured-output", "vision", "code-generation", "low-latency"],
      costRank: 3,
      speedRank: 2,
      contextWindow: 128_000,
      label: "GPT-4o",
    },
    {
      provider: "openai",
      model: "gpt-4o-mini",
      capabilities: ["chat", "structured-output", "code-generation", "high-throughput", "low-latency"],
      costRank: 1,
      speedRank: 1,
      contextWindow: 128_000,
      label: "GPT-4o-mini",
    },
    {
      provider: "anthropic",
      model: "claude-opus-4",
      capabilities: ["chat", "structured-output", "reasoning", "code-generation", "large-context", "vision"],
      costRank: 5,
      speedRank: 4,
      contextWindow: 200_000,
      label: "Claude Opus 4",
    },
    {
      provider: "google",
      model: "gemini-2.0-flash",
      capabilities: ["chat", "structured-output", "vision", "audio", "high-throughput", "low-latency", "large-context"],
      costRank: 1,
      speedRank: 1,
      contextWindow: 1_000_000,
      label: "Gemini 2.0 Flash",
    },
  ];

  const router = new LLMRouter();
  router.register(...models);

  const scenarios: Array<{ label: string; required: string[]; preferred?: string[] }> = [
    {
      label: "Basic chat (fastest)",
      required: ["chat"],
    },
    {
      label: "Vision + audio (multimodal)",
      required: ["chat", "vision", "audio"],
    },
    {
      label: "Deep reasoning task",
      required: ["reasoning", "code-generation"],
    },
    {
      label: "High-throughput + structured output",
      required: ["chat", "structured-output"],
      preferred: ["high-throughput", "low-latency"],
    },
  ];

  for (const sc of scenarios) {
    console.log(`\n  ── Scenario: ${sc.label} ──\n`);
    console.log(`  Required:   ${sc.required.join(", ")}`);
    if (sc.preferred?.length) {
      console.log(`  Preferred:  ${sc.preferred.join(", ")}`);
    }

    const result = router.select(
      sc.required as Array<"chat" | "structured-output" | "vision" | "audio" | "reasoning" | "code-generation" | "high-throughput" | "low-latency" | "large-context" | "function-calling">,
      sc.preferred as Array<"chat" | "structured-output" | "vision" | "audio" | "reasoning" | "code-generation" | "high-throughput" | "low-latency" | "large-context" | "function-calling"> | undefined,
    );

    console.log(`  Selected:   ${result.selected ? `${result.selected.label} (${result.selected.provider} / ${result.selected.model})` : "NONE"}`);
    console.log(`  Score:      ${result.score.toFixed(2)}`);

    if (result.fallbackChain.length > 1) {
      console.log(`  Fallback chain:`);
      for (const m of result.fallbackChain) {
        console.log(`    → ${m.label}`);
      }
    }
  }

  console.log("\n  ✅ The router matches capabilities, not model names.");
  console.log("  Swap providers without changing application code.\n");
}

// ─────────────────────────────────────────────────────────────────────────────
//  Main / REPL
// ─────────────────────────────────────────────────────────────────────────────

async function showMenu(): Promise<string> {
  console.log("\n" + "─".repeat(72));
  console.log("  AI SYSTEMS ENGINEERING  –  Module 1: LLM APIs");
  console.log("─".repeat(72));
  console.log("  1  Token estimation & context window math");
  console.log("  2  Conversation compaction with sliding window");
  console.log("  3  Structured output parsing & validation");
  console.log("  4  Provider router with capability matching");
  console.log("  a  Run all probes");
  console.log("  q  Quit");
  console.log("─".repeat(72));
  return prompt("  Choose a probe (1-4, a, q): ");
}

async function main(): Promise<void> {
  console.log("\n  Welcome to Module 1: LLM APIs");
  console.log("  This lab explores four critical skills for building reliable");
  console.log("  LLM-powered applications.\n");

  let running = true;
  while (running) {
    const choice = (await showMenu()).trim().toLowerCase();

    if (!choice) {
      running = false;
      break;
    }

    switch (choice) {
      case "1":
        await probe_token_estimation();
        break;
      case "2":
        await probe_conversation_compaction();
        break;
      case "3":
        await probe_structured_output();
        break;
      case "4":
        await probe_provider_router();
        break;
      case "a": {
        await probe_token_estimation();
        await probe_conversation_compaction();
        await probe_structured_output();
        await probe_provider_router();
        break;
      }
      case "q":
        running = false;
        break;
      default:
        console.log("  Unknown option. Try 1-4, a, or q.");
    }
  }

  console.log("\n  Goodbye. Build reliable LLM apps.\n");
}

await main();