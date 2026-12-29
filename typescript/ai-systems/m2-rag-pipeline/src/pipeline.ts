/**
 * RAG pipeline: orchestrates chunking → search → rerank → permission filter → answer.
 *
 * Features:
 *  - Citation tracking: every claim links back to its source chunk.
 *  - Abstention: when confidence is too low, the pipeline refuses to answer.
 */

import { semanticChunk, type Chunk } from "./chunking.ts";
import { type ScoredChunk, reciprocalRankFusion, VectorIndex, BM25Index } from "./search.ts";
import { CrossEncoderReranker, type RerankerResult } from "./reranker.ts";
import { PermissionFilter, type UserPermissions } from "./permissions.ts";

/* ── Types ────────────────────────────────────────────── */

export interface Citation {
  chunkId: string;
  text: string; // excerpt (first ~120 chars)
  relevance: number;
}

export interface PipelineResult {
  answer: string | null;       // null when abstained
  citations: Citation[];
  confidence: number;          // 0–1
  abstained: boolean;
  stages: StageTrace[];
}

interface StageTrace {
  stage: string;
  count: number;
}

/* ── Pipeline configuration ──────────────────────────── */

export interface PipelineConfig {
  chunkMaxTokens: number;
  searchTopK: number;
  fusionTopK: number;
  /** Minimum combined confidence to answer (below this → abstain). */
  confidenceThreshold: number;
  /** Minimum reranker relevance score to include a chunk. */
  relevanceThreshold: number;
}

const DEFAULT_CONFIG: PipelineConfig = {
  chunkMaxTokens: 256,
  searchTopK: 8,
  fusionTopK: 6,
  confidenceThreshold: 0.04,
  relevanceThreshold: 0.01,
};

/* ── RAGPipeline ──────────────────────────────────────── */

export class RAGPipeline {
  private config: PipelineConfig;
  private vectorIndex: VectorIndex;
  private bm25Index: BM25Index;
  private reranker: CrossEncoderReranker;
  private permissionFilter: PermissionFilter;

  constructor(config: Partial<PipelineConfig> = {}) {
    this.config = { ...DEFAULT_CONFIG, ...config };
    this.vectorIndex = new VectorIndex();
    this.bm25Index = new BM25Index();
    this.reranker = new CrossEncoderReranker();
    this.permissionFilter = new PermissionFilter();
  }

  get permissionFilter_(): PermissionFilter {
    return this.permissionFilter;
  }

  /* ── Ingestion ────────────────────────────────────── */

  /**
   * Ingest a document: chunk it and index every chunk.
   */
  ingest(document: string): Chunk[] {
    const chunks = semanticChunk(document, this.config.chunkMaxTokens);
    for (const chunk of chunks) {
      this.vectorIndex.addEmbed(chunk);
      this.bm25Index.add(chunk);
    }
    return chunks;
  }

  /* ── Retrieval ────────────────────────────────────── */

  /**
   * Retrieve top chunks for a query using hybrid search
   * (vector + BM25) fused by reciprocal rank fusion.
   */
  retrieve(query: string): ScoredChunk[] {
    const vectorResults = this.vectorIndex.search(query, this.config.searchTopK);
    const bm25Results = this.bm25Index.search(query, this.config.searchTopK);

    return reciprocalRankFusion(
      [vectorResults, bm25Results],
      60,
      this.config.fusionTopK,
    );
  }

  /* ── Full query ───────────────────────────────────── */

  /**
   * Run the full pipeline: retrieve → rerank → filter → answer.
   *
   * Returns a PipelineResult.  When the top chunk's relevance is below
   * the confidence threshold, the pipeline abstains (answer = null).
   */
  query(query: string, user?: UserPermissions): PipelineResult {
    const traces: StageTrace[] = [];

    // 1. Retrieve
    const retrieved = this.retrieve(query);
    traces.push({ stage: "retrieve", count: retrieved.length });

    // 2. Rerank
    const reranked = this.reranker.rerank(query, retrieved);
    traces.push({ stage: "rerank", count: reranked.length });

    // 3. Filter by relevance threshold
    const relevant = reranked.filter((r) => r.relevance >= this.config.relevanceThreshold);
    traces.push({ stage: "relevance-filter", count: relevant.length });

    // 4. Permission filter
    const permitted = user
      ? relevant.filter((r) => this.permissionFilter.canAccess(r.chunk.id, user))
      : relevant;
    traces.push({ stage: "permission-filter", count: permitted.length });

    // 5. Answer / abstention
    if (permitted.length === 0) {
      return {
        answer: null,
        citations: [],
        confidence: 0,
        abstained: true,
        stages: traces,
      };
    }

    const topRelevance = permitted[0].relevance;
    const avgRelevance =
      permitted.reduce((s, r) => s + r.relevance, 0) / permitted.length;

    // Combined confidence: weighted blend of top + average
    const confidence = 0.6 * topRelevance + 0.4 * avgRelevance;

    if (confidence < this.config.confidenceThreshold) {
      return {
        answer: null,
        citations: this.toCitations(permitted),
        confidence,
        abstained: true,
        stages: traces,
      };
    }

    // Build answer from permitted chunks
    const answer = this.buildAnswer(query, permitted);
    const citations = this.toCitations(permitted);

    return {
      answer,
      citations,
      confidence,
      abstained: false,
      stages: traces,
    };
  }

  /* ── Internal ─────────────────────────────────────── */

  private toCitations(results: RerankerResult[]): Citation[] {
    return results.map((r) => ({
      chunkId: r.chunk.id,
      text: r.chunk.text.slice(0, 120),
      relevance: r.relevance,
    }));
  }

  /**
   * Build a simple extractive answer: concatenate chunk texts
   * headed by the query context.
   */
  private buildAnswer(query: string, results: RerankerResult[]): string {
    const lines: string[] = [`Based on retrieved context for "${query}":`, ""];
    for (let i = 0; i < results.length; i++) {
      const r = results[i];
      const prefix = r.chunk.heading ? `[from ${r.chunk.heading}] ` : "";
      lines.push(`${prefix}${r.chunk.text}`);
    }
    return lines.join("\n");
  }
}