/**
 * Search module for RAG pipeline.
 *
 * Provides:
 *  - VectorIndex: dense retrieval via simple cosine similarity
 *  - BM25Index: sparse retrieval with classic BM25 scoring
 *  - reciprocalRankFusion(): combine ranked results from multiple indexes
 */

import type { Chunk } from "./chunking.ts";

export interface ScoredChunk {
  chunk: Chunk;
  score: number;
}

/* ── Simple embedding representation ──────────────────── */

/**
 * Simulated embedding: normalised bag-of-words counts,
 * truncated to the first vocabSize dimensions.
 */
export function embed(text: string, vocabSize = 256): Float64Array {
  const vec = new Float64Array(vocabSize);
  const words = text.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  for (const w of words) {
    // Deterministic pseudo-hash to a dimension
    const dim = hashToRange(w, vocabSize);
    vec[dim] += 1;
  }
  // L2 normalise in place
  const norm = Math.sqrt(vec.reduce((s, v) => s + v * v, 0));
  if (norm > 0) {
    for (let i = 0; i < vec.length; i++) vec[i] /= norm;
  }
  return vec;
}

// Simple djb2 hash folded into [0, range).
function hashToRange(s: string, range: number): number {
  let h = 5381;
  for (let i = 0; i < s.length; i++) {
    h = ((h << 5) + h + s.charCodeAt(i)) | 0;
  }
  return ((h % range) + range) % range;
}

/* ── VectorIndex ──────────────────────────────────────── */

export class VectorIndex {
  private entries: { chunk: Chunk; vector: Float64Array }[] = [];

  /** Index a chunk. The caller supplies a precomputed embedding. */
  add(chunk: Chunk, vector: Float64Array): void {
    this.entries.push({ chunk, vector });
  }

  /** Index a chunk using the built-in embed(). */
  addEmbed(chunk: Chunk, vocabSize = 256): void {
    this.add(chunk, embed(chunk.text, vocabSize));
  }

  /** Retrieve top-k chunks by cosine similarity. */
  search(query: string, topK = 5): ScoredChunk[] {
    const qVec = embed(query, this.entries.length > 0
      ? this.entries[0].vector.length
      : 256);
    const scored: ScoredChunk[] = [];

    for (const entry of this.entries) {
      let dot = 0;
      for (let i = 0; i < qVec.length; i++) {
        dot += qVec[i] * entry.vector[i];
      }
      scored.push({ chunk: entry.chunk, score: dot });
    }

    scored.sort((a, b) => b.score - a.score);
    return scored.slice(0, topK);
  }

  get size(): number {
    return this.entries.length;
  }
}

/* ── BM25Index ────────────────────────────────────────── */

export class BM25Index {
  private docs: { chunk: Chunk; terms: string[] }[] = [];
  private k1 = 1.5;
  private b = 0.75;

  /** Add a chunk to the BM25 index. */
  add(chunk: Chunk): void {
    const terms = this.tokenize(chunk.text);
    this.docs.push({ chunk, terms });
  }

  /** Retrieve top-k chunks by BM25 score. */
  search(query: string, topK = 5): ScoredChunk[] {
    const qTerms = this.tokenize(query);
    if (qTerms.length === 0 || this.docs.length === 0) return [];

    const N = this.docs.length;
    const avgdl = this.docs.reduce((s, d) => s + d.terms.length, 0) / N;

    // Precompute IDF per query term
    const idfCache = new Map<string, number>();
    for (const t of qTerms) {
      if (!idfCache.has(t)) {
        const df = this.docs.filter((d) => d.terms.includes(t)).length;
        const idf = Math.log(1 + (N - df + 0.5) / (df + 0.5));
        idfCache.set(t, idf);
      }
    }

    const scored: ScoredChunk[] = [];

    for (const doc of this.docs) {
      let score = 0;
      const dl = doc.terms.length;
      for (const t of qTerms) {
        const tf = doc.terms.filter((x) => x === t).length;
        if (tf === 0) continue;
        const idf = idfCache.get(t)!;
        score += idf * ((tf * (this.k1 + 1)) / (tf + this.k1 * (1 - this.b + this.b * (dl / avgdl))));
      }
      scored.push({ chunk: doc.chunk, score });
    }

    scored.sort((a, b) => b.score - a.score);
    return scored.slice(0, topK);
  }

  get size(): number {
    return this.docs.length;
  }

  private tokenize(text: string): string[] {
    return text.toLowerCase().split(/[^a-z0-9]+/).filter((t) => t.length > 0);
  }
}

/* ── Reciprocal Rank Fusion ───────────────────────────── */

/**
 * Combine multiple ranked result lists using reciprocal rank fusion.
 * Each result list is an array of ScoredChunk.
 *
 * RRF score = sum( 1 / (k + rank) )  where k = 60 (default).
 */
export function reciprocalRankFusion(
  lists: ScoredChunk[][],
  k = 60,
  topK = 5,
): ScoredChunk[] {
  const scores = new Map<string, { chunk: Chunk; rrf: number; ranks: number[] }>();

  for (const list of lists) {
    for (let rank = 0; rank < list.length; rank++) {
      const { chunk } = list[rank];
      const id = chunk.id;
      const entry = scores.get(id) ?? { chunk, rrf: 0, ranks: [] };
      entry.rrf += 1 / (k + rank + 1);
      entry.ranks.push(rank + 1);
      scores.set(id, entry);
    }
  }

  const fused = Array.from(scores.values());
  fused.sort((a, b) => b.rrf - a.rrf);
  return fused.slice(0, topK).map((e) => ({ chunk: e.chunk, score: e.rrf }));
}