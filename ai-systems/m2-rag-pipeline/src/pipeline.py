"""
Full RAG pipeline: retrieve, rerank, filter, and answer with citations.

Returns structured results including citations and supports abstention
when no document meets the relevance threshold.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from chunking import Chunk
from hybrid_search import HybridSearch, VectorIndex, BM25Index, NumpyEmbedder
from permissions import ChunkPermissions, UserPermissions, PermissionFilter
from reranker import Reranker


@dataclass
class Citation:
    """A single cited source."""

    chunk_index: int
    text: str
    heading: str
    relevance_score: float


@dataclass
class RAGResult:
    """Result of a RAG pipeline invocation."""

    answer: str | None
    citations: list[Citation]
    confidence: float  # 0.0 - 1.0
    abstained: bool
    reason: str | None = None


AnswerGenerator = Callable[[str, list[str], list[Citation]], str]


def default_answer_generator(query: str, contexts: list[str], citations: list[Citation]) -> str:
    """Default answer generator that concatenates contexts.

    In production, this would call an LLM. This stand-in produces
    a structured answer showing the sources used.
    """
    if not contexts:
        return "I don't have enough information to answer this question."

    parts: list[str] = []
    for i, (ctx, cit) in enumerate(zip(contexts, citations)):
        parts.append(f"[Source {i + 1}: {cit.heading}]")
        parts.append(ctx[:200])
    return "\n\n".join(parts)


@dataclass
class RAGPipeline:
    """End-to-end retrieval-augmented generation pipeline.

    Steps:
    1. Retrieve top-k chunks via hybrid search
    2. Rerank with cross-encoder
    3. Filter by user permissions
    4. Generate answer with citations
    5. Abstain if confidence below threshold
    """

    hybrid_search: HybridSearch = field(default_factory=HybridSearch)
    reranker: Reranker = field(default_factory=Reranker)
    permission_filter: PermissionFilter = field(default_factory=PermissionFilter)
    generate: AnswerGenerator = default_answer_generator

    # Thresholds
    min_relevance: float = 0.15
    confidence_threshold: float = 0.4
    max_contexts: int = 5

    # Stored chunks for citation text/heading lookup
    _chunks: list[Chunk] | None = None

    def index_chunks(self, chunks: list[Chunk]) -> None:
        """Index a list of Chunks for retrieval."""
        self._chunks = chunks
        texts = [c.text for c in chunks]
        self.hybrid_search.build(texts)

    def index_texts(self, texts: list[str]) -> None:
        """Index raw text documents (no heading metadata)."""
        self._chunks = None
        self.hybrid_search.build(texts)

    def _lookup_chunk(self, doc_index: int) -> tuple[str, str]:
        """Return (text, heading) for a document index."""
        if self._chunks is not None and doc_index < len(self._chunks):
            c = self._chunks[doc_index]
            return c.text, c.heading
        return "", ""

    def run(
        self,
        query: str,
        user: UserPermissions | None = None,
        top_k_retrieve: int = 20,
        top_k_rerank: int = 10,
        vector_weight: float = 1.0,
        bm25_weight: float = 1.0,
        min_relevance: float | None = None,
        confidence_threshold: float | None = None,
    ) -> RAGResult:
        """Execute the full RAG pipeline.

        Parameters
        ----------
        query : str
            The user's query.
        user : UserPermissions or None
            User's permissions for access control. None = no filtering.
        top_k_retrieve : int
            Number of candidates to retrieve from hybrid search.
        top_k_rerank : int
            Number to keep after reranking.
        vector_weight : float
            Weight for vector search in hybrid fusion.
        bm25_weight : float
            Weight for BM25 in hybrid fusion.
        min_relevance : float or None
            Override instance min_relevance for this call.
        confidence_threshold : float or None
            Override instance confidence_threshold for this call.

        Returns
        -------
        RAGResult
            Answer, citations, confidence, and abstention flag.
        """
        # Resolve overrides
        min_rel = min_relevance if min_relevance is not None else self.min_relevance
        conf_thresh = confidence_threshold if confidence_threshold is not None else self.confidence_threshold

        # Step 1: Hybrid retrieval
        retrieved = self.hybrid_search.search(
            query,
            top_k=top_k_retrieve,
            vector_weight=vector_weight,
            bm25_weight=bm25_weight,
        )

        if not retrieved:
            return RAGResult(
                answer=None,
                citations=[],
                confidence=0.0,
                abstained=True,
                reason="No documents retrieved.",
            )

        doc_indices = [idx for idx, _score in retrieved]

        # Step 2: Rerank
        stored_texts = (
            [c.text for c in self._chunks]
            if self._chunks is not None
            else []
        )
        if not stored_texts:
            # Texts were indexed directly; build a text list from indices
            # (This path is used when index_texts was called)
            raise RuntimeError(
                "Reranking requires stored texts. Use index_chunks() or "
                "provide a document store."
            )

        reranked = self.reranker.rerank(
            query, stored_texts, doc_indices=doc_indices, top_k=top_k_rerank
        )

        if not reranked:
            return RAGResult(
                answer=None,
                citations=[],
                confidence=0.0,
                abstained=True,
                reason="No documents passed reranking.",
            )

        # Step 3: Permission filter
        if user is not None:
            filtered_indices = self.permission_filter.filter(
                [idx for idx, _score in reranked], user
            )
            reranked = [(idx, score) for idx, score in reranked if idx in filtered_indices]

        if not reranked:
            return RAGResult(
                answer=None,
                citations=[],
                confidence=0.0,
                abstained=True,
                reason="All retrieved documents filtered by permissions.",
            )

        # Step 4: Build contexts and check confidence
        contexts: list[str] = []
        citations: list[Citation] = []
        max_score = reranked[0][1]

        for doc_idx, score in reranked[:self.max_contexts]:
            text, heading = self._lookup_chunk(doc_idx)
            if not text and stored_texts:
                text = stored_texts[doc_idx] if doc_idx < len(stored_texts) else ""

            contexts.append(text)
            citations.append(Citation(
                chunk_index=doc_idx,
                text=text[:300],
                heading=heading,
                relevance_score=score,
            ))

        # Normalize confidence from relevance scores
        # Use sigmoid-like mapping of max score to [0, 1]
        raw_confidence = 1.0 / (1.0 + math.exp(-3.0 * (max_score - 0.3)))
        confidence = max(0.0, min(1.0, raw_confidence))

        # Check min relevance on top result
        if max_score < min_rel:
            return RAGResult(
                answer=None,
                citations=[],
                confidence=confidence,
                abstained=True,
                reason=(
                    f"Top document relevance ({max_score:.3f}) below "
                    f"minimum threshold ({min_rel})."
                ),
            )

        # Step 5: Generate answer
        if confidence < conf_thresh:
            answer = self.generate(query, contexts, citations)
            return RAGResult(
                answer=answer,
                citations=citations,
                confidence=confidence,
                abstained=True,
                reason=(
                    f"Confidence ({confidence:.3f}) below threshold "
                    f"({conf_thresh}). Answer may be unreliable."
                ),
            )

        answer = self.generate(query, contexts, citations)
        return RAGResult(
            answer=answer,
            citations=citations,
            confidence=confidence,
            abstained=False,
        )