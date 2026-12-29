import { test } from "node:test";
import assert from "node:assert/strict";
import { VectorIndex, BM25Index, reciprocalRankFusion, embed } from "../src/search.ts";
import { semanticChunk, type Chunk } from "../src/chunking.ts";

/* Shared test corpus */
const CORPUS = [
  "The quick brown fox jumps over the lazy dog.",
  "A fast brown fox leaps over a sleepy dog.",
  "The lazy dog sleeps under the brown fox.",
  "Climate change impacts global weather patterns.",
  "Renewable energy reduces carbon emissions.",
];

function buildChunks(): Chunk[] {
  const text = CORPUS.map((s, i) => `# Doc ${i + 1}\n${s}`).join("\n\n");
  return semanticChunk(text, 512);
}

test("VectorIndex indexes and retrieves by cosine similarity", () => {
  const vi = new VectorIndex();
  const chunks = buildChunks();
  for (const c of chunks) vi.addEmbed(c);

  assert.equal(vi.size, 5);
  const results = vi.search("fox dog");
  assert.ok(results.length > 0);
  assert.ok(results[0].score > 0, "top result should have positive cosine similarity");
  // All same corpus scores survive normalisation
  for (const r of results) {
    assert.ok(typeof r.chunk.id === "string");
    assert.ok(typeof r.score === "number");
  }
});

test("VectorIndex search returns topK results", () => {
  const vi = new VectorIndex();
  const chunks = buildChunks();
  for (const c of chunks) vi.addEmbed(c);

  assert.equal(vi.search("fox", 3).length, 3);
  assert.equal(vi.search("fox", 1).length, 1);
  assert.equal(vi.search("fox", 10).length, 5); // capped by corpus size
});

test("VectorIndex with custom precomputed embed", () => {
  const vi = new VectorIndex();
  const chunks = buildChunks();
  for (const c of chunks) vi.add(c, embed(c.text, 128));
  assert.equal(vi.size, 5);
  const results = vi.search("brown fox");
  assert.ok(results.length > 0);
  assert.ok(results[0].score > 0);
});

test("BM25Index returns relevant results", () => {
  const bm25 = new BM25Index();
  const chunks = buildChunks();
  for (const c of chunks) bm25.add(c);

  assert.equal(bm25.size, 5);
  const results = bm25.search("fox dog");
  assert.ok(results.length > 0);
  // BM25 matches exact terms, so "fox" and "dog" docs rank higher
  const top = results[0];
  assert.ok(top.score > 0);
  assert.ok(top.chunk.text.toLowerCase().includes("fox"));
});

test("BM25Index handles empty query gracefully", () => {
  const bm25 = new BM25Index();
  const chunks = buildChunks();
  for (const c of chunks) bm25.add(c);
  assert.deepStrictEqual(bm25.search(""), []);
});

test("BM25Index handles empty index gracefully", () => {
  const bm25 = new BM25Index();
  assert.deepStrictEqual(bm25.search("fox"), []);
});

test("reciprocalRankFusion merges ranked lists", () => {
  const chunks = buildChunks();
  const listA = chunks.map((c, i) => ({ chunk: c, score: 1 / (i + 1) }));
  const listB = [...chunks].reverse().map((c, i) => ({ chunk: c, score: 1 / (i + 1) }));

  const fused = reciprocalRankFusion([listA, listB], 60, 3);
  assert.equal(fused.length, 3);
  assert.ok(fused[0].score > 0);
  // Fusion score should be reciprocal-rank sum
  for (const f of fused) {
    assert.ok(f.score > 0);
  }
});

test("reciprocalRankFusion with only one list", () => {
  const chunks = buildChunks();
  const list = chunks.map((c, i) => ({ chunk: c, score: 1 / (i + 1) }));
  const fused = reciprocalRankFusion([list], 60, 2);
  assert.equal(fused.length, 2);
});

test("embed returns normalised vector of correct size", () => {
  const v = embed("hello world", 64);
  assert.equal(v.length, 64);
  // L2 norm should be ~1
  const norm = Math.sqrt(Array.from(v).reduce((s, x) => s + x * x, 0));
  assert.ok(Math.abs(norm - 1) < 1e-10, `expected norm ≈ 1, got ${norm}`);
});