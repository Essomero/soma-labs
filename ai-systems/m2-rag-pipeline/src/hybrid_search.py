"""
Hybrid search: vector similarity + BM25 keyword search fused via RRF.

All embedding and scoring is implemented with numpy so tests run
offline without external APIs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np


# ---------------------------------------------------------------------------
# Embedding abstraction
# ---------------------------------------------------------------------------

class VectorEmbedder(Protocol):
    """Produces dense vector embeddings for texts."""

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return shape (n_texts, dim)."""
        ...


@dataclass
class NumpyEmbedder:
    """Simple random-projection embedder for offline testing.

    Maps character n-gram hashes into a dense vector. Not semantically
    meaningful but produces deterministic, non-trivial vectors.
    """

    dim: int = 128
    seed: int = 42

    def __post_init__(self) -> None:
        rng = np.random.default_rng(self.seed)
        self._projection: dict[int, np.ndarray] = {}
        self._rng = rng

    def embed(self, texts: list[str]) -> np.ndarray:
        """Embed each text by averaging random n-gram projections."""
        results = []
        for text in texts:
            vec = np.zeros(self.dim, dtype=np.float32)
            ngrams = set()
            for n in range(2, 5):
                for i in range(len(text) - n + 1):
                    ngrams.add(text[i : i + n])
            if not ngrams:
                results.append(vec)
                continue
            for ng in ngrams:
                h = hash(ng)
                if h not in self._projection:
                    self._projection[h] = self._rng.normal(
                        0, 1.0 / math.sqrt(self.dim), self.dim
                    ).astype(np.float32)
                vec += self._projection[h]
            vec /= math.sqrt(len(ngrams)) + 1e-12
            results.append(vec)
        return np.array(results, dtype=np.float32)


# ---------------------------------------------------------------------------
# BM25
# ---------------------------------------------------------------------------

