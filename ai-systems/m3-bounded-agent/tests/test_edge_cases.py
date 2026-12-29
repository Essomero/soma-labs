"""Tests for edge cases: infinite loops, permission violations, error recovery."""

from __future__ import annotations

import pytest

from agent_loop import AgentConfig, AgentPhase, StubAgent
from executor import ExecutionResult, ReadFileTool, ToolExecutor, ToolProposal
from human_in_loop import ApprovalCache, ApprovalDecision, PolicyGate
from tool_schemas import BUILTIN_TOOLS, ToolPermission


# ---------------------------------------------------------------------------
#  Infinite loop / cyclic behaviour
# ---------------------------------------------------------------------------


class TestInfiniteLoopPrevention:
    """The agent must never loop forever regardless of what plan() returns."""

    def test_never_loops_on_repeated_proposals(self) -> None:
        """If plan() keeps returning the same proposal, step limit catches it."""
        config = AgentConfig(max_steps=5, max_tokens=1_000_000, timeout_seconds=60)
        gate = PolicyGate(policy=lambda p, perm: ApprovalDecision.APPROVED)
        ex = ToolExecutor(approval_gate=gate)
        ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))

        # Always returns the same proposal → should hit step limit, not hang
        proposals = [
            ToolProposal("read_file", {"path": "/tmp/loop"}, "same tool again")
        ] * 20  # way more than max_steps

        agent = StubAgent(config, ex, proposals)
        state = agent.run()
        assert state.current_phase is AgentPhase.FAILED
        assert state.step_count <= config.max_steps + 1  # may overshoot by 1

    def test_none_proposal_stops_immediately(self) -> None:
        """plan() returning None should stop without executing anything."""
        config = AgentConfig(max_steps=100, max_tokens=1_000_000, timeout_seconds=60)
        gate = PolicyGate(policy=lambda p, perm: ApprovalDecision.APPROVED)
        ex = ToolExecutor(approval_gate=gate)

        agent = StubAgent(config, ex, proposals=[None])
        state = agent.run()
        assert state.current_phase is AgentPhase.COMPLETED
        assert state.step_count == 0


# ---------------------------------------------------------------------------
#  Permission violations
# ---------------------------------------------------------------------------


class TestPermissionViolations:
    """The system must never execute a tool whose permission level forbids it."""

    def test_forbidden_tool_not_executed(self) -> None:
        """A FORBIDDEN tool should be denied even if proposed."""
        config = AgentConfig(max_steps=5, max_tokens=1_000_000, timeout_seconds=60)
        ex = ToolExecutor(approval_gate=PolicyGate(policy=lambda p, perm: ApprovalDecision.DENIED))
        ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))

        proposals = [ToolProposal("read_file", {"path": "/tmp/secret"}, "attempt")]
        agent = StubAgent(config, ex, proposals)
        state = agent.run()
        assert state.current_phase is AgentPhase.COMPLETED  # agent completed, tool was denied
        # The result should reflect denial
        assert len(agent.results) == 1
        assert agent.results[0].success is False
        assert "denied" in agent.results[0].error.lower()

    def test_executor_rejects_unregistered_tool(self) -> None:
        """A tool not in the allowed set should be rejected at validation."""
        config = AgentConfig(max_steps=5, max_tokens=1_000_000, timeout_seconds=60)
        ex = ToolExecutor(approval_gate=PolicyGate(policy=lambda p, perm: ApprovalDecision.APPROVED))
        # Intentionally *not* registering read_file
        proposals = [ToolProposal("read_file", {"path": "/tmp/x"}, "unregistered")]
        agent = StubAgent(config, ex, proposals)
        state = agent.run()
        assert state.current_phase is AgentPhase.COMPLETED
        assert len(agent.results) == 1
        assert agent.results[0].success is False

    def test_cached_permission_not_bypassed(self) -> None:
        """A PROMPT_ONCE tool that was approved once should not be approved
        for a *different* tool name from the cache."""
        cache = ApprovalCache()
        cache.mark_approved("write_file")  # only write_file is cached

        gate = PolicyGate(
            policy=lambda p, perm: ApprovalDecision.APPROVED,
            cache=cache,
        )

        # read_file is not in cache → policy runs, should approve
        proposal = ToolProposal("read_file", {"path": "/tmp/x"}, "test")
        request = gate.evaluate(proposal, ToolPermission.PROMPT_ONCE)
        # The policy approves everything, so this works. But the point is
        # that the cache *did not* match read_file.
        assert request.decision is ApprovalDecision.APPROVED
        assert "cached" not in request.reason.lower()


# ---------------------------------------------------------------------------
#  Error recovery
# ---------------------------------------------------------------------------


