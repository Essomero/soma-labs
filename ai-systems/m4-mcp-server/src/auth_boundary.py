"""Permission boundary and least-privilege enforcement for the MCP server.

Defines an allowlist-based permission model: every tool invocation must
explicitly declare the resources it intends to access, and the boundary
checks each access against a configured policy before permitting it.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence


# ---------------------------------------------------------------------------
# Policy model
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PermissionPolicy:
    """Read-only policy that defines the allowed surface for tools.

    Attributes:
        allowed_dirs: Absolute directory paths tools may read.
        allowed_commands: Shell commands that run_command may execute
            (executable basenames, e.g. ``{"ls", "cat", "head", "wc"}``).
        allowed_schemes: URI schemes tools may fetch (``{"file", "note"}``).
        max_file_size: Maximum bytes a single read_file call may return.
        restricted_patterns: Regex patterns whose match in output triggers
            redaction (e.g. API keys, secrets).
    """

    allowed_dirs: tuple[Path, ...] = field(default_factory=lambda: (Path.cwd(),))
    allowed_commands: tuple[str, ...] = ("ls", "cat", "head", "wc", "echo")
    allowed_schemes: tuple[str, ...] = ("file", "note")
    max_file_size: int = 1_048_576  # 1 MiB
    restricted_patterns: tuple[str, ...] = (
        r"(?i)(api[_-]?key|secret|token|password|credential)\s*[:=]\s*\S+",
    )


# ---------------------------------------------------------------------------
# Permission result
# ---------------------------------------------------------------------------

class PermissionDenied(Exception):
    """Raised when a tool request violates the permission policy."""

    def __init__(self, reason: str, /) -> None:
        self.reason = reason
        super().__init__(reason)


# ---------------------------------------------------------------------------
# Boundary checker
# ---------------------------------------------------------------------------

class PermissionBoundary:
    """Enforces the least-privilege boundary for every tool invocation.

    Usage::

        boundary = PermissionBoundary(PermissionPolicy())
        boundary.check_file_access("/etc/passwd")  # raises PermissionDenied
    """

    def __init__(self, policy: PermissionPolicy | None = None) -> None:
        self._policy = policy or PermissionPolicy()

    # -- public checks -------------------------------------------------------

    def check_file_access(self, path: str | os.PathLike[str]) -> Path:
        """Resolve *path* and verify it sits inside an allowed directory.

        For relative paths, tries resolving against each allowed directory
        first before falling back to CWD resolution.  This ensures the
        boundary works regardless of the server's current working directory.

        Returns the resolved absolute path on success.
        Raises ``PermissionDenied`` if the path is outside the boundary.
        """
        p = Path(path)
        candidates: list[Path] = []

        if not p.is_absolute():
            # Try relative to each allowed directory first.
            for allowed in self._policy.allowed_dirs:
                candidates.append((allowed / p).resolve())
        # Always include CWD-based resolution as a fallback.
        candidates.append(p.resolve())

        for resolved in candidates:
            for allowed in self._policy.allowed_dirs:
                try:
                    resolved.relative_to(allowed.resolve())
                except ValueError:
                    continue
                return resolved

        raise PermissionDenied(
            f"Access denied: '{p}' is not in any allowed directory "
            f"({[str(d) for d in self._policy.allowed_dirs]})"
        )

    def check_command(self, command: str) -> str:
        """Validate a shell command against the allowed-commands list.

        Extracts the executable basename and compares it (case-sensitive)
        against ``allowed_commands``. Returns the validated command string
        on success.
        """
        try:
            tokens = shlex.split(command)
        except ValueError as exc:
            raise PermissionDenied(f"Unparseable command: {exc}") from None

        if not tokens:
            raise PermissionDenied("Empty command")

        executable = os.path.basename(tokens[0])
        if executable not in self._policy.allowed_commands:
            raise PermissionDenied(
                f"Command '{executable}' is not in the allowlist: "
                f"{sorted(self._policy.allowed_commands)}"
            )
        return command

    def check_scheme(self, uri: str) -> str:
        """Verify the URI scheme is in the allowed list."""
        scheme = uri.split(":", 1)[0].lower() if ":" in uri else ""
        if scheme not in self._policy.allowed_schemes:
            raise PermissionDenied(
                f"URI scheme '{scheme}' is not allowed. "
                f"Allowed schemes: {sorted(self._policy.allowed_schemes)}"
            )
        return uri

    def check_output_size(self, data: bytes | str) -> bytes | str:
        """Reject output that exceeds the configured size limit."""
        size = len(data)
        if size > self._policy.max_file_size:
            kind = "bytes" if isinstance(data, bytes) else "characters"
            raise PermissionDenied(
                f"Output too large: {size} {kind} "
                f"(limit: {self._policy.max_file_size})"
            )
        return data

    # -- helpers -------------------------------------------------------------

    @property
    def policy(self) -> PermissionPolicy:
        return self._policy