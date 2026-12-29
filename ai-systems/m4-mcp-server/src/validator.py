"""Input validation — defense against prompt injection, path traversal,
and shell injection in MCP tool arguments.

Every tool argument is run through an appropriate validator before
the tool handler touches it.  Validators return the sanitised value
or raise ``ValidationError``.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any


class ValidationError(Exception):
    """Raised when a tool argument fails validation."""

    def __init__(self, field: str, reason: str, /) -> None:
        self.field = field
        self.reason = reason
        super().__init__(f"{field}: {reason}")


# ---------------------------------------------------------------------------
# Reusable validators
# ---------------------------------------------------------------------------

# Characters that are always suspicious in a path for traversal attacks.
_TRAVERSAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Standard ".." as a path component (forward-slash-separated)
    re.compile(r"(?:^|/)\.\.(?:/|$)"),
    # Windows-style ".." with backslashes
    re.compile(r"(?:^|\\)\.\.(?:\\|$)"),
    # Encoded ".." sequences (URL-encoded, double-encoded)
    re.compile(r"%2e%2e", re.IGNORECASE),
    re.compile(r"%252e%252e", re.IGNORECASE),
    # Sequences that collapse to ".." via normalisation
    # e.g. "....//....//" normalises to "../../../"
    re.compile(r"\.{4,}\s*/"),
    re.compile(r"\.{4,}\s*\\"),
    # Tilde expansion
    re.compile(r"(?:^|/)~"),
    # Control characters
    re.compile(r"[\x00-\x1f]"),
    # Unicode normalisation tricks (e.g. fullwidth dot U+FF0E)
    re.compile(r"[\uff0e\u2024]"),  # fullwidth full stop, one-dot leader
)

# Shell metacharacters that should never appear in tool string arguments.
_SHELL_META: re.Pattern[str] = re.compile(
    r'[;&|`$(){}<>#!*?\[\]~\'"]'
)


def validate_path(value: object, *, allow_absolute: bool = False) -> str:
    """Validate that *value* is a safe filesystem path.

    Checks:
        - Must be a string.
        - Must not be empty.
        - Must not contain ``..`` components (path traversal).
        - Must not contain tilde (home-dir expansion).
        - Must not contain control characters.
        - When ``allow_absolute`` is ``False`` (default), must not start
          with ``/``.

    Returns the validated path string.
    """
    _require_str("path", value)
    path_str: str = value  # type: ignore[assignment]

    if not path_str.strip():
        raise ValidationError("path", "Path must not be empty")

    for pattern in _TRAVERSAL_PATTERNS:
        if pattern.search(path_str):
            raise ValidationError(
                "path",
                f"Path contains suspicious pattern: {pattern.pattern!r}",
            )

    if not allow_absolute and path_str.startswith("/"):
        raise ValidationError(
            "path", "Absolute paths are not allowed. Use a relative path."
        )

    # Reject overly long paths (arbitrary sanity limit).
    if len(path_str) > 4096:
        raise ValidationError(
            "path", f"Path exceeds maximum length (4096): {len(path_str)}"
        )

    # Verify the path is representable on this platform (no null bytes etc.)
    try:
        Path(path_str).as_posix()
    except ValueError as exc:
        raise ValidationError("path", f"Malformed path: {exc}") from None

    return path_str


def validate_command(value: object) -> str:
    """Validate a shell command string.

    Rejects:
        - Non-string values.
        - Empty strings.
        - Any shell metacharacters (``;``, ``|``, ``&``, backtick, ``$``,
          ``(``, ``)``, ``{``, ``}``, ``<``, ``>``, ``#``, ``!``, ``*``,
          ``?``, ``[``, ``]``, ``~``, ``'``, ``"``).
        - Commands starting with ``-`` (flag-like).

    Returns the validated command string.
    """
    _require_str("command", value)
    cmd: str = value  # type: ignore[assignment]

    if not cmd.strip():
        raise ValidationError("command", "Command must not be empty")

    if cmd.strip().startswith("-"):
        raise ValidationError(
            "command", "Command must not start with a dash"
        )

    # Check for shell metacharacters.
    if _SHELL_META.search(cmd):
        # Find the first offending character for a helpful message.
        for ch in cmd:
            if _SHELL_META.match(ch):
                raise ValidationError(
                    "command",
                    f"Shell metacharacter {ch!r} is not allowed in commands",
                )

    if len(cmd) > 2048:
        raise ValidationError(
            "command", f"Command exceeds maximum length (2048): {len(cmd)}"
        )

    return cmd.strip()


def validate_string(value: object, *, field: str = "value",
                    max_length: int = 10_000) -> str:
    """Validate a generic string argument.

    Rejects non-strings, empty strings, strings with embedded control
    characters (potential prompt injection vectors), and strings exceeding
    *max_length*.
    """
    _require_str(field, value)
    s: str = value  # type: ignore[assignment]

    if not s.strip():
        raise ValidationError(field, "Value must not be empty")

    # Reject control characters (except \n, \r, \t which are legitimate
    # in many tool arguments).
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", s):
        raise ValidationError(
            field,
            "Value contains disallowed control characters",
        )

    if len(s) > max_length:
        raise ValidationError(
            field,
            f"Value exceeds maximum length ({max_length}): {len(s)}",
        )

    return s


def validate_integer(value: object, *, field: str = "value",
                      min_value: int | None = None,
                      max_value: int | None = None) -> int:
    """Validate an integer argument with optional bounds."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(field, f"Expected an integer, got {type(value).__name__}")

    if min_value is not None and value < min_value:
        raise ValidationError(
            field, f"Value {value} is below minimum {min_value}"
        )
    if max_value is not None and value > max_value:
        raise ValidationError(
            field, f"Value {value} exceeds maximum {max_value}"
        )
    return value


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _require_str(field: str, value: object) -> None:
    if not isinstance(value, str):
        raise ValidationError(
            field,
            f"Expected a string, got {type(value).__name__}",
        )