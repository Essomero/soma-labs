"""Tool executor that separates *proposal* from *execution*.

The flow::

    LLM proposes tool call  →  proposal validated against schema
                           →  approval gate decides
                           →  executor runs the tool
                           →  result returned to LLM

No tool is ever executed before its proposal passes both schema validation
*and* the approval gate.
"""

from __future__ import annotations

import abc
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from human_in_loop import ApprovalDecision, ApprovalGate, ApprovalRequest, AutoApprovalGate
from tool_schemas import ToolPermission, ToolProposal, ToolSchema


# ---------------------------------------------------------------------------
#  Result
# ---------------------------------------------------------------------------


@dataclass
class ExecutionResult:
    """Outcome of a tool execution."""

    success: bool
    output: str = ""
    error: str = ""
    token_cost: float = 0.0
    duration_ms: float = 0.0


# ---------------------------------------------------------------------------
#  Tool implementations
# ---------------------------------------------------------------------------


class ToolImplementation(abc.ABC):
    """A callable implementation bound to a schema."""

    def __init__(self, schema: ToolSchema) -> None:
        self.schema = schema

    @abc.abstractmethod
    def execute(self, arguments: dict[str, Any]) -> ExecutionResult:
        ...


class ReadFileTool(ToolImplementation):
    def execute(self, arguments: dict[str, Any]) -> ExecutionResult:
        path = Path(arguments["path"])
        max_bytes = arguments.get("max_bytes", 8192)
        start = time.monotonic()
        try:
            if not path.exists():
                return ExecutionResult(
                    success=False,
                    error=f"File not found: {path}",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            if path.is_dir():
                return ExecutionResult(
                    success=False,
                    error=f"Path is a directory: {path}",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            data = path.read_bytes()[:max_bytes]
            return ExecutionResult(
                success=True,
                output=data.decode("utf-8", errors="replace"),
                token_cost=len(data) / 4.0,
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=str(e),
                duration_ms=(time.monotonic() - start) * 1000,
            )


class WriteFileTool(ToolImplementation):
    def execute(self, arguments: dict[str, Any]) -> ExecutionResult:
        path = Path(arguments["path"])
        content = arguments["content"]
        append = arguments.get("append", False)
        start = time.monotonic()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            mode = "a" if append else "w"
            with path.open(mode, encoding="utf-8") as f:
                f.write(content)
            return ExecutionResult(
                success=True,
                output=f"Wrote {len(content.encode('utf-8'))} bytes to {path}",
                token_cost=len(content) / 4.0,
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=str(e),
                duration_ms=(time.monotonic() - start) * 1000,
            )


class RunShellTool(ToolImplementation):
    def execute(self, arguments: dict[str, Any]) -> ExecutionResult:
        command = arguments["command"]
        timeout = arguments.get("timeout", 30)
        start = time.monotonic()
        try:
            result = subprocess.run(
                shlex.split(command),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            output = result.stdout
            if result.stderr:
                output += "\n--- stderr ---\n" + result.stderr
            return ExecutionResult(
                success=result.returncode == 0,
                output=output,
                error="" if result.returncode == 0 else f"Exit code {result.returncode}",
                token_cost=len(output) / 4.0,
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except subprocess.TimeoutExpired:
            return ExecutionResult(
                success=False,
                error=f"Command timed out after {timeout}s",
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=str(e),
                duration_ms=(time.monotonic() - start) * 1000,
            )


class ListDirectoryTool(ToolImplementation):
    def execute(self, arguments: dict[str, Any]) -> ExecutionResult:
        path = Path(arguments["path"])
        start = time.monotonic()
        try:
            if not path.exists():
                return ExecutionResult(
                    success=False,
                    error=f"Path not found: {path}",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            if not path.is_dir():
                return ExecutionResult(
                    success=False,
                    error=f"Path is not a directory: {path}",
                    duration_ms=(time.monotonic() - start) * 1000,
                )
            entries = []
            for child in sorted(path.iterdir()):
                stat = child.stat()
                entries.append({
                    "name": child.name,
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                    "is_dir": child.is_dir(),
                })
            import json
            return ExecutionResult(
                success=True,
                output=json.dumps(entries, indent=2),
                duration_ms=(time.monotonic() - start) * 1000,
            )
        except Exception as e:
            return ExecutionResult(
                success=False,
                error=str(e),
                duration_ms=(time.monotonic() - start) * 1000,
            )


# ---------------------------------------------------------------------------
#  Executor
# ---------------------------------------------------------------------------

# Map schema names to implementations
_IMPLEMENTATIONS: dict[str, type[ToolImplementation]] = {
    "read_file": ReadFileTool,
    "write_file": WriteFileTool,
    "run_shell": RunShellTool,
    "list_directory": ListDirectoryTool,
}


class ToolExecutor:
    """Orchestrates validation, approval, and execution.

    Usage::

        executor = ToolExecutor(approval_gate=my_gate)
        proposal = ToolProposal("read_file", {"path": "/tmp/test.txt"})
        result = executor.execute(proposal)
    """

    def __init__(
        self,
        approval_gate: ApprovalGate | None = None,
        allowed_tools: list[ToolSchema] | None = None,
    ) -> None:
        self.approval_gate = approval_gate or AutoApprovalGate()
        self._allowed: dict[str, ToolSchema] = {}
        if allowed_tools:
            for t in allowed_tools:
                self._allowed[t.name] = t
        self._implementations: dict[str, ToolImplementation] = {}

    def register_tool(self, schema: ToolSchema, impl: ToolImplementation) -> None:
        """Register a tool schema and its implementation."""
        self._allowed[schema.name] = schema
        self._implementations[schema.name] = impl

    def is_allowed(self, tool_name: str) -> bool:
        """Check if a tool name is in the allowed set."""
        return tool_name in self._allowed

    def validate(self, proposal: ToolProposal) -> str | None:
        """Validate a proposal against its schema.

        Returns ``None`` on success, or an error message string.
        """
        schema = self._allowed.get(proposal.tool_name)
        if schema is None:
            return f"Unknown or disallowed tool: {proposal.tool_name}"

        args = proposal.arguments
        # Check required fields
        for req in schema.required_inputs:
            if req not in args:
                return f"Missing required argument '{req}' for tool '{proposal.tool_name}'"

        # Check for unknown fields
        known = set(schema.input_properties.keys())
        for key in args:
            if key not in known:
                return f"Unknown argument '{key}' for tool '{proposal.tool_name}'"

        return None

    def execute(self, proposal: ToolProposal) -> ExecutionResult:
        """Full pipeline: validate → approve → execute.

        Returns an ``ExecutionResult``.  If validation or approval fails the
        result will have ``success=False`` and a descriptive error.
        """
        # 1. Validate
        err = self.validate(proposal)
        if err is not None:
            return ExecutionResult(success=False, error=err)

        schema = self._allowed[proposal.tool_name]
        permission = schema.permission

        # 2. Approve
        request: ApprovalRequest = self.approval_gate.evaluate(proposal, permission)
        if request.decision is not ApprovalDecision.APPROVED:
            return ExecutionResult(
                success=False,
                error=f"Execution denied: {request.reason}",
            )

        # 3. Execute
        impl = self._implementations.get(proposal.tool_name)
        if impl is None:
            return ExecutionResult(
                success=False,
                error=f"No implementation registered for tool '{proposal.tool_name}'",
            )

        return impl.execute(proposal.arguments)