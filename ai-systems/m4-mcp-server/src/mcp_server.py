"""Simplified MCP (Model Context Protocol) server implementation.

This is a pedagogical implementation of the MCP specification subset.
It exposes tools over a JSON-RPC 2.0 message interface and applies
security controls — input validation, output sanitisation, and
permission boundaries — at every layer.

Tools
-----
- ``read_file``    — Read a file from an allowed directory.
- ``search_notes`` — Search for text across files in allowed directories.
- ``run_command``  — Execute a whitelisted shell command (read-only).
"""

from __future__ import annotations

import json
import os
import subprocess
import traceback
from pathlib import Path
from typing import Any, Callable

from auth_boundary import PermissionBoundary, PermissionDenied, PermissionPolicy
from sanitizer import OutputSanitizer, sanitize_output
from validator import ValidationError, validate_command, validate_path, validate_string


# ---------------------------------------------------------------------------
# Tool definition
# ---------------------------------------------------------------------------

class ToolSpec:
    """Describes a single tool the server exposes."""

    def __init__(
        self,
        name: str,
        description: str,
        handler: Callable[..., Any],
        input_schema: dict[str, Any],
    ) -> None:
        self.name = name
        self.description = description
        self.handler = handler
        self.input_schema = input_schema


# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------

class MCPServer:
    """Minimal MCP server with built-in security controls.

    Usage::

        server = MCPServer()
        response = server.handle_message({
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "read_file", "arguments": {"path": "data.txt"}},
            "id": 1,
        })
    """

    def __init__(
        self,
        permission_boundary: PermissionBoundary | None = None,
        sanitizer: OutputSanitizer | None = None,
        *,
        cwd: str | os.PathLike[str] | None = None,
    ) -> None:
        self._boundary = permission_boundary or PermissionBoundary()
        self._sanitizer = sanitizer or OutputSanitizer()
        self._cwd = Path(cwd).resolve() if cwd else None
        self._tools: dict[str, ToolSpec] = {}
        self._register_tools()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any]:
        """Process a single JSON-RPC 2.0 message and return a response.

        Supported methods:

        - ``tools/list``      — List available tools (no params).
        - ``tools/call``      — Invoke a tool.
          Params: ``{"name": str, "arguments": dict}``.
        """
        req_id = message.get("id")

        # --- JSON-RPC version check -----------------------------------------
        if message.get("jsonrpc") != "2.0":
            return self._error(req_id, -32600, "Invalid Request: jsonrpc must be '2.0'")

        method = message.get("method", "")
        params = message.get("params", {})

        # --- Method dispatch -------------------------------------------------
        if method == "tools/list":
            return self._handle_list(req_id)
        elif method == "tools/call":
            return self._handle_call(req_id, params)
        else:
            return self._error(req_id, -32601, f"Method not found: {method}")

    @property
    def tools(self) -> dict[str, ToolSpec]:
        return dict(self._tools)

    # ------------------------------------------------------------------
    # Tool registration
    # ------------------------------------------------------------------

    def _register_tools(self) -> None:
        self._register(ToolSpec(
            name="read_file",
            description="Read the contents of a text file from an allowed directory.",
            handler=self._tool_read_file,
            input_schema={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path to the file (within allowed directories).",
                    },
                },
                "required": ["path"],
            },
        ))

        self._register(ToolSpec(
            name="search_notes",
            description="Search for a keyword or phrase across files in allowed directories.",
            handler=self._tool_search_notes,
            input_schema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search term (plain text, not regex).",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "Maximum number of matching lines to return (1-200).",
                        "default": 50,
                    },
                },
                "required": ["query"],
            },
        ))

        self._register(ToolSpec(
            name="run_command",
            description="Execute a whitelisted read-only shell command. "
                        "Only safe commands (ls, cat, head, wc, echo) are allowed.",
            handler=self._tool_run_command,
            input_schema={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Shell command to run (whitelisted executables only).",
                    },
                },
                "required": ["command"],
            },
        ))

    def _register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    # ------------------------------------------------------------------
    # Tool handlers
    # ------------------------------------------------------------------

    def _tool_read_file(self, **kwargs: Any) -> str:
        raw_path = kwargs.get("path", "")
        validated_path = validate_path(raw_path)
        allowed_path = self._boundary.check_file_access(validated_path)

        try:
            data = allowed_path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            raise ToolError(f"File not found: {validated_path}")
        except PermissionError:
            raise ToolError(f"Permission denied: {validated_path}")
        except OSError as exc:
            raise ToolError(f"Error reading file: {exc}")

        self._boundary.check_output_size(data)
        return sanitize_output(data)

    def _tool_search_notes(self, **kwargs: Any) -> str:
        query = kwargs.get("query", "")
        max_results = kwargs.get("max_results", 50)

        validated_query = validate_string(query, field="query", max_length=500)
        validated_max = self._validate_max_results(max_results)

        allowed_dirs = self._boundary.policy.allowed_dirs
        matches: list[str] = []

        for directory in allowed_dirs:
            if not directory.is_dir():
                continue
            for file_path in directory.rglob("*"):
                if not file_path.is_file():
                    continue
                # Skip binary files by extension
                if _is_binary_suffix(file_path.suffix):
                    continue
                if len(matches) >= validated_max:
                    break
                try:
                    for line_no, line in enumerate(
                        file_path.read_text(encoding="utf-8", errors="replace").splitlines(),
                        start=1,
                    ):
                        if validated_query.lower() in line.lower():
                            relative = file_path.relative_to(directory)
                            match_str = f"{relative}:{line_no}: {line.strip()}"
                            sanitized = sanitize_output(match_str)
                            matches.append(sanitized)
                            if len(matches) >= validated_max:
                                break
                except (OSError, UnicodeDecodeError):
                    continue

        if not matches:
            return f"No matches found for '{query}'."

        result = "\n".join(matches)
        self._boundary.check_output_size(result)
        return result

    def _tool_run_command(self, **kwargs: Any) -> str:
        raw_command = kwargs.get("command", "")
        validated_command = validate_command(raw_command)
        self._boundary.check_command(validated_command)

        try:
            result = subprocess.run(
                validated_command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=30,
                cwd=self._cwd,
            )
        except subprocess.TimeoutExpired:
            raise ToolError("Command timed out after 30 seconds")
        except OSError as exc:
            raise ToolError(f"Command execution failed: {exc}")

        output = result.stdout or ""
        if result.returncode != 0:
            output += f"\n[stderr]\n{result.stderr}"

        self._boundary.check_output_size(output)
        return sanitize_output(output)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_max_results(value: object) -> int:
        from validator import validate_integer
        return validate_integer(
            value, field="max_results", min_value=1, max_value=200,
        )

    def _handle_list(self, req_id: Any) -> dict[str, Any]:
        tools_list = []
        for spec in self._tools.values():
            tools_list.append({
                "name": spec.name,
                "description": spec.description,
                "inputSchema": spec.input_schema,
            })
        return self._result(req_id, {"tools": tools_list})

    def _handle_call(self, req_id: Any, params: Any) -> dict[str, Any]:
        if not isinstance(params, dict):
            return self._error(req_id, -32602, "Invalid params: expected object")

        name = params.get("name", "")
        arguments = params.get("arguments", {})

        if not isinstance(name, str) or not name:
            return self._error(req_id, -32602, "Invalid params: 'name' must be a non-empty string")
        if not isinstance(arguments, dict):
            return self._error(req_id, -32602, "Invalid params: 'arguments' must be an object")

        spec = self._tools.get(name)
        if spec is None:
            return self._error(
                req_id, -32602,
                f"Unknown tool: '{name}'. Available: {sorted(self._tools)}",
            )

        try:
            result = spec.handler(**arguments)
        except (ValidationError, PermissionDenied) as exc:
            return self._error(req_id, -32000, str(exc))
        except ToolError as exc:
            return self._error(req_id, -32001, str(exc))
        except Exception:
            return self._error(req_id, -32603, traceback.format_exc())

        return self._result(req_id, {"content": [{"type": "text", "text": result}]})

    # ------------------------------------------------------------------
    # JSON-RPC envelope helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }


# ---------------------------------------------------------------------------
# ToolError
# ---------------------------------------------------------------------------

class ToolError(Exception):
    """Raised by a tool handler for a user-visible error (not a bug)."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

_BINARY_SUFFIXES: frozenset[str] = frozenset({
    ".pyc", ".pyo", ".so", ".dll", ".dylib", ".bin",
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".ico", ".svg",
    ".mp3", ".mp4", ".avi", ".mov", ".mkv", ".wav", ".flac",
    ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".pptx",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".db", ".sqlite", ".sqlite3",
    ".o", ".a", ".lib", ".obj",
    ".ico", ".icns",
})


def _is_binary_suffix(suffix: str) -> bool:
    return suffix.lower() in _BINARY_SUFFIXES