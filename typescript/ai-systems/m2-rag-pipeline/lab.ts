#!/usr/bin/env -S deno run -A
/**
 * RAG Pipeline Lab — Interactive probes for Module 2.
 *
 * Run:  deno run -A lab.ts
 * Help: deno run -A lab.ts --help
 */

import readline from "node:readline";
import { semanticChunk, type Chunk } from "./src/chunking.ts";
import { VectorIndex, BM25Index, reciprocalRankFusion, type ScoredChunk } from "./src/search.ts";
import { CrossEncoderReranker } from "./src/reranker.ts";
import { PermissionFilter, Permissions, type UserPermissions } from "./src/permissions.ts";
import { RAGPipeline } from "./src/pipeline.ts";

/* ── Helpers ──────────────────────────────────────────── */

function fmt(val: unknown): string {
  return JSON.stringify(val, null, 2);
}

function banner(text: string): void {
  console.log(`\n\x1b[1;36m═══ ${text} ═══\x1b[0m\n`);
}

function showChunks(chunks: Chunk[]): void {
  for (const c of chunks) {
    console.log(`  \x1b[33m[${c.id}]\x1b[0m heading="${c.heading ?? "(none)"}" tokens=${c.tokens}`);
    console.log(`  ${c.text.slice(0, 80)}${c.text.length > 80 ? "…" : ""}\n`);
  }
}

function showScored(chunks: ScoredChunk[]): void {
  for (const c of chunks) {
    console.log(`  \x1b[33m[${c.chunk.id}]\x1b[0m score=${c.score.toFixed(4)}`);
    console.log(`  ${c.chunk.text.slice(0, 100)}${c.chunk.text.length > 100 ? "…" : ""}\n`);
  }
}

/* ── Probes ───────────────────────────────────────────── */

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
  "",
  "### Chunking Strategies",
  "Semantic chunking respects document structure by splitting on headings. " +
  "Long sections split on paragraphs, then sentences, then hard character limits.",
  "",
  "### Hybrid Search",
  "Dense retrieval via vector embeddings captures semantic similarity. " +
  "Sparse retrieval via BM25 matches exact terms. Reciprocal rank fusion combines both.",
].join("\n");

export function probeChunking(): void {
  banner("Chunking Demo — semanticChunk()");
  console.log("Document:\n");
  console.log(SAMPLE_DOC.slice(0, 200) + "…\n");

  const chunks = semanticChunk(SAMPLE_DOC, 128);
  console.log(`Produced ${chunks.length} chunks:\n`);
  showChunks(chunks);
}

export function probeHybridSearch(): void {
  banner("Hybrid Search — VectorIndex + BM25Index + RRF");
  const chunks = semanticChunk(SAMPLE_DOC, 256);

  const vi = new VectorIndex();
  const bm25 = new BM25Index();
  for (const c of chunks) {
    vi.addEmbed(c);
    bm25.add(c);
  }

  const query = "RAG retrieval augmented generation";
  console.log(`Query: "${query}"\n`);

  const vecResults = vi.search(query, 5);
  console.log("── Vector search results ──");
  showScored(vecResults);

  const bm25Results = bm25.search(query, 5);
  console.log("── BM25 search results ──");
  showScored(bm25Results);

  const fused = reciprocalRankFusion([vecResults, bm25Results], 60, 5);
  console.log("── Fused (RRF) results ──");
  showScored(fused);
}

export function probeReranking(): void {
  banner("Reranking — CrossEncoderReranker");
  const chunks = semanticChunk(SAMPLE_DOC, 256);
  const vi = new VectorIndex();
  for (const c of chunks) vi.addEmbed(c);

  const query = "what is deep learning";
  const retrieved = vi.search(query, 5);
  console.log(`Query: "${query}"\nBefore reranking:\n`);
  showScored(retrieved);

  const reranker = new CrossEncoderReranker();
  const reranked = reranker.rerank(query, retrieved);

  console.log("After reranking:\n");
  for (const r of reranked) {
    const bar = "\x1b[42m" + "\u2588".repeat(Math.round(r.relevance * 20)) + "\x1b[0m";
    console.log(`  \x1b[33m[${r.chunk.id}]\x1b[0m relevance=${r.relevance.toFixed(4)} ${bar}`);
    console.log(`  ${r.chunk.text.slice(0, 100)}${r.chunk.text.length > 100 ? "…" : ""}\n`);
  }
}

