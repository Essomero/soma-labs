"""
Cross-encoder style reranking wrapper.

Reranks retrieved documents by scoring query-document pairs with
a deeper interaction model. This implementation provides a numpy-based
baseline so tests run offline; swap in a real cross-encoder
(e.g. sentence-transformers.CrossEncoder) for production use.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from hybrid_search import NumpyEmbedder, VectorEmbedder


class CrossEncoder(Protocol):
    """Protocol for a cross-encoder reranker."""

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        """Score each (query, document) pair. Higher = more relevant."""
        ...


@dataclass
class NumpyCrossEncoder:
    """Numpy-based cross-encoder stand-in for offline testing.

    Computes relevance as the cosine similarity between query and
    document embeddings, then applies a learned-ish linear transform
    that amplifies well-matched pairs.  Not a true cross-encoder but
    produces plausible relative rankings.
    """

    embedder: VectorEmbedder = field(default_factory=lambda: NumpyEmbedder(dim=128, seed=1))

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        """Score each (query, document) pair."""
        if not pairs:
            return []

        # Embed all queries and documents in one batch
        queries = [p[0] for p in pairs]
        documents = [p[1] for p in pairs]

        q_embs = self.embedder.embed(queries)
        d_embs = self.embedder.embed(documents)

        q_norms = np.linalg.norm(q_embs, axis=1, keepdims=True) + 1e-12
        d_norms = np.linalg.norm(d_embs, axis=1, keepdims=True) + 1e-12

        cosine_sim = np.sum(q_embs / q_norms * d_embs / d_norms, axis=1)

        # Amplify high-similarity pairs to simulate cross-encoder sharpening
        scores = np.where(
            cosine_sim > 0.5,
            0.5 + 2.0 * (cosine_sim - 0.5),  # stretch above 0.5
            cosine_sim * 0.5,  # compress below 0.5
        )

        return scores.tolist()


@dataclass
class Reranker:
    """Reranks retrieved document indices given a query.

    Wraps any CrossEncoder; defaults to NumpyCrossEncoder for offline use.
    """

    model: CrossEncoder = field(default_factory=NumpyCrossEncoder)

    def rerank(
        self,
        query: str,
        documents: list[str],
        doc_indices: list[int] | None = None,
        top_k: int | None = None,
    ) -> list[tuple[int, float]]:
        """Rerank documents by query relevance.

        Parameters
        ----------
        query : str
            The query string.
        documents : list[str]
            Full list of candidate documents.
        doc_indices : list[int] | None
            Indices into *documents* to consider. If None, all are scored.
        top_k : int | None
            Return only top-k results. Defaults to all.

        Returns
        -------
        list[tuple[int, float]]
            (doc_index, score) sorted descending by relevance score.
        """
        if doc_indices is None:
            doc_indices = list(range(len(documents)))

        if not doc_indices:
            return []

        pairs = [(query, documents[i]) for i in doc_indices]
        scores = self.model.predict(pairs)

        ranked = sorted(
            zip(doc_indices, scores), key=lambda x: x[1], reverse=True
        )

        if top_k is not None:
            ranked = ranked[:top_k]

        return ranked