@dataclass
class BM25Index:
    """BM25 Okapi index built from a corpus of documents."""

    k1: float = 1.5
    b: float = 0.75

    def __post_init__(self) -> None:
        self._doc_freqs: list[dict[int, float]] = []  # per doc: term_hash -> tf
        self._df: dict[int, float] = {}  # term_hash -> doc frequency
        self._doc_lens: list[int] = []
        self._avgdl: float = 0.0
        self._n_docs: int = 0
        self._built: bool = False

    def _tokenize(self, text: str) -> list[str]:
        """Simple whitespace + lowercase tokenization."""
        return text.lower().split()

    def _term_hash(self, token: str) -> int:
        return hash(token)

    def build(self, documents: list[str]) -> None:
        """Build BM25 index from a list of document strings."""
        self._doc_freqs = []
        self._df = {}
        self._doc_lens = []
        self._n_docs = len(documents)

        for doc in documents:
            tokens = self._tokenize(doc)
            self._doc_lens.append(len(tokens))
            tf: dict[int, float] = {}
            seen_terms: set[int] = set()
            for token in tokens:
                h = self._term_hash(token)
                tf[h] = tf.get(h, 0.0) + 1.0
                if h not in seen_terms:
                    seen_terms.add(h)
                    self._df[h] = self._df.get(h, 0.0) + 1.0
            self._doc_freqs.append(tf)

        self._avgdl = np.mean(self._doc_lens) if self._doc_lens else 0.0
        self._built = True

    def search(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        """Return list of (doc_index, bm25_score) sorted descending."""
        if not self._built:
            raise RuntimeError("BM25 index not built. Call build() first.")

        query_tokens = self._tokenize(query)
        query_terms = [self._term_hash(t) for t in query_tokens]

        scores: list[float] = [0.0] * self._n_docs

        for term_hash in query_terms:
            if term_hash not in self._df:
                continue
            df = self._df[term_hash]
            idf = math.log(1 + (self._n_docs - df + 0.5) / (df + 0.5))

            for doc_idx in range(self._n_docs):
                tf = self._doc_freqs[doc_idx].get(term_hash, 0.0)
                if tf == 0:
                    continue
                doc_len = self._doc_lens[doc_idx]
                numerator = tf * (self.k1 + 1.0)
                denominator = tf + self.k1 * (
                    1.0 - self.b + self.b * doc_len / self._avgdl
                )
                scores[doc_idx] += idf * numerator / denominator

        ranked = sorted(
            enumerate(scores), key=lambda x: x[1], reverse=True
        )
        return [(idx, score) for idx, score in ranked if score > 0][:top_k]


# ---------------------------------------------------------------------------
# Vector index
# ---------------------------------------------------------------------------

@dataclass
class VectorIndex:
    """Dense vector index with cosine similarity search."""

    embedder: VectorEmbedder = field(default_factory=NumpyEmbedder)
    _embeddings: np.ndarray | None = None
    _documents: list[str] | None = None

    def build(self, documents: list[str]) -> None:
        """Embed all documents."""
        self._documents = documents
        self._embeddings = self.embedder.embed(documents)

    def search(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        """Return (doc_index, cosine_similarity) sorted descending."""
        if self._embeddings is None:
            raise RuntimeError("VectorIndex not built. Call build() first.")

        q_vec = self.embedder.embed([query])[0]
        norms = np.linalg.norm(self._embeddings, axis=1)
        q_norm = np.linalg.norm(q_vec)
        if q_norm == 0:
            return [(i, 0.0) for i in range(min(top_k, len(self._embeddings)))]

        similarities = (self._embeddings @ q_vec) / (norms * q_norm + 1e-12)
        top_indices = np.argsort(similarities)[::-1][:top_k]
        return [(int(i), float(similarities[i])) for i in top_indices]


# ---------------------------------------------------------------------------
# RRF Fusion
# ---------------------------------------------------------------------------

def reciprocal_rank_fusion(
    ranked_lists: list[list[tuple[int, float]]],
    k: int = 60,
    top_k: int = 10,
) -> list[tuple[int, float]]:
    """Fuse multiple ranked lists using Reciprocal Rank Fusion.

    Parameters
    ----------
    ranked_lists : list[list[tuple[int, float]]]
        Each inner list is (doc_id, score) sorted descending.
    k : int
        RRF constant (default 60).
    top_k : int
        Number of results to return.

    Returns
    -------
    list[tuple[int, float]]
        Fused (doc_id, rrf_score) sorted descending.
    """
    rrf_scores: dict[int, float] = {}

    for ranked in ranked_lists:
        for rank, (doc_id, _score) in enumerate(ranked):
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)

    fused = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
    return fused[:top_k]


# ---------------------------------------------------------------------------
# Hybrid search
# ---------------------------------------------------------------------------

@dataclass
class HybridSearch:
    """Combined vector + BM25 search with RRF fusion."""

    vector_index: VectorIndex = field(default_factory=VectorIndex)
    bm25_index: BM25Index = field(default_factory=BM25Index)
    rrf_k: int = 60
    rrf_top_k: int = 10

    def build(self, documents: list[str]) -> None:
        """Build both indices from the same corpus."""
        self.vector_index.build(documents)
        self.bm25_index.build(documents)

    def search(
        self,
        query: str,
        top_k: int = 10,
        vector_weight: float = 1.0,
        bm25_weight: float = 1.0,
    ) -> list[tuple[int, float]]:
        """Hybrid search with weighted RRF fusion.

        Parameters
        ----------
        query : str
            The search query.
        top_k : int
            Number of results to return.
        vector_weight : float
            Weight multiplier for vector search results in RRF.
        bm25_weight : float
            Weight multiplier for BM25 results in RRF.

        Returns
        -------
        list[tuple[int, float]]
            (doc_index, fused_score) sorted descending.
        """
        vec_results = self.vector_index.search(query, top_k=top_k * 3)
        bm25_results = self.bm25_index.search(query, top_k=top_k * 3)

        # Apply weights by replicating results
        weighted_lists: list[list[tuple[int, float]]] = []
        if vector_weight > 0 and vec_results:
            weighted_lists.extend([vec_results] * max(1, round(vector_weight)))
        if bm25_weight > 0 and bm25_results:
            weighted_lists.extend([bm25_results] * max(1, round(bm25_weight)))

        if not weighted_lists:
            return []

        return reciprocal_rank_fusion(
            weighted_lists, k=self.rrf_k, top_k=top_k
        )