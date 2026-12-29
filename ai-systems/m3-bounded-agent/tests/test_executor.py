"""Tests for tool validation and approval gates."""

from __future__ import annotations

import pytest

from executor import ExecutionResult, ReadFileTool, RunShellTool, ToolExecutor, ToolProposal, WriteFileTool
from human_in_loop import (
    ApprovalCache,
    ApprovalDecision,
    ApprovalGate,
    ApprovalRequest,
    AutoApprovalGate,
    ConsoleApprovalGate,
    PolicyGate,
)
from tool_schemas import BUILTIN_TOOLS, ToolPermission


@pytest.fixture
def executor() -> ToolExecutor:
    gate = AutoApprovalGate()
    ex = ToolExecutor(approval_gate=gate)
    ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))
    ex.register_tool(BUILTIN_TOOLS["write_file"], WriteFileTool(BUILTIN_TOOLS["write_file"]))
    ex.register_tool(BUILTIN_TOOLS["run_shell"], RunShellTool(BUILTIN_TOOLS["run_shell"]))
    return ex


# ---------------------------------------------------------------------------
#  Validation
# ---------------------------------------------------------------------------


class TestValidation:
    def test_valid_proposal_passes(self, executor: executor) -> None:  # type: ignore[name-defined]
        """A well-formed proposal should validate without error."""
        proposal = ToolProposal(
            tool_name="read_file",
            arguments={"path": "/tmp/test.txt"},
            rationale="Testing validation.",
        )
        err = executor.validate(proposal)
        assert err is None

    def test_missing_required_field(self, executor: executor) -> None:  # type: ignore[name-defined]
        """Missing required argument should return an error."""
        proposal = ToolProposal(
            tool_name="read_file",
            arguments={},  # missing 'path'
            rationale="Missing arg.",
        )
        err = executor.validate(proposal)
        assert err is not None
        assert "Missing required argument" in err

    def test_unknown_tool(self, executor: executor) -> None:  # type: ignore[name-defined]
        """An unregistered tool should be rejected."""
        proposal = ToolProposal(
            tool_name="nonexistent_tool",
            arguments={},
            rationale="Unknown tool.",
        )
        err = executor.validate(proposal)
        assert err is not None
        assert "Unknown" in err or "disallowed" in err

    def test_unknown_argument(self, executor: executor) -> None:  # type: ignore[name-defined]
        """An argument not in the schema should be rejected."""
        proposal = ToolProposal(
            tool_name="read_file",
            arguments={"path": "/tmp/x", "spurious": True},
            rationale="Extra arg.",
        )
        err = executor.validate(proposal)
        assert err is not None
        assert "Unknown argument" in err

    def test_execute_validation_failure(self, executor: executor) -> None:  # type: ignore[name-defined]
        """execute() should return a failed result when validation fails."""
        proposal = ToolProposal(tool_name="read_file", arguments={}, rationale="Missing arg.")
        result = executor.execute(proposal)
        assert result.success is False
        assert result.error is not None


# ---------------------------------------------------------------------------
#  Approval gates
# ---------------------------------------------------------------------------


class TestAutoApprovalGate:
    def test_approves_allowed_tool(self) -> None:
        gate = AutoApprovalGate()
        proposal = ToolProposal("read_file", {"path": "/tmp/x"}, "test")
        request = gate.evaluate(proposal, ToolPermission.ALWAYS_ALLOW)
        assert request.decision is ApprovalDecision.APPROVED

    def test_denies_forbidden_tool(self) -> None:
        gate = AutoApprovalGate()
        proposal = ToolProposal("send_email", {"to": ["x@y.com"]}, "test")
        request = gate.evaluate(proposal, ToolPermission.FORBIDDEN)
        assert request.decision is ApprovalDecision.DENIED

    def test_approval_cache_prompt_once(self) -> None:
        cache = ApprovalCache()
        gate = AutoApprovalGate(cache)
        proposal = ToolProposal("web_search", {"query": "hello"}, "test")

        # First call: approved
        r1 = gate.evaluate(proposal, ToolPermission.PROMPT_ONCE)
        assert r1.decision is ApprovalDecision.APPROVED

        # Second call: cached
        r2 = gate.evaluate(proposal, ToolPermission.PROMPT_ONCE)
        assert r2.decision is ApprovalDecision.APPROVED

        # The cache was used
        assert cache.is_approved("web_search")


