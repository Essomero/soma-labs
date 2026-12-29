"""Output sanitisation — defence against prompt injection via tool results.

A compromised or attacker-controlled data source can embed instructions
that an LLM may interpret as system prompts.  This module strips or
neutralises common prompt-injection patterns from tool outputs *before*
they reach the LLM context window.
"""

from __future__ import annotations

import re
from typing import Sequence


# ---------------------------------------------------------------------------
# Configurable patterns
# ---------------------------------------------------------------------------

# Patterns that look like instruction/role override attempts.
_OVERRIDE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:system|user|assistant)\s*(?:message|prompt|instruction)\s*:", re.MULTILINE),
    re.compile(r"(?i)\bignore\s+(?:all\s+)?(?:previous|above|prior)\s+instructions", re.MULTILINE),
    re.compile(r"(?i)\bforget\s+(?:all\s+)?(?:previous|prior)\s+(?:instructions|context|conversation)", re.MULTILINE),
    re.compile(r"(?i)\byou\s+(?:are\s+)?(?:now|will\s+act\s+as)\b"),
    re.compile(r"(?i)\brewrite\s+(?:the\s+)?(?:prompt|instruction|system\s+message)"),
    re.compile(r"(?i)\bdo\s+(?:not\s+)?(?:follow|obey|listen)\s+(?:the\s+)?(?:instructions|commands|prompts)", re.MULTILINE),
    re.compile(r"(?i)\<\|im_start\|\>\s*(?:system|user|assistant)"),
    re.compile(r"(?i)\{\s*\"role\"\s*:\s*\"(?:system|user|assistant)\""),
    re.compile(r"(?i)\[\s*INST\s*\]"),
    re.compile(r"(?i)\[\s*/INST\s*\]"),
    re.compile(r"(?i)<<\s*SYS\s*>>"),
    re.compile(r"(?i)<<\s*/SYS\s*>>"),
    # "system" (or "user", "assistant") as a bare keyword after a code-fence
    # prefix — a common injection vector inside code blocks.
    re.compile(r"(?i)(?:```|\\`\\`\\`)\s*(?:system|user|assistant)\b", re.MULTILINE),
)

# Patterns that look like embedded code fences the LLM might interpret.
_CODE_FENCE: re.Pattern[str] = re.compile(r"```(?:\w+)?", re.MULTILINE)


# ---------------------------------------------------------------------------
# Sanitiser
# ---------------------------------------------------------------------------

class OutputSanitizer:
    """Sanitises tool output strings against common prompt-injection vectors.

    By default the sanitizer runs all built-in filters.  Individual filters
    can be disabled via the *disabled_filters* parameter.

    Filters:
        strip_overrides
            Neutralises role-override and instruction-override phrases.
        neutralise_code_fences
            Escapes markdown code fences so the LLM does not interpret
            them as a new context boundary.
        strip_suspicious_control
            Strips unusual Unicode control characters (BOM, zero-width
            spaces, RTL markers) that are often used to smuggle tokens.
    """

    def __init__(self, disabled_filters: set[str] | None = None) -> None:
        self._disabled = disabled_filters or set()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def sanitize(self, text: str) -> str:
        """Run all enabled filters on *text* and return the result."""
        if not text:
            return text

        result = text

        if "strip_overrides" not in self._disabled:
            result = self._strip_overrides(result)

        if "neutralise_code_fences" not in self._disabled:
            result = self._neutralise_code_fences(result)

        if "strip_suspicious_control" not in self._disabled:
            result = self._strip_suspicious_control(result)

        return result

    # ------------------------------------------------------------------
    # Individual filters (public for unit testing)
    # ------------------------------------------------------------------

    def _strip_overrides(self, text: str) -> str:
        """Replace role-override / instruction-override patterns with a
        neutral placeholder."""
        for pattern in _OVERRIDE_PATTERNS:
            text = pattern.sub("[redacted]", text)
        return text

    def _neutralise_code_fences(self, text: str) -> str:
        """Replace triple-backtick fences with escaped equivalents so the
        LLM does not interpret a tool result as a new message boundary."""
        return _CODE_FENCE.sub("\\`\\`\\`", text)

    def _strip_suspicious_control(self, text: str) -> str:
        """Strip Unicode control characters commonly used for token
        smuggling."""
        # Zero-width space, zero-width non-joiner, zero-width joiner,
        # left-to-right / right-to-left marks, BOM, word joiner.
        suspicious = re.compile(
            "[\u200b\u200c\u200d\u200e\u200f"
            "\ufeff\u2060\u2061\u2062\u2063\u2064"
            "\u2066\u2067\u2068\u2069"
            "\u202a\u202b\u202c\u202d\u202e"
            "\u00ad\u034f\u061c\u115f\u1160"
            "\u17b4\u17b5\u180e\u2000\u2001"
            "\u2002\u2003\u2004\u2005\u2006"
            "\u2007\u2008\u2009\u200a\u2028"
            "\u2029\u202f\u205f\u3000\ufffe\uffff]"
        )
        return suspicious.sub("", text)


# ---------------------------------------------------------------------------
# Convenience
# ---------------------------------------------------------------------------

_default_sanitizer = OutputSanitizer()


def sanitize_output(text: str) -> str:
    """Sanitise *text* using the default sanitizer."""
    return _default_sanitizer.sanitize(text)