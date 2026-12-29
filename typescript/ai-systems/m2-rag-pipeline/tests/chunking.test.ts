import { test } from "node:test";
import assert from "node:assert/strict";
import {
  semanticChunk,
  isHeading,
  parseHeading,
  estimateTokens,
} from "../src/chunking.ts";

test("isHeading detects ATX headings", () => {
  assert.equal(isHeading("# Title"), true);
  assert.equal(isHeading("## Section"), true);
  assert.equal(isHeading("###### Deep"), true);
  assert.equal(isHeading("Not a heading"), false);
  assert.equal(isHeading(""), false);
  assert.equal(isHeading("#NoSpace"), false);
});

test("parseHeading extracts level and text", () => {
  assert.deepStrictEqual(parseHeading("# Hello"), { level: 1, text: "Hello" });
  assert.deepStrictEqual(parseHeading("## A B C"), { level: 2, text: "A B C" });
  assert.deepStrictEqual(parseHeading("Not"), null);
});

test("estimateTokens returns ceil(n/4)", () => {
  assert.equal(estimateTokens("abcd"), 1);
  assert.equal(estimateTokens("abcde"), 2);
  assert.equal(estimateTokens(""), 0);
});

test("semanticChunk splits on headings", () => {
  const text = [
    "# Introduction",
    "Welcome to the doc.",
    "",
    "## Details",
    "Here are the details.",
  ].join("\n");

  const chunks = semanticChunk(text, 512);
  assert.equal(chunks.length, 2);
  assert.equal(chunks[0].heading, "Introduction");
  assert.equal(chunks[1].heading, "Details");
});

test("semanticChunk splits long sections by paragraph", () => {
  const body = Array.from({ length: 50 }, (_, i) => `Paragraph ${i + 1} content here.`).join("\n\n");
  const text = `# Doc\n${body}`;
  const chunks = semanticChunk(text, 30);
  assert.ok(chunks.length > 5, `expected many small chunks, got ${chunks.length}`);
  chunks.forEach((c) => assert.ok(c.tokens <= 30, `chunk ${c.id} has ${c.tokens} tokens`));
});

test("semanticChunk assigns sequential ids", () => {
  const text = "# A\nx\n\n## B\ny\n\n### C\nz";
  const chunks = semanticChunk(text, 512);
  assert.equal(chunks.length, 3);
  chunks.forEach((c, i) => assert.equal(c.index, i));
  assert.equal(chunks[0].id, "chunk-0000");
  assert.equal(chunks[2].id, "chunk-0002");
});

test("semanticChunk text before any heading is a preamble chunk", () => {
  const text = "Preamble text.\n\n# Section\nBody.";
  const chunks = semanticChunk(text, 512);
  assert.equal(chunks.length, 2);
  assert.equal(chunks[0].heading, null);
  assert.equal(chunks[1].heading, "Section");
});