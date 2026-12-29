# Lab: RAG Pipeline (`m2-rag-pipeline`)

Hands-on workbench for **Module 2: Retrieval Augmented Generation**.

A lab exists so you drive experiments, not just watch tests pass.
In this lab, you build and probe each stage of a RAG pipeline:

1. **Chunking**: split documents into semantic chunks respecting document structure.
2. **Hybrid Search**: combine dense (vector) and sparse (BM25) retrieval via reciprocal rank fusion.
3. **Reranking**: re-score retrieved chunks with a simulated cross-encoder.
4. **Permissions**: enforce per-chunk access control.
5. **Abstention**: refuse to answer when confidence is below a threshold.

**How to drive it:**

```bash
npm run lab                    # interactive REPL (choose probes from menu)
npm run lab tour               # full guided tour of all probes
npm run lab chunking           # chunking demo
npm run lab search             # hybrid search demo
npm run lab rerank             # reranker demo
npm run lab perms              # permissions demo
npm run lab abstain            # abstention demo

npm test                       # all tests
npm run test:lesson            # core lesson tests: chunking + search + reranker
npm run test:chunking          # chunking module tests only
npm run test:search            # search module tests only
npm run test:reranker          # reranker module tests only
npm run test:permissions       # permissions module tests only
npm run test:abstention        # abstention + full pipeline tests
npm run typecheck              # type-check all source files
```

## Quick Start

This workspace uses native TypeScript driven directly by Deno. No build steps,
no tsconfig, no `node_modules` required.

```bash
# If Deno is not yet installed:
# brew install deno (macOS) or curl -fsSL https://deno.land/install.sh | sh

npm run lab                     # or: deno run -A lab.ts
npm test                        # or: deno test -A tests/*.test.ts
npm run test:lesson
npm run test:abstention
```

## Architecture

```
  Document
     │
     ▼
  ┌─────────────┐
  │  Chunking   │  semanticChunk() — heading detection, recursive split
  └──────┬──────┘
         │ chunks
         ▼
  ┌─────────────┐
  │   Hybrid    │  VectorIndex + BM25Index + reciprocalRankFusion()
  │   Search    │
  └──────┬──────┘
         │ scored chunks
         ▼
  ┌─────────────┐
  │  Reranking  │  CrossEncoderReranker — n-gram overlap + IDF weighting
  └──────┬──────┘
         │ relevance scores
         ▼
  ┌─────────────┐
  │ Permissions │  PermissionFilter — per-chunk access control
  └──────┬──────┘
         │ permitted chunks
         ▼
  ┌─────────────┐
  │   Answer/   │  RAGPipeline — build answer or abstain
  │  Abstain    │
  └─────────────┘
```

## The Drills

**Demo (read, then run):**

- `src/chunking.ts`: `semanticChunk()` — heading detection, paragraph/sentence splitting.
- `src/search.ts`: `VectorIndex`, `BM25Index`, `reciprocalRankFusion()`.
- `src/reranker.ts`: `CrossEncoderReranker` — simulated cross-encoder scoring.
- `src/permissions.ts`: `PermissionFilter`, `ChunkPermissions`, `UserPermissions`.
- `src/pipeline.ts`: `RAGPipeline` — orchestrates all stages with citations and abstention.

**Concepts to explore in the REPL:**

1. Change `chunkMaxTokens` and observe how chunk granularity affects retrieval.
2. Compare vector search vs. BM25 vs. fused results for different query styles.
3. Test what happens when you query about a topic not in the indexed corpus.
4. Add a new permission role and confirm the filter blocks/grants access.
5. Lower `confidenceThreshold` to 0 and see the pipeline always answer.