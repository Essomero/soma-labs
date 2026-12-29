import { test } from "node:test";
import assert from "node:assert/strict";
import { CrossEncoderReranker } from "../src/reranker.ts";
import { semanticChunk, type Chunk } from "../src/chunking.ts";
import type { ScoredChunk } from "../src/search.ts";

function makeChunk(text: string, index: number): Chunk {
  return {
    id: `test-${String(index).padStart(4, "0")}`,
    text,
    heading: null,
    depth: 0,
    index,
    tokens: Math.ceil(text.length / 4),
  };
}

function toScored(chunks: Chunk[]): ScoredChunk[] {
  return chunks.map((c, i) => ({ chunk: c, score: 1 / (i + 1) }));
}

test("CrossEncoderReranker returns chunks sorted by relevance", () => {
  const reranker = new CrossEncoderReranker();
  const chunks = [
    makeChunk("The brown fox jumps over the dog.", 0),
    makeChunk("Climate change affects polar bears and ice caps.", 1),
    makeChunk("Renewable energy includes solar and wind power.", 2),
  ];

  const results = reranker.rerank("fox dog", toScored(chunks));
  assert.equal(results.length, 3);
  // Top result should be the fox-and-dog chunk
  assert.ok(results[0].relevance > results[1].relevance);
  assert.ok(results[0].chunk.text.includes("fox"));
});

test("CrossEncoderReranker assigns relevance in [0, 1]", () => {
  const reranker = new CrossEncoderReranker();
  const chunks = [
    makeChunk("The quick brown fox jumps over the lazy dog.", 0),
    makeChunk("A completely unrelated passage about quantum physics.", 1),
  ];

  const results = reranker.rerank("fox dog", toScored(chunks));
  for (const r of results) {
    assert.ok(r.relevance >= 0 && r.relevance <= 1, `relevance ${r.relevance} out of [0,1]`);
  }
  assert.ok(results[0].relevance > results[1].relevance, "order should reflect relevance");
});

test("CrossEncoderReranker produces identical results for same input", () => {
  const reranker = new CrossEncoderReranker();
  const chunks = [
    makeChunk("The brown fox jumps over the dog.", 0),
    makeChunk("Climate change affects polar bears and ice caps.", 1),
  ];

  const a = reranker.rerank("fox dog", toScored(chunks));
  const b = reranker.rerank("fox dog", toScored(chunks));
  assert.equal(a.length, b.length);
  for (let i = 0; i < a.length; i++) {
    assert.equal(a[i].relevance, b[i].relevance);
  }
});

test("CrossEncoderReranker handles empty query gracefully", () => {
  const reranker = new CrossEncoderReranker();
  const chunks = [makeChunk("Some text here.", 0)];
  const results = reranker.rerank("", toScored(chunks));
  assert.equal(results.length, 1);
  assert.equal(results[0].relevance, 0);
});

test("CrossEncoderReranker handles empty candidate list", () => {
  const reranker = new CrossEncoderReranker();
  assert.deepStrictEqual(reranker.rerank("query", []), []);
});

test("CrossEncoderReranker bigram overlap boosts relevance", () => {
  const reranker = new CrossEncoderReranker();
  const chunks = [
    makeChunk("brown fox jumps over", 0),
    makeChunk("fox dog cat mouse", 1),
  ];
  const results = reranker.rerank("brown fox", toScored(chunks));
  // "brown fox" as a bigram only appears in chunk 0
  assert.ok(results[0].relevance > results[1].relevance);
});