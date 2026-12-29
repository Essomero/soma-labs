/**
 * Chunking module for RAG pipeline.
 *
 * semanticChunk() recursively splits text using heading detection,
 * paragraph boundaries, and sentence-level fallback.
 */

export interface Chunk {
  id: string;
  text: string;
  heading: string | null;
  depth: number;
  index: number;
  tokens: number;
}

/**
 * Return true when the line looks like a heading.
 * Supports # to ###### ATX headings.
 */
export function isHeading(line: string): boolean {
  return /^#{1,6}\s+/.test(line.trim());
}

/**
 * Extract the heading level (1–6) and display text.
 */
export function parseHeading(line: string): { level: number; text: string } | null {
  const m = line.trim().match(/^(#{1,6})\s+(.+)$/);
  if (!m) return null;
  return { level: m[1].length, text: m[2].trim() };
}

/** Rough estimate: 1 token ≈ 4 characters for English prose. */
export function estimateTokens(text: string): number {
  return Math.ceil(text.length / 4);
}

const DEFAULT_MAX_TOKENS = 512;

/**
 * Recursively split a body of text into Chunks.
 *
 * Strategy:
 *  1. Split on top-level headings (level 1–2).
 *  2. For each section longer than maxTokens, split on paragraph boundaries (\n\n).
 *  3. For each paragraph still too long, split on sentence boundaries (. ! ?).
 *
 * Each Chunk carries a `heading` label inherited from the nearest heading above it.
 */
export function semanticChunk(
  text: string,
  maxTokens = DEFAULT_MAX_TOKENS,
): Chunk[] {
  const lines = text.split("\n");
  const sections = splitByHeadings(lines);
  const chunks: Chunk[] = [];
  let index = 0;

  for (const section of sections) {
    const label = section.heading ?? null;
    const body = section.bodyLines.join("\n").trim();
    if (!body) continue;

    if (estimateTokens(body) <= maxTokens) {
      chunks.push(makeChunk(body, label, index++, section.level));
    } else {
      const paragraphs = body.split(/\n\s*\n/).map((s) => s.trim()).filter(Boolean);
      for (const para of paragraphs) {
        if (estimateTokens(para) <= maxTokens) {
          chunks.push(makeChunk(para, label, index++, section.level));
        } else {
      const sentences = para.split(/(?<=[.!?])\s+/).map((s) => s.trim()).filter(Boolean);
      for (const sent of sentences) {
            const trimmed = sent.trim();
            if (!trimmed) continue;
            // Merge short sentences to avoid single-word chunks
            if (estimateTokens(trimmed) <= maxTokens) {
              chunks.push(makeChunk(trimmed, label, index++, section.level));
            } else {
              // Hard split by maxTokens length
              const hard = hardSplit(trimmed, maxTokens);
              for (const piece of hard) {
                chunks.push(makeChunk(piece, label, index++, section.level));
              }
            }
          }
        }
      }
    }
  }

  return chunks;
}

/* ── Internal helpers ──────────────────────────────────── */

interface Section {
  heading: string | null;
  level: number;
  bodyLines: string[];
}

function splitByHeadings(lines: string[]): Section[] {
  const sections: Section[] = [];
  let current: Section | null = null;

  for (const line of lines) {
    const h = parseHeading(line);
    if (h) {
      if (current) sections.push(current);
      current = { heading: h.text, level: h.level, bodyLines: [] };
    } else {
      if (!current) {
        // Text before any heading — treat as preamble with no heading
        current = { heading: null, level: 0, bodyLines: [] };
      }
      current.bodyLines.push(line);
    }
  }
  if (current) sections.push(current);
  return sections;
}


function hardSplit(text: string, maxTokens: number): string[] {
  const pieces: string[] = [];
  const maxLen = maxTokens * 4;
  for (let i = 0; i < text.length; i += maxLen) {
    pieces.push(text.slice(i, i + maxLen).trim());
  }
  return pieces.filter(Boolean);
}

function makeChunk(
  text: string,
  heading: string | null,
  index: number,
  depth: number,
): Chunk {
  return {
    id: `chunk-${String(index).padStart(4, "0")}`,
    text,
    heading,
    depth,
    index,
    tokens: estimateTokens(text),
  };
}