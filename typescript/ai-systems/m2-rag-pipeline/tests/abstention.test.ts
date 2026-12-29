import { test } from "node:test";
import assert from "node:assert/strict";
import { RAGPipeline } from "../src/pipeline.ts";
import { Permissions } from "../src/permissions.ts";

/** A document with clear topical sections. */
const SAMPLE_DOC = [
  "# AI Systems",
  "Artificial intelligence systems process data to make decisions.",
  "",
  "## Machine Learning",
  "Machine learning models learn patterns from training data. " +
  "Supervised learning uses labeled examples. Unsupervised learning finds hidden structure.",
  "",
  "## Deep Learning",
  "Deep learning uses neural networks with many layers. " +
  "These models excel at image recognition, natural language processing, and game playing.",
  "",
  "## Retrieval Augmented Generation",
  "RAG combines retrieval with text generation. " +
  "It retrieves relevant documents from a knowledge base, then generates answers using that context. " +
  "RAG reduces hallucination by grounding responses in retrieved evidence.",
].join("\n");

test("RAGPipeline answers when sufficiently confident", () => {
  const pipeline = new RAGPipeline({ chunkMaxTokens: 256 });
  pipeline.ingest(SAMPLE_DOC);

  const result = pipeline.query("What is RAG?");
  assert.equal(result.abstained, false, "should not abstain for a well-matched query");
  assert.ok(result.answer !== null, "should produce an answer");
  assert.ok(result.answer.length > 0);
  assert.ok(result.confidence > 0);
});

test("RAGPipeline includes citations in result", () => {
  const pipeline = new RAGPipeline({ chunkMaxTokens: 256 });
  pipeline.ingest(SAMPLE_DOC);

  const result = pipeline.query("deep learning neural networks");
  assert.ok(result.citations.length > 0, "should have citations");
  for (const c of result.citations) {
    assert.ok(typeof c.chunkId === "string");
    assert.ok(c.chunkId.startsWith("chunk-"));
    assert.ok(typeof c.text === "string");
    assert.ok(c.relevance >= 0 && c.relevance <= 1);
  }
});

test("RAGPipeline abstains when confidence is below threshold", () => {
  const pipeline = new RAGPipeline({
    chunkMaxTokens: 256,
    confidenceThreshold: 0.95, // unreachable threshold
  });
  pipeline.ingest(SAMPLE_DOC);

  const result = pipeline.query("What is RAG?");
  assert.equal(result.abstained, true, "should abstain when high threshold not met");
  assert.equal(result.answer, null);
  assert.ok(result.confidence < 0.95);
});

test("RAGPipeline abstains on empty corpus", () => {
  const pipeline = new RAGPipeline();
  const result = pipeline.query("anything");
  assert.equal(result.abstained, true);
  assert.equal(result.answer, null);
  assert.equal(result.confidence, 0);
});

test("RAGPipeline respects permission filtering", () => {
  const pipeline = new RAGPipeline({ chunkMaxTokens: 256 });
  const chunks = pipeline.ingest(SAMPLE_DOC);

  // Restrict the "Deep Learning" chunk
  const deepChunk = chunks.find((c) => c.text.includes("Deep learning"));
  assert.ok(deepChunk, "should have deep learning chunk");
  pipeline.permissionFilter_.set(deepChunk.id, {
    required: [Permissions.ADMIN],
    requireAll: false,
  });

  // Non-admin user
  const user = { userId: "student", permissions: new Set([Permissions.PUBLIC]) };
  const result = pipeline.query("deep learning", user);

  // The deep learning chunk should be filtered out, but if there are
  // other chunks, the pipeline may still answer. Check citations don't
  // include the restricted chunk.
  for (const c of result.citations) {
    assert.notEqual(c.chunkId, deepChunk.id, "restricted chunk should not appear");
  }
});

test("RAGPipeline traces stages", () => {
  const pipeline = new RAGPipeline({ chunkMaxTokens: 256 });
  pipeline.ingest(SAMPLE_DOC);

  const result = pipeline.query("machine learning supervised");
  const stages = result.stages;
  assert.ok(stages.length >= 3);
  const names = stages.map((s) => s.stage);
  assert.ok(names.includes("retrieve"));
  assert.ok(names.includes("rerank"));
  assert.ok(names.includes("relevance-filter"));
});

test("RAGPipeline confidence scale is stable across queries", () => {
  const pipeline = new RAGPipeline({ chunkMaxTokens: 256 });
  pipeline.ingest(SAMPLE_DOC);

  const high = pipeline.query("RAG retrieval augmented generation retrieval augmented");
  const low = pipeline.query("quantum physics astrophysics unrelated topic");

  // A well-matched query should have higher confidence than an unrelated one
  assert.ok(high.confidence >= low.confidence || low.abstained,
    `expected high match confidence (${high.confidence}) >= low match (${low.confidence})`);
});