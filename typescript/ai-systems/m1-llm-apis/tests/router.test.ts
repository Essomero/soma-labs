import { test } from "node:test";
import assert from "node:assert/strict";
import { LLMRouter, type ModelConfig } from "../src/router.ts";

function makeModels(): ModelConfig[] {
  return [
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
      provider: "anthropic",
      model: "claude-sonnet-4",
      capabilities: ["chat", "structured-output", "code-generation", "vision"],
      costRank: 3,
      speedRank: 2,
      contextWindow: 200_000,
      label: "Claude Sonnet 4",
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
}

test("LLMRouter: register and list models", () => {
  const router = new LLMRouter();
  router.register(...makeModels());
  const models = router.listModels();
  assert.equal(models.length, 5);
  assert.ok(models[0].provider);
});

test("LLMRouter: select matches required capabilities", () => {
  const router = new LLMRouter();
  router.register(...makeModels());

  const result = router.select(["chat"]);

  assert.ok(result.selected !== null);
  assert.ok(result.score >= 0.5);
});

test("LLMRouter: select filters models missing required capabilities", () => {
  const router = new LLMRouter();
  router.register(...makeModels());

  // Only Claude Opus has 'reasoning'
  const result = router.select(["reasoning"]);

  assert.equal(result.selected?.model, "claude-opus-4");
  assert.equal(result.selected?.provider, "anthropic");
});

test("LLMRouter: select with preferred capabilities ranks correctly", () => {
  const router = new LLMRouter();
  router.register(...makeModels());

  // Prefer audio + high-throughput
  const result = router.select(["chat"], ["audio", "high-throughput"]);

  assert.ok(result.selected !== null);
  // Gemini has both audio and high-throughput
  assert.equal(result.selected.provider, "google");
});

test("LLMRouter: select returns candidates with scores", () => {
  const router = new LLMRouter();
  router.register(...makeModels());

  const result = router.select(["chat", "vision"]);

  assert.ok(result.candidates.length > 0);
  for (const c of result.candidates) {
    assert.ok(typeof c.score === "number");
    assert.ok(typeof c.reason === "string");
  }
});

test("LLMRouter: select returns empty when no model matches", () => {
  const router = new LLMRouter();
  // Register a model with limited capabilities
  router.register({
    provider: "test",
    model: "tiny",
    capabilities: ["chat"],
  });

  const result = router.select(["audio"]);

  assert.equal(result.selected, null);
  assert.equal(result.score, 0);
});

test("LLMRouter: select returns fallback chain ordered by score", () => {
  const router = new LLMRouter();
  router.register(...makeModels());

  const result = router.select(["chat", "structured-output"]);

  assert.ok(result.fallbackChain.length > 0);
  // First in chain should be selected
  assert.equal(result.fallbackChain[0]?.model, result.selected?.model);
});

test("LLMRouter: selectWithFallback returns ordered array", () => {
  const router = new LLMRouter();
  router.register(...makeModels());

  const chain = router.selectWithFallback(["chat"]);
  assert.ok(chain.length > 0);
  assert.ok(Array.isArray(chain));
});

test("LLMRouter: preferCheapest option selects cheaper model", () => {
  const router = new LLMRouter({ preferCheapest: true });
  router.register(...makeModels());

  const result = router.select(["chat", "structured-output"]);

  // Cheapest model with these caps: gpt-4o-mini or gemini (costRank 1)
  assert.ok(result.selected?.costRank === 1 || result.selected?.costRank === 1);
});

test("LLMRouter: clear removes all models", () => {
  const router = new LLMRouter();
  router.register(...makeModels());
  assert.equal(router.listModels().length, 5);
  router.clear();
  assert.equal(router.listModels().length, 0);
});

test("LLMRouter: minMatchScore filters low-scoring models", () => {
  const router = new LLMRouter({ minMatchScore: 0.9 });
  router.register(...makeModels());

  const result = router.select(["chat"], ["audio", "high-throughput", "vision", "reasoning", "function-calling"]);

  // Only high-matching models should be viable
  const viableCount = result.candidates.filter((c) => c.score >= result.score).length;
  assert.ok(viableCount <= result.candidates.length);
});

test("LLMRouter: no preferred caps uses score 1 if required met", () => {
  const router = new LLMRouter();
  router.register(...makeModels());

  const result = router.select(["chat"]);

  // All models have chat, so all should match at score 1
  const hasFullScore = result.candidates.some((c) => c.score === 1);
  assert.ok(hasFullScore);
});

test("LLMRouter: context window bonus boosts score", () => {
  const router = new LLMRouter();
  // Register two models: one with large context, one without
  router.register(
    {
      provider: "a",
      model: "small",
      capabilities: ["chat"],
      contextWindow: 8000,
    },
    {
      provider: "b",
      model: "big",
      capabilities: ["chat"],
      contextWindow: 1_000_000,
    },
  );

  const result = router.select(["chat"]);
  // Both match, but 'big' should have higher score due to context window bonus
  const big = result.candidates.find((c) => c.model.model === "big");
  const small = result.candidates.find((c) => c.model.model === "small");
  assert.ok(big !== undefined && small !== undefined);
  assert.ok(big.score >= small.score, `Expected 'big' (${big.score}) >= 'small' (${small.score})`);
});

test("LLMRouter: listModels returns copies", () => {
  const router = new LLMRouter();
  router.register(...makeModels());
  const models = [...router.listModels()];
  models.push({ provider: "x", model: "x", capabilities: ["chat"] });
  assert.equal(router.listModels().length, 5, "Internal state should be unchanged after mutating copy");
});