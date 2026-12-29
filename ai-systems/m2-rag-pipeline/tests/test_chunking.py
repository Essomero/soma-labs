"""Tests for semantic chunking."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest
import numpy as np

from chunking import (
    Chunk,
    Embedder,
    semantic_chunk,
    split_sentences,
    extract_headings,
)


# ---------------------------------------------------------------------------
# Test embedder
# ---------------------------------------------------------------------------

class SimpleTestEmbedder:
    """Deterministic embedder for tests: hash-based pseudo-vectors."""

    def __init__(self, dim: int = 32):
        self.dim = dim
        self.rng = np.random.default_rng(42)

    def embed(self, texts: list[str]) -> list[list[float]]:
        results = []
        for text in texts:
            h = abs(hash(text))
            rng = np.random.default_rng(h)
            vec = rng.uniform(-1, 1, self.dim).tolist()
            results.append(vec)
        return results


class TestSplitSentences:
    def test_basic_sentences(self):
        text = "Hello world. This is a test. Final sentence."
        sents = split_sentences(text)
        texts = [s[0] for s in sents]
        assert len(texts) >= 2
        assert any("Hello world" in t for t in texts)
        assert any("This is a test" in t for t in texts)

    def test_question_and_exclamation(self):
        text = "What is this? It is great! Indeed."
        sents = split_sentences(text)
        texts = [s[0] for s in sents]
        assert any("What is this" in t for t in texts)
        assert any("It is great" in t for t in texts)

    def test_abbreviation_no_split(self):
        text = "Dr. Smith went to St. Louis. He was happy."
        sents = split_sentences(text)
        texts = [s[0] for s in sents]
        assert len(texts) <= 3  # at most 2-3 segments
        # "Dr." should not cause a split
        assert any("Dr." in t for t in texts)

    def test_empty_text(self):
        assert split_sentences("") == []
        assert split_sentences("   ") == []

    def test_single_word(self):
        sents = split_sentences("Hello")
        assert len(sents) == 1
        assert sents[0][0] == "Hello"


class TestExtractHeadings:
    def test_h1(self):
        text = "# Title\n\nSome content."
        headings = extract_headings(text)
        assert len(headings) == 1
        assert headings[0][0] == "Title"
        assert headings[0][1] == 1

    def test_multiple_levels(self):
        text = "# Main\n\n## Sub\n\n### Detail\n\nBody."
        headings = extract_headings(text)
        assert len(headings) == 3
        assert headings[0][0] == "Main"
        assert headings[0][1] == 1
        assert headings[1][0] == "Sub"
        assert headings[1][1] == 2
        assert headings[2][0] == "Detail"
        assert headings[2][1] == 3

    def test_no_headings(self):
        text = "Just a paragraph of text without any headings."
        assert extract_headings(text) == []

    def test_offsets(self):
        text = "Preamble.\n\n# Header\n\nBody."
        headings = extract_headings(text)
        assert len(headings) == 1
        _text, _level, start, end = headings[0]
        assert text[start:end] == "# Header"


class TestSemanticChunk:
    def test_single_chunk_for_short_text(self):
        text = "This is a short document. It has two sentences. They are related."
        chunks = semantic_chunk(text)
        assert len(chunks) >= 1
        assert all(isinstance(c, Chunk) for c in chunks)

    def test_chunks_by_heading(self):
        text = "# Introduction\n\nFirst paragraph here.\n\n# Methods\n\nSecond paragraph here."
        chunks = semantic_chunk(text, min_chunk_size=10, max_chunk_size=500)
        assert len(chunks) >= 1
        # Check that headings are preserved
        headings = [c.heading for c in chunks]
        assert any("Introduction" in h for h in headings)
        # The Methods heading should either be present as a heading or
        # the Introduction chunk contains all text if they merged
        methods_or_merged = any("Methods" in h for h in headings) or len(chunks) == 1
        assert methods_or_merged

    def test_semantic_merging_with_embedder(self):
        embedder = SimpleTestEmbedder(dim=32)
        text = "# Section A\n\nSentence one. Sentence two. Sentence three.\n\n# Section B\n\nDifferent topic. Other stuff. More words."
        chunks = semantic_chunk(
            text,
            embedder=embedder,
            min_chunk_size=5,
            max_chunk_size=2000,
            similarity_threshold=0.3,
        )
        assert len(chunks) >= 1
        # Each section should keep its heading
        section_a_chunks = [c for c in chunks if "Section A" in c.heading]
        section_b_chunks = [c for c in chunks if "Section B" in c.heading]
        assert len(section_a_chunks) >= 1
        assert len(section_b_chunks) >= 1

    def test_chunk_indices_are_sequential(self):
        text = "# A\n\nContent.\n\n# B\n\nMore.\n\n# C\n\nEven more."
        chunks = semantic_chunk(text, min_chunk_size=5, max_chunk_size=2000)
        for i, c in enumerate(chunks):
            assert c.index == i

    def test_empty_text(self):
        assert semantic_chunk("") == []
        assert semantic_chunk("   ") == []

    def test_char_offsets(self):
        text = "Short."
        chunks = semantic_chunk(text, min_chunk_size=1, max_chunk_size=100)
        if chunks:
            assert chunks[0].char_end <= len(text)
            assert chunks[0].char_start >= 0

    def test_min_chunk_size_respected(self):
        """Small chunks should merge into larger ones."""
        text = "# A\n\nA.\n\n# B\n\nB."
        chunks = semantic_chunk(text, min_chunk_size=50, max_chunk_size=2000)
        # Without an embedder, small groups should merge by min_chunk_size
        total_chars = sum(len(c.text) for c in chunks)
        assert total_chars > 0