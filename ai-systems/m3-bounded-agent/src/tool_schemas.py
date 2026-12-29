"""Model-friendly tool schemas with rich descriptions.

Each ToolSchema mirrors a JSON Schema for an LLM function-calling endpoint.
The framework uses schemas to validate proposals before execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


@dataclass
class ToolProposal:
    """A tool invocation proposed by the LLM, not yet executed."""

    tool_name: str
    arguments: dict[str, Any]
    rationale: str = ""
    estimated_cost: float = 0.0


class ToolPermission(str, Enum):
    """Granular permission levels for tool execution."""

    ALWAYS_ALLOW = "always_allow"
    """The tool runs without human approval every time."""

    PROMPT_ONCE = "prompt_once"
    """Ask for approval on the first invocation, then cache."""

    PROMPT_EVERY = "prompt_every"
    """Require human approval on every invocation."""

    FORBIDDEN = "forbidden"
    """The tool is never allowed in the current session."""


@dataclass
class ToolSchema:
    """A single tool definition, designed to be serialised for an LLM.

    Fields mirror the OpenAPI / function-calling convention so they can be
    dumped directly into a chat completion ``tools`` array.
    """

    name: str
    """Unique identifier for the tool (snake_case)."""

    description: str
    """Human-readable explanation of what the tool does.

    Written for an LLM — be precise about side effects, cost, and
    preconditions.
    """

    input_properties: dict[str, Any]
    """JSON Schema properties object.

    Example::

        {
            "path": {
                "type": "string",
                "description": "Absolute path to the file to read.",
            },
            "max_bytes": {
                "type": "integer",
                "description": "Maximum bytes to return.",
                "default": 8192,
            },
        }
    """

    required_inputs: list[str] = field(default_factory=list)
    """Subset of property names that must be present."""

    output_description: str = ""
    """What the tool returns — written for the LLM to parse."""

    permission: ToolPermission = ToolPermission.PROMPT_EVERY
    """Default permission level for this tool."""

    cost_estimate: float = 0.0
    """Arbitrary cost units (tokens, seconds, credits)."""

    def input_schema(self) -> dict[str, Any]:
        """Return a JSON Schema ``parameters`` object."""
        return {
            "type": "object",
            "properties": dict(self.input_properties),
            "required": list(self.required_inputs),
            "additionalProperties": False,
        }

    def to_openai_tool(self) -> dict[str, Any]:
        """Format as an OpenAI-compatible tool definition."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema(),
            },
        }


# ---------------------------------------------------------------------------
#  Built-in tool catalogue
# ---------------------------------------------------------------------------

BUILTIN_TOOLS: dict[str, ToolSchema] = {
    "read_file": ToolSchema(
        name="read_file",
        description=(
            "Read the contents of a file at the given path. "
            "Use for inspecting source code, configs, or logs. "
            "Fails if the path does not exist or is a directory."
        ),
        input_properties={
            "path": {
                "type": "string",
                "description": "Absolute path to the file.",
            },
            "max_bytes": {
                "type": "integer",
                "description": "Maximum bytes to read (default 8192).",
                "default": 8192,
            },
        },
        required_inputs=["path"],
        output_description="File contents as a UTF-8 string, up to max_bytes.",
        permission=ToolPermission.ALWAYS_ALLOW,
        cost_estimate=0.1,
    ),
    "write_file": ToolSchema(
        name="write_file",
        description=(
            "Write content to a file at the given path. "
            "Creates parent directories if they do not exist. "
            "Overwrites existing content unless append=True."
        ),
        input_properties={
            "path": {
                "type": "string",
                "description": "Absolute path to the file.",
            },
            "content": {
                "type": "string",
                "description": "Content to write.",
            },
            "append": {
                "type": "boolean",
                "description": "If True, append instead of overwrite.",
                "default": False,
            },
        },
        required_inputs=["path", "content"],
        output_description="Confirmation message with byte count.",
        permission=ToolPermission.PROMPT_EVERY,
        cost_estimate=0.5,
    ),
    "run_shell": ToolSchema(
        name="run_shell",
        description=(
            "Execute a shell command and return stdout + stderr. "
            "Timeout enforced — long-running commands are killed. "
            "Use for builds, tests, and data processing."
        ),
        input_properties={
            "command": {
                "type": "string",
                "description": "Shell command to run.",
            },
            "timeout": {
                "type": "integer",
                "description": "Maximum execution time in seconds.",
                "default": 30,
            },
        },
        required_inputs=["command"],
        output_description="Combined stdout and stderr output.",
        permission=ToolPermission.PROMPT_EVERY,
        cost_estimate=2.0,
    ),
    "web_search": ToolSchema(
        name="web_search",
        description=(
            "Search the web for the given query. "
            "Returns a list of result snippets with URLs. "
            "Use when you need current information the training data does not cover."
        ),
        input_properties={
            "query": {
                "type": "string",
                "description": "Search query.",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of results.",
                "default": 5,
            },
        },
        required_inputs=["query"],
        output_description="List of {title, url, snippet} objects.",
        permission=ToolPermission.PROMPT_ONCE,
        cost_estimate=5.0,
    ),
    "list_directory": ToolSchema(
        name="list_directory",
        description=(
            "List entries in a directory. "
            "Returns file names, sizes, and modification times. "
            "Fails if the path does not exist or is a file."
        ),
        input_properties={
            "path": {
                "type": "string",
                "description": "Absolute path to the directory.",
            },
        },
        required_inputs=["path"],
        output_description="List of {name, size, modified} entries.",
        permission=ToolPermission.ALWAYS_ALLOW,
        cost_estimate=0.1,
    ),
    "send_email": ToolSchema(
        name="send_email",
        description="Send an email to one or more recipients.",
        input_properties={
            "to": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Recipient email addresses.",
            },
            "subject": {"type": "string", "description": "Email subject line."},
            "body": {"type": "string", "description": "Email body text."},
        },
        required_inputs=["to", "subject", "body"],
        output_description="Confirmation with message ID.",
        permission=ToolPermission.FORBIDDEN,
        cost_estimate=10.0,
    ),
}


def lookup_tool(name: str) -> ToolSchema:
    """Return the built-in schema for *name*, or raise KeyError."""
    if name in BUILTIN_TOOLS:
        return BUILTIN_TOOLS[name]
    raise KeyError(f"Unknown tool: {name}")


def available_tools(names: list[str]) -> list[ToolSchema]:
    """Return schemas for the given list of tool names."""
    return [lookup_tool(n) for n in names]