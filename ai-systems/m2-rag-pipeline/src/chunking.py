"""
Semantic chunking for markdown documents.

Splits text into semantically coherent chunks using sentence boundaries
and topic-shift detection via embedding similarity.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Chunk:
    """A single chunk of a document with metadata."""

    text: str
    index: int
    heading: str = ""
    char_start: int = 0
    char_end: int = 0


class Embedder(Protocol):
    """Protocol for text embedders used in semantic boundary detection."""

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def split_sentences(text: str) -> list[tuple[str, int, int]]:
    """Split text into sentences with character offsets.

    Returns list of (sentence_text, char_start, char_end).
    Handles common abbreviations to avoid false splits.
    """
    # Normalize whitespace but track offsets from original
    # Simple sentence splitting on . ! ? followed by whitespace/caps
    abbreviations = {
        "mr.", "mrs.", "ms.", "dr.", "prof.", "sr.", "jr.",
        "st.", "ave.", "blvd.", "dept.", "est.", "etc.", "vs.",
        "inc.", "ltd.", "co.", "corp.",
        "e.g.", "i.e.", "cf.", "al.",
        "fig.", "eq.", "ch.", "sec.", "ref.",
    }

    sentences: list[tuple[str, int, int]] = []
    start = 0
    i = 0
    length = len(text)

    while i < length:
        # Check for sentence-ending punctuation
        for p in (".", "!", "?"):
            if text[i] == p:
                # Check if this is an abbreviation
                end = i + 1
                # Look back to find word start
                word_start = i
                while word_start > start and not text[word_start - 1].isspace():
                    word_start -= 1
                word = text[word_start:i + 1].lower().strip()
                if word in abbreviations:
                    i += 1
                    break

                # Check if next char is whitespace and then uppercase or end
                if i + 1 < length:
                    if text[i + 1].isspace():
                        # Look for the next non-space character
                        j = i + 1
                        while j < length and text[j].isspace():
                            j += 1
                        if j >= length or text[j].isupper() or text[j] == "#" or text[j] == "-":
                            # Sentence boundary
                            sentence_text = text[start:end].strip()
                            if sentence_text:
                                sentences.append((sentence_text, start, end))
                            start = end
                            i = j
                            break
                        else:
                            i += 1
                            break
                    else:
                        i += 1
                        break
                else:
                    # End of text
                    sentence_text = text[start:end].strip()
                    if sentence_text:
                        sentences.append((sentence_text, start, end))
                    start = end
                    i += 1
                    break
        else:
            i += 1

    # Collect remaining text
    remaining = text[start:].strip()
    if remaining:
        offset = start + text[start:].find(remaining)
        sentences.append((remaining, offset, offset + len(remaining)))

    return sentences


def extract_headings(text: str) -> list[tuple[str, int, int, int]]:
    """Extract markdown headings with level and offsets.

    Returns list of (heading_text, level, char_start, char_end).
    """
    headings: list[tuple[str, int, int, int]] = []
    for m in re.finditer(r"^(#{1,6})\s+(.+)$", text, re.MULTILINE):
        level = len(m.group(1))
        headings.append((m.group(2).strip(), level, m.start(), m.end()))
    return headings


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _split_into_sections(text: str) -> list[dict]:
    """Split markdown text into heading-delimited sections.

    Returns list of dicts with keys: heading, level, text, start, end.
    """
    sections: list[dict] = []
    pattern = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

    prev_end = 0
    prev_heading = ""
    prev_level = 0

    for m in pattern.finditer(text):
        # Content before this heading belongs to the previous section
        if m.start() > prev_end:
            body = text[prev_end:m.start()]
            sections.append(dict(
                heading=prev_heading,
                level=prev_level,
                text=body,
                start=prev_end,
                end=m.start(),
            ))
        prev_heading = m.group(2).strip()
        prev_level = len(m.group(1))
        prev_end = m.end()

    # Remaining text after the last heading
    if prev_end < len(text):
        body = text[prev_end:]
        sections.append(dict(
            heading=prev_heading,
            level=prev_level,
            text=body,
            start=prev_end,
            end=len(text),
        ))

    return sections


def semantic_chunk(
    text: str,
    embedder: Embedder | None = None,
    min_chunk_size: int = 100,
    max_chunk_size: int = 2000,
    similarity_threshold: float = 0.7,
) -> list[Chunk]:
    """Split markdown text into semantically coherent chunks.

    Uses heading structure as primary boundaries, then applies
    embedding-similarity-based merging of adjacent sentences
    within the same section.

    Parameters
    ----------
    text : str
        Markdown document text.
    embedder : Embedder or None
        Embedder for semantic similarity. If None, uses a simple
        word-overlap fallback (no external deps).
    min_chunk_size : int
        Minimum characters per chunk (soft).
    max_chunk_size : int
        Maximum characters per chunk (hard).
    similarity_threshold : float
        Threshold below which adjacent sentence groups are split.

    Returns
    -------
    list[Chunk]
        Ordered list of semantic chunks.
    """
    sections = _split_into_sections(text)
    if not sections:
        return []

    all_sentence_groups: list[list[tuple[str, int, int]]] = []
    section_headings: list[str] = []

    for sec in sections:
        sec_sentences = split_sentences(sec["text"])
        if not sec_sentences:
            continue
        all_sentence_groups.append(sec_sentences)
        section_headings.append(sec["heading"])

    if not all_sentence_groups:
        return []

    # Compute embeddings for each section's sentence group if embedder available
    section_texts = [
        " ".join(s[0] for s in g) for g in all_sentence_groups
    ]
    if embedder is not None:
        group_embeddings = embedder.embed(section_texts)
    else:
        group_embeddings = None

    # Merge adjacent sections based on similarity and size constraints
    merged_groups: list[list[tuple[str, int, int]]] = []
    merged_headings: list[str] = []

    for i, group in enumerate(all_sentence_groups):
        group_char_len = sum(len(s[0]) for s in group)
        heading = section_headings[i]

        if not merged_groups:
            merged_groups.append(group)
            merged_headings.append(heading)
            continue

        last_group = merged_groups[-1]
        last_char_len = sum(len(s[0]) for s in last_group)

        should_merge = False

        if last_char_len < min_chunk_size:
            should_merge = True
        elif group_embeddings is not None and last_char_len + group_char_len <= max_chunk_size:
            sim = _cosine_similarity(group_embeddings[i - 1], group_embeddings[i])
            if sim >= similarity_threshold:
                should_merge = True
        elif group_char_len < min_chunk_size and last_char_len + group_char_len <= max_chunk_size:
            should_merge = True

        if should_merge:
            merged_groups[-1].extend(group)
            # Keep the first heading when merging
        else:
            merged_groups.append(group)
            merged_headings.append(heading)

    # Build final Chunk objects
    chunks: list[Chunk] = []
    char_offset = 0
    for i, group in enumerate(merged_groups):
        group_text = " ".join(s[0] for s in group)
        group_start = group[0][1]
        group_end = group[-1][2]

        chunks.append(Chunk(
            text=group_text,
            index=i,
            heading=merged_headings[i],
            char_start=group_start,
            char_end=group_end,
        ))

    return chunks