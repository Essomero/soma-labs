/**
 * Reranker module for RAG pipeline.
 *
 * CrossEncoderReranker simulates a cross-encoder: it scores query–document
 * pairs by measuring n-gram overlap weighted by term distinctiveness,
 * producing a reranked list of chunks.
 */

import type { ScoredChunk } from "./search.ts";
import type { Chunk } from "./chunking.ts";

export interface RerankerResult {
  chunk: Chunk;
  relevance: number; // 0–1
}

/**
 * Simulated cross-encoder reranker.
 *
 * Scores each (query, chunk) pair using:
 *  - Unigram overlap (TF-IDF weighted)
 *  - Bigram overlap (phrase awareness)
 *  - Length penalty for very short / very long matches
 *
 * Returns chunks sorted by relevance descending.
 */
export class CrossEncoderReranker {
  /**
   * Rerank a list of scored chunks against the query.
   * Returns an array of RerankerResult sorted by relevance.
   */
  rerank(query: string, candidates: ScoredChunk[]): RerankerResult[] {
    const qTerms = this.tokenize(query);
    if (qTerms.length === 0) return candidates.map((c) => ({ chunk: c.chunk, relevance: 0 }));

    const qBigrams = this.bigrams(qTerms);

    const results: RerankerResult[] = candidates.map(({ chunk }) => {
      const dTerms = this.tokenize(chunk.text);
      const dBigrams = this.bigrams(dTerms);

      const unigramScore = this.jaccard(qTerms, dTerms);
      const bigramScore = this.bigrams.length > 0
        ? this.jaccard(qBigrams, dBigrams)
        : 0;

      // TF-IDF style: weight rare query terms more
      const idfWeight = this.idfWeight(qTerms, dTerms);
      const lengthPenalty = this.lengthPenalty(chunk.text.length);

      const relevance = Math.min(
        1,
        Math.max(
          0,
          0.5 * unigramScore + 0.3 * bigramScore + 0.2 * idfWeight * lengthPenalty,
        ),
      );

      return { chunk, relevance };
    });

    results.sort((a, b) => b.relevance - a.relevance);
    return results;
  }

  // ── helpers ──

  private tokenize(text: string): string[] {
    return text.toLowerCase().split(/[^a-z0-9]+/).filter((t) => t.length > 0);
  }

  private bigrams(tokens: string[]): string[] {
    const bg: string[] = [];
    for (let i = 1; i < tokens.length; i++) {
      bg.push(`${tokens[i - 1]} ${tokens[i]}`);
    }
    return bg;
  }

  /** Jaccard similarity of two token sets. */
  private jaccard(a: string[], b: string[]): number {
    const setA = new Set(a);
    const setB = new Set(b);
    if (setA.size === 0 && setB.size === 0) return 1;
    const intersection = new Set([...setA].filter((x) => setB.has(x)));
    const union = new Set([...setA, ...setB]);
    return intersection.size / union.size;
  }

  /**
   * Score how many distinct query terms appear in the document,
   * weighted by rarity (1 / collection frequency, approximated
   * by global term frequency in the document).
   */
  private idfWeight(qTerms: string[], dTerms: string[]): number {
    const dFreq = new Map<string, number>();
    for (const t of dTerms) dFreq.set(t, (dFreq.get(t) ?? 0) + 1);

    let score = 0;
    let max = 0;
    for (const t of qTerms) {
      const freq = dFreq.get(t) ?? 0;
      if (freq > 0) {
        // Rarer query terms → higher weight
        score += 1 / (1 + Math.log(1 + freq));
      }
      max += 1;
    }
    return max > 0 ? score / max : 0;
  }

  /**
   * Penalise very short or very long documents.
   * Optimal around 200–800 characters (roughly 50–200 tokens).
   */
  private lengthPenalty(length: number): number {
    if (length < 20) return 0.3;
    if (length > 2000) return 0.5 + 0.5 * (2000 / length);
    return 1.0;
  }
}