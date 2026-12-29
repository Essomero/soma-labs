"""Happy-path tests for the MCP server tools.

Tests cover the normal operation of each tool via JSON-RPC messages.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from auth_boundary import PermissionBoundary, PermissionPolicy
from mcp_server import MCPServer


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_workspace(tmp_path: Path) -> Path:
    """Populate a temporary directory with sample files."""
    (tmp_path / "hello.txt").write_text("Hello, MCP world!\nLine two.\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "notes.md").write_text(
        "# Notes\n\nThis is a searchable note.\nMCP is great.\n"
    )
    return tmp_path


@pytest.fixture
def server(tmp_workspace: Path) -> MCPServer:
    """Build an MCPServer whose cwd and allowed dirs are the temp workspace."""
    policy = PermissionPolicy(allowed_dirs=(tmp_workspace,))
    boundary = PermissionBoundary(policy)
    return MCPServer(permission_boundary=boundary, cwd=tmp_workspace)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def call_tool(server: MCPServer, name: str, **kwargs: object) -> dict:
    """Send a tools/call message and return the response."""
    return server.handle_message({
        "jsonrpc": "2.0",
        "method": "tools/call",
        "params": {"name": name, "arguments": kwargs},
        "id": 1,
    })


def list_tools(server: MCPServer) -> dict:
    """Send a tools/list message and return the response."""
    return server.handle_message({
        "jsonrpc": "2.0",
        "method": "tools/list",
        "id": 1,
    })


# ---------------------------------------------------------------------------
# tools/list
# ---------------------------------------------------------------------------

class TestToolsList:
    def test_returns_tool_list(self, server: MCPServer) -> None:
        response = list_tools(server)
        assert response["jsonrpc"] == "2.0"
        assert response["id"] == 1
        tools = response["result"]["tools"]
        names = {t["name"] for t in tools}
        assert names == {"read_file", "search_notes", "run_command"}

    def test_each_tool_has_required_fields(self, server: MCPServer) -> None:
        response = list_tools(server)
        for tool in response["result"]["tools"]:
            assert "name" in tool
            assert "description" in tool
            assert "inputSchema" in tool


# ---------------------------------------------------------------------------
# read_file
# ---------------------------------------------------------------------------

class TestReadFile:
    def test_reads_existing_file(self, server: MCPServer) -> None:
        response = call_tool(server, "read_file", path="hello.txt")
        assert "error" not in response, response.get("error")
        content = response["result"]["content"]
        assert len(content) == 1
        assert "Hello, MCP world!" in content[0]["text"]

    def test_file_in_subdirectory(self, server: MCPServer) -> None:
        response = call_tool(server, "read_file", path="sub/notes.md")
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        assert "searchable note" in text

    def test_nonexistent_file_returns_error(self, server: MCPServer) -> None:
        response = call_tool(server, "read_file", path="does_not_exist.txt")
        assert response.get("error") is not None
        assert "not found" in response["error"]["message"].lower()

    def test_reading_binary_file_is_allowed(self, tmp_workspace: Path, server: MCPServer) -> None:
        (tmp_workspace / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        response = call_tool(server, "read_file", path="image.png")
        assert "error" not in response, response.get("error")


# ---------------------------------------------------------------------------
# search_notes
# ---------------------------------------------------------------------------

class TestSearchNotes:
    def test_finds_matching_lines(self, server: MCPServer) -> None:
        response = call_tool(server, "search_notes", query="MCP")
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        assert "hello.txt:1: Hello, MCP world!" in text
        # notes.md has 4 lines including blank ones; "MCP is great." is line 4
        assert "notes.md:4: MCP is great." in text

    def test_case_insensitive_search(self, server: MCPServer) -> None:
        response = call_tool(server, "search_notes", query="mcp")
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        assert "MCP" in text

    def test_no_match_returns_message(self, server: MCPServer) -> None:
        response = call_tool(server, "search_notes", query="zzz_nonexistent_zzz")
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        assert "No matches" in text

    def test_max_results_limits_output(self, tmp_workspace: Path, server: MCPServer) -> None:
        (tmp_workspace / "many_lines.txt").write_text("match\n" * 100)
        response = call_tool(server, "search_notes", query="match", max_results=10)
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        lines = text.strip().split("\n")
        assert len(lines) == 10


# ---------------------------------------------------------------------------
# run_command
# ---------------------------------------------------------------------------

class TestRunCommand:
    def test_echo(self, server: MCPServer) -> None:
        response = call_tool(server, "run_command", command="echo hello mcp")
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        assert "hello mcp" in text

    def test_ls(self, server: MCPServer) -> None:
        response = call_tool(server, "run_command", command="ls")
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        assert "hello.txt" in text
        assert "sub" in text

    def test_head(self, server: MCPServer) -> None:
        response = call_tool(server, "run_command", command="head -n 1 hello.txt")
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        assert "Hello, MCP world!" in text

    def test_command_returns_stderr_on_error(self, server: MCPServer) -> None:
        response = call_tool(server, "run_command", command="cat nonexistent")
        assert "error" not in response, response.get("error")
        text = response["result"]["content"][0]["text"]
        assert "stderr" in text or "No such file" in text


# ---------------------------------------------------------------------------
# JSON-RPC envelope
# ---------------------------------------------------------------------------

class TestJSONRPCEnvelope:
    def test_missing_jsonrpc_field(self, server: MCPServer) -> None:
        response = server.handle_message({
            "method": "tools/list",
            "id": 1,
        })
        assert response.get("error") is not None
        assert response["error"]["code"] == -32600

    def test_unknown_method(self, server: MCPServer) -> None:
        response = server.handle_message({
            "jsonrpc": "2.0",
            "method": "unknown_method",
            "id": 2,
        })
        assert response.get("error") is not None
        assert response["error"]["code"] == -32601

    def test_unknown_tool(self, server: MCPServer) -> None:
        response = server.handle_message({
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "nonexistent_tool", "arguments": {}},
            "id": 3,
        })
        assert response.get("error") is not None
        assert "Unknown tool" in response["error"]["message"]

    def test_missing_tool_name(self, server: MCPServer) -> None:
        response = server.handle_message({
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"arguments": {}},
            "id": 4,
        })
        assert response.get("error") is not None
        assert response["error"]["code"] == -32602

    def test_missing_id_not_an_error(self, server: MCPServer) -> None:
        """A notification (no id) is valid JSON-RPC — it gets a result with null id."""
        response = server.handle_message({
            "jsonrpc": "2.0",
            "method": "tools/list",
        })
        assert response.get("error") is None
        assert response["id"] is None