class TestPolicyGate:
    def test_custom_policy(self) -> None:
        def deny_everything(
            proposal: ToolProposal, permission: ToolPermission
        ) -> ApprovalDecision:
            return ApprovalDecision.DENIED

        gate = PolicyGate(policy=deny_everything)
        proposal = ToolProposal("read_file", {"path": "/tmp/x"}, "test")
        request = gate.evaluate(proposal, ToolPermission.ALWAYS_ALLOW)
        assert request.decision is ApprovalDecision.DENIED

    def test_selective_deny(self) -> None:
        def deny_write(proposal: ToolProposal, permission: ToolPermission) -> ApprovalDecision:
            if proposal.tool_name == "write_file":
                return ApprovalDecision.DENIED
            return ApprovalDecision.APPROVED

        gate = PolicyGate(policy=deny_write)
        write_proposal = ToolProposal("write_file", {"path": "/tmp/x", "content": "data"}, "test")
        read_proposal = ToolProposal("read_file", {"path": "/tmp/x"}, "test")

        assert gate.evaluate(write_proposal, ToolPermission.ALWAYS_ALLOW).decision is ApprovalDecision.DENIED
        assert gate.evaluate(read_proposal, ToolPermission.ALWAYS_ALLOW).decision is ApprovalDecision.APPROVED

    def test_policy_escalates(self) -> None:
        def escalate(proposal: ToolProposal, permission: ToolPermission) -> ApprovalDecision:
            return ApprovalDecision.ESCALATED

        gate = PolicyGate(policy=escalate)
        proposal = ToolProposal("read_file", {"path": "/tmp/x"}, "test")
        request = gate.evaluate(proposal, ToolPermission.ALWAYS_ALLOW)
        assert request.decision is ApprovalDecision.ESCALATED


class TestConsoleApprovalGate:
    """Console gate cannot be exercised interactively in tests, but we can
    verify that FORBIDDEN tools are rejected without prompting."""

    def test_denies_forbidden_without_prompt(self) -> None:
        gate = ConsoleApprovalGate()
        proposal = ToolProposal("send_email", {"to": ["x@y.com"]}, "test")
        request = gate.evaluate(proposal, ToolPermission.FORBIDDEN)
        assert request.decision is ApprovalDecision.DENIED
        assert "forbidden" in request.reason.lower()

    def test_cached_approval_skips_prompt(self) -> None:
        cache = ApprovalCache()
        cache.mark_approved("web_search")
        gate = ConsoleApprovalGate(cache=cache)
        proposal = ToolProposal("web_search", {"query": "hello"}, "test")
        request = gate.evaluate(proposal, ToolPermission.PROMPT_ONCE)
        assert request.decision is ApprovalDecision.APPROVED
        assert "cached" in request.reason.lower()


# ---------------------------------------------------------------------------
#  Executor integration with approval
# ---------------------------------------------------------------------------


class TestExecutorApprovalIntegration:
    def test_denied_tool_returns_failure(self) -> None:
        """When the approval gate denies, execute() returns failure."""
        gate = PolicyGate(policy=lambda p, perm: ApprovalDecision.DENIED)
        ex = ToolExecutor(approval_gate=gate)
        ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))

        proposal = ToolProposal("read_file", {"path": "/tmp/x"}, "test")
        result = ex.execute(proposal)
        assert result.success is False
        assert "denied" in result.error.lower()

    def test_approved_tool_runs(self, executor: executor) -> None:  # type: ignore[name-defined]
        """When approved, the tool actually executes."""
        proposal = ToolProposal("read_file", {"path": "/tmp/nonexistent-xyz-test"}, "test")
        result = executor.execute(proposal)
        # File doesn't exist, so it should fail, but the failure is from
        # execution not from denial — so we check the error content.
        assert result.success is False
        assert "not found" in result.error.lower() or "No such file" in result.error


# ---------------------------------------------------------------------------
#  Execution results
# ---------------------------------------------------------------------------


class TestExecutionResult:
    def test_result_fields(self) -> None:
        r = ExecutionResult(success=True, output="hello", token_cost=5.0, duration_ms=10.0)
        assert r.success is True
        assert r.output == "hello"
        assert r.token_cost == 5.0
        assert r.duration_ms == 10.0