export function probePermissions(): void {
  banner("Permissions — PermissionFilter");
  const chunks = semanticChunk("This is a public note.", 256);
  const filter = new PermissionFilter();

  const publicChunk = chunks[0];
  // Add a private chunk
  const privateChunk: Chunk = {
    id: "secret-0000",
    text: "This is classified salary information.",
    heading: "Salary Data",
    depth: 1,
    index: 1,
    tokens: 10,
  };

  filter.set(publicChunk.id, { required: [Permissions.PUBLIC], requireAll: false });
  filter.set(privateChunk.id, { required: [Permissions.HR_VIEW_SALARY], requireAll: false });

  const alice: UserPermissions = {
    userId: "alice",
    permissions: new Set([Permissions.PUBLIC]),
  };

  const bob: UserPermissions = {
    userId: "bob",
    permissions: new Set([Permissions.PUBLIC, Permissions.HR_VIEW_SALARY]),
  };

  console.log(`Alice (${alice.userId}) permissions: ${[...alice.permissions].join(", ")}`);
  console.log(`Bob   (${bob.userId}) permissions:   ${[...bob.permissions].join(", ")}\n`);

  console.log(`Alice → "${publicChunk.id}":  ${filter.canAccess(publicChunk.id, alice)}`);
  console.log(`Alice → "${privateChunk.id}": ${filter.canAccess(privateChunk.id, alice)}`);
  console.log(`Bob   → "${privateChunk.id}": ${filter.canAccess(privateChunk.id, bob)}\n`);
}

export function probeAbstention(): void {
  banner("Abstention — RAGPipeline with confidence threshold");
  const pipeline = new RAGPipeline({ chunkMaxTokens: 128, confidenceThreshold: 0.5 });
  pipeline.ingest(SAMPLE_DOC);

  const queries = [
    "What is RAG?",
    "deep learning neural networks",
    "quantum physics string theory",
  ];

  for (const q of queries) {
    const result = pipeline.query(q);
    const status = result.abstained
      ? "\x1b[31mABSTAINED\x1b[0m"
      : "\x1b[32mANSWERED\x1b[0m";
    console.log(`Query: "${q}"`);
    console.log(`  ${status}  confidence=${result.confidence.toFixed(4)}`);
    if (!result.abstained && result.answer) {
      const firstLine = result.answer.split("\n")[1] ?? "";
      console.log(`  Answer starts: ${firstLine.slice(0, 60)}…`);
    }
    console.log(`  Citations: ${result.citations.length}`);
    for (const stage of result.stages) {
      console.log(`    ${stage.stage}: ${stage.count}`);
    }
    console.log();
  }
}

export function runFullTour(): void {
  probeChunking();
  probeHybridSearch();
  probeReranking();
  probePermissions();
  probeAbstention();
}

/* ── CLI entry point ──────────────────────────────────── */

const args = process.argv.slice(2);
const firstArg = args[0];

if (firstArg === "--help" || firstArg === "-h") {
  console.log(`
RAG Pipeline Lab — Usage:

  deno run -A lab.ts          Interactive REPL (choose probes from menu)
  deno run -A lab.ts tour     Run all probes in sequence
  deno run -A lab.ts chunking     Chunking demo
  deno run -A lab.ts search       Hybrid search demo
  deno run -A lab.ts rerank       Reranker demo
  deno run -A lab.ts perms        Permissions demo
  deno run -A lab.ts abstain      Abstention demo
`);
  Deno.exit(0);
}

const MODE_MAP: Record<string, () => void> = {
  tour: runFullTour,
  chunking: probeChunking,
  search: probeHybridSearch,
  rerank: probeReranking,
  perms: probePermissions,
  abstain: probeAbstention,
};

if (firstArg && MODE_MAP[firstArg]) {
  MODE_MAP[firstArg]();
  Deno.exit(0);
}

/* Interactive REPL */
async function repl(): Promise<void> {
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  const ask = async (q: string): Promise<string> => {
    const { promise, resolve } = Promise.withResolvers<string>();
    rl.question(q, resolve);
    return promise;
  };

  console.log("\n\x1b[1;35mRAG Pipeline Lab\x1b[0m — Interactive probes\n");
  console.log("Available probes:");
  console.log("  1 — Chunking (semanticChunk)");
  console.log("  2 — Hybrid Search (Vector + BM25 + RRF)");
  console.log("  3 — Reranking (CrossEncoderReranker)");
  console.log("  4 — Permissions (PermissionFilter)");
  console.log("  5 — Abstention (RAGPipeline)");
  console.log("  t — Full tour (all probes)");
  console.log("  q — Quit\n");

  let running = true;
  while (running) {
    const choice = await ask("Select probe [1-5/t/q]: ");
    switch (choice.trim()) {
      case "1": probeChunking(); break;
      case "2": probeHybridSearch(); break;
      case "3": probeReranking(); break;
      case "4": probePermissions(); break;
      case "5": probeAbstention(); break;
      case "t": runFullTour(); break;
      case "q": running = false; break;
      default: console.log("  Unknown option.\n");
    }
  }
  rl.close();
}

await repl();