class TestErrorRecovery:
    """The agent should continue after recoverable errors (tool execution
    failures) and only fail on bound violations or unrecoverable errors."""

    def test_continues_after_tool_failure(self) -> None:
        """A failing tool should not crash the loop — the error goes to reflect()."""
        config = AgentConfig(max_steps=3, max_tokens=1_000_000, timeout_seconds=60)
        gate = PolicyGate(policy=lambda p, perm: ApprovalDecision.APPROVED)
        ex = ToolExecutor(approval_gate=gate)
        ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))

        proposals = [
            ToolProposal("read_file", {"path": "/tmp/does-not-exist-1"}, "will fail"),
            ToolProposal("read_file", {"path": "/tmp/does-not-exist-2"}, "will also fail"),
            None,  # signal completion
        ]
        agent = StubAgent(config, ex, proposals)
        state = agent.run()
        assert state.current_phase is AgentPhase.COMPLETED
        # Both tool calls happened and failed, but the loop continued
        assert len(agent.results) == 2
        assert all(r.success is False for r in agent.results)

    def test_stops_on_planning_exception(self) -> None:
        """An exception in plan() should fail the agent.

        Override should_stop so the loop actually reaches plan().
        """
        config = AgentConfig(max_steps=5, max_tokens=1_000_000, timeout_seconds=60)
        ex = ToolExecutor()

        class CrashAgent(StubAgent):
            def should_stop(self) -> bool:
                return False  # never stop — let the exception terminate

            def plan(self) -> ToolProposal | None:
                raise RuntimeError("planning crashed")

        agent = CrashAgent(config, ex, proposals=[])
        state = agent.run()

        assert state.current_phase is AgentPhase.FAILED
        assert any("Planning error" in e for e in state.errors)

    def test_stops_on_reflection_exception(self) -> None:
        """An exception in reflect() should fail the agent."""
        config = AgentConfig(max_steps=5, max_tokens=1_000_000, timeout_seconds=60)
        gate = PolicyGate(policy=lambda p, perm: ApprovalDecision.APPROVED)
        ex = ToolExecutor(approval_gate=gate)
        ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))

        class CrashReflectAgent(StubAgent):
            def reflect(self, result: ExecutionResult) -> None:
                raise RuntimeError("reflection crashed")

        agent = CrashReflectAgent(
            config, ex,
            proposals=[ToolProposal("read_file", {"path": "/tmp/x"}, "crash")],
        )
        state = agent.run()
        assert state.current_phase is AgentPhase.FAILED
        assert any("Reflection error" in e for e in state.errors)


# ---------------------------------------------------------------------------
#  Phase ordering
# ---------------------------------------------------------------------------


class TestPhaseOrdering:
    """The agent must not skip or reorder phases."""

    def test_phase_progression(self) -> None:
        """Phases should follow the expected cycle."""
        config = AgentConfig(max_steps=1, max_tokens=1_000_000, timeout_seconds=60)
        gate = PolicyGate(policy=lambda p, perm: ApprovalDecision.APPROVED)
        ex = ToolExecutor(approval_gate=gate)
        ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))

        proposals = [ToolProposal("read_file", {"path": "/tmp/x"}, "test")]
        agent = StubAgent(config, ex, proposals)
        state = agent.run()

        phase_names = [e["phase"] for e in state.transcript]
        expected_order = [
            "planning", "proposing", "approving",
            "executing", "reflecting", "completed",
        ]
        # Extract the first occurrence of each expected phase in order
        filtered = [p for p in expected_order if p in phase_names]
        assert filtered == expected_order, f"Got {filtered}"


# ---------------------------------------------------------------------------
#  Empty / degenerate configs
# ---------------------------------------------------------------------------


class TestDegenerateConfigs:
    def test_no_tokens_available(self) -> None:
        """max_tokens=0 should fail immediately."""
        config = AgentConfig(max_steps=10, max_tokens=0.0, timeout_seconds=60)
        ex = ToolExecutor()
        agent = StubAgent(config, ex, proposals=[ToolProposal("read_file", {"path": "/tmp/x"}, "test")])
        state = agent.run()
        assert state.current_phase is AgentPhase.FAILED

    def test_zero_timeout_immediate_fail(self) -> None:
        """timeout_seconds=0 should fail on the first bound check."""
        config = AgentConfig(max_steps=10, max_tokens=1_000_000, timeout_seconds=0.0)
        ex = ToolExecutor()
        agent = StubAgent(config, ex, proposals=[ToolProposal("read_file", {"path": "/tmp/x"}, "test")])
        state = agent.run()
        assert state.current_phase is AgentPhase.FAILED