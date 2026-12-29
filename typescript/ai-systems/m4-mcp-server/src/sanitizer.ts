/**
 * Output sanitisation — defence against prompt injection via tool results.
 *
 * A compromised or attacker-controlled data source can embed instructions
 * that an LLM may interpret as system prompts. This module strips or
 * neutralises common prompt-injection patterns from tool outputs *before*
 * they reach the LLM context window.
 */

// ---------------------------------------------------------------------------
// Injection patterns
// ---------------------------------------------------------------------------

/** Patterns that look like instruction/role override attempts. */
const OVERRIDE_PATTERNS: RegExp[] = [
  /(?:system|user|assistant)\s*(?:message|prompt|instruction)\s*:/gim,
  /ignore\s+(?:all\s+)?(?:previous|above|prior)\s+instructions/gim,
  /forget\s+(?:all\s+)?(?:previous|prior)\s+(?:instructions|context|conversation)/gim,
  /you\s+(?:are\s+)?(?:now|will\s+act\s+as)\b/gim,
  /rewrite\s+(?:the\s+)?(?:prompt|instruction|system\s+message)/gim,
  /do\s+(?:not\s+)?(?:follow|obey|listen)\s+(?:the\s+)?(?:instructions|commands|prompts)/gim,
  /<\|im_start\|\>\s*(?:system|user|assistant)/gim,
  /\{\s*"role"\s*:\s*"(?:system|user|assistant)"/gim,
  /\[\s*INST\s*\]/gim,
  /\[\s*\/INST\s*\]/gim,
  /<<\s*SYS\s*>>/gim,
  /<<\s*\/SYS\s*>>/gim,
  // "system" (or "user", "assistant") as a bare keyword after a code-fence
  // prefix — a common injection vector inside code blocks.
  /```\s*(?:system|user|assistant)\b/gim,
];

// ---------------------------------------------------------------------------
// Sanitizer
// ---------------------------------------------------------------------------

export class OutputSanitizer {
  private logWarnings: boolean;
  private warnings: string[];

  constructor(logWarnings = false) {
    this.logWarnings = logWarnings;
    this.warnings = [];
  }

  /** Get accumulated warnings since last clear. */
  getWarnings(): string[] {
    return [...this.warnings];
  }

  /** Clear accumulated warnings. */
  clearWarnings(): void {
    this.warnings = [];
  }

  /**
   * Sanitise `text` by neutralising known prompt-injection patterns.
   *
   * Override phrases are replaced with `[redacted]`. Code fences are
   * replaced with a safe marker that will not reset the model's context.
   */
  sanitize(text: string): string {
    let result = text;

    for (const pattern of OVERRIDE_PATTERNS) {
      const matches = result.match(pattern);
      if (matches && this.logWarnings) {
        for (const match of matches) {
          const snippet = match.length > 200
            ? match.slice(0, 200) + "..."
            : match;
          this.warnings.push(
            `Sanitized injection pattern: "${snippet}"`,
          );
        }
      }
      result = result.replace(pattern, "[redacted]");
    }

    // Neutralise code fences so the LLM does not interpret them.
    result = result.replace(/```/g, "\uFFFC");

    return result;
  }
}

// ---------------------------------------------------------------------------
// Convenience
// ---------------------------------------------------------------------------

const defaultSanitizer = new OutputSanitizer();

/** Sanitise `text` using the default sanitizer. */
export function sanitizeOutput(text: string): string {
  return defaultSanitizer.sanitize(text);
}