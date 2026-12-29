"""Tests for the bounded agent loop: step limits, timeouts, token budgets."""

from __future__ import annotations

import time

import pytest

from agent_loop import AgentConfig, AgentPhase, AgentState, StubAgent
from executor import ReadFileTool, ToolExecutor, ToolProposal
from human_in_loop import AutoApprovalGate
from tool_schemas import BUILTIN_TOOLS


@pytest.fixture
def executor() -> ToolExecutor:
    gate = AutoApprovalGate()
    ex = ToolExecutor(approval_gate=gate)
    # Register read_file so we have a working tool
    ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))
    return ex


@pytest.fixture
def harmless_proposal() -> ToolProposal:
    return ToolProposal(
        tool_name="read_file",
        arguments={"path": "/tmp/nonexistent-test-file-xyz"},
        rationale="Test probe.",
    )


# ---------------------------------------------------------------------------
#  Step limit
# ---------------------------------------------------------------------------


class TestStepLimit:
    def test_stops_at_max_steps(self, executor: executor) -> None:  # type: ignore[name-defined]
        """Agent with max_steps=3 should stop after 3 proposals."""
        config = AgentConfig(max_steps=3, max_tokens=1_000_000, timeout_seconds=60)
        proposals = [
            ToolProposal("read_file", {"path": "/tmp/a"}, "step 1"),
            ToolProposal("read_file", {"path": "/tmp/b"}, "step 2"),
            ToolProposal("read_file", {"path": "/tmp/c"}, "step 3"),
            ToolProposal("read_file", {"path": "/tmp/d"}, "step 4"),
        ]
        agent = StubAgent(config, executor, proposals)
        state = agent.run()

        assert state.current_phase is AgentPhase.FAILED
        assert state.step_count >= 3
        assert any("Step limit exceeded" in e for e in state.errors)

    def test_exact_max_steps_succeeds(self, executor: executor) -> None:  # type: ignore[name-defined]
        """Agent with max_steps=2 and 2 proposals should complete."""
        config = AgentConfig(max_steps=2, max_tokens=1_000_000, timeout_seconds=60)
        proposals = [
            ToolProposal("read_file", {"path": "/tmp/a"}, "step 1"),
            ToolProposal("read_file", {"path": "/tmp/b"}, "step 2"),
        ]
        agent = StubAgent(config, executor, proposals)
        state = agent.run()

        # 2 steps used, none left → should_stop → COMPLETED
        assert state.current_phase is AgentPhase.COMPLETED
        assert state.step_count == 2

    def test_zero_steps_disallows_anything(self, executor: executor) -> None:  # type: ignore[name-defined]
        """max_steps=0 should fail immediately."""
        config = AgentConfig(max_steps=0, max_tokens=1_000_000, timeout_seconds=60)
        proposals = [ToolProposal("read_file", {"path": "/tmp/a"}, "step 1")]
        agent = StubAgent(config, executor, proposals)
        state = agent.run()

        assert state.current_phase is AgentPhase.FAILED


# ---------------------------------------------------------------------------
#  Token budget
# ---------------------------------------------------------------------------


class TestTokenBudget:
    def test_exceeds_token_budget(self, executor: executor, tmp_path) -> None:  # type: ignore[name-defined]
        """Agent with tiny token budget should fail after first read.

        Use a file that exists so read_file charges token cost.
        """
        f = tmp_path / "sample.txt"
        f.write_text("hello world, this is some content to read")

        config = AgentConfig(max_steps=10, max_tokens=1.0, timeout_seconds=60)
        proposals = [
            ToolProposal("read_file", {"path": str(f)}, "step 1"),
            ToolProposal("read_file", {"path": str(f)}, "step 2"),
        ]
        agent = StubAgent(config, executor, proposals)
        state = agent.run()

        assert state.current_phase is AgentPhase.FAILED
        assert any("Token budget exceeded" in e for e in state.errors)

    def test_large_budget_allows_many_steps(self, executor: executor, tmp_path) -> None:  # type: ignore[name-defined]
        """Large budget should not cause false-positive failures."""
        f = tmp_path / "data.txt"
        f.write_text("some content for the test")

        config = AgentConfig(max_steps=5, max_tokens=1_000_000, timeout_seconds=60)
        proposals = [
            ToolProposal("read_file", {"path": str(f)}, f"step {i}") for i in range(5)
        ]
        agent = StubAgent(config, executor, proposals)
        state = agent.run()

        assert state.current_phase is AgentPhase.COMPLETED
        assert state.token_count > 0  # tokens were tracked


# ---------------------------------------------------------------------------
#  Wall-clock timeout
# ---------------------------------------------------------------------------


class TestTimeout:
    def test_timeout_exceeded(self, executor: executor) -> None:  # type: ignore[name-defined]
        """Agent with a 0-second timeout should fail immediately."""
        config = AgentConfig(max_steps=10, max_tokens=1_000_000, timeout_seconds=0.0)
        proposals = [
            ToolProposal("read_file", {"path": "/tmp/a"}, "step 1"),
        ]
        agent = StubAgent(config, executor, proposals)
        state = agent.run()

        assert state.current_phase is AgentPhase.FAILED
        assert any("timeout" in e.lower() for e in state.errors)

    def test_timeout_during_long_planning(self) -> None:
        """Agent that spends too long in a phase should hit phase timeout."""
        config = AgentConfig(
            max_steps=10,
            max_tokens=1_000_000,
            timeout_seconds=60,
            phase_timeout_seconds=0.001,  # sub-millisecond
        )
        gate = AutoApprovalGate()
        ex = ToolExecutor(approval_gate=gate)
        ex.register_tool(BUILTIN_TOOLS["read_file"], ReadFileTool(BUILTIN_TOOLS["read_file"]))

        proposals = [ToolProposal("read_file", {"path": "/tmp/a"}, "step 1")]

        class SlowStubAgent(StubAgent):
            def plan(self) -> ToolProposal | None:
                import time
                time.sleep(0.01)  # longer than phase_timeout_seconds
                return super().plan()

        agent = SlowStubAgent(config, ex, proposals)
        state = agent.run()

        assert state.current_phase is AgentPhase.FAILED
        assert any("Phase timeout" in e for e in state.errors)


# ---------------------------------------------------------------------------
#  State tracking
# ---------------------------------------------------------------------------


class TestStateTracking:
    def test_transcript_records_phases(self, executor: executor) -> None:  # type: ignore[name-defined]
        """Transcript should contain phase records in order."""
        config = AgentConfig(max_steps=1, max_tokens=1_000_000, timeout_seconds=60)
        proposals = [ToolProposal("read_file", {"path": "/tmp/a"}, "step 1")]
        agent = StubAgent(config, executor, proposals)
        state = agent.run()

        phases = [entry["phase"] for entry in state.transcript]
        # Should include PLANNING, PROPOSING, APPROVING, EXECUTING, REFLECTING, then COMPLETED
        assert "planning" in phases
        assert "proposing" in phases
        assert "approving" in phases
        assert "executing" in phases
        assert "reflecting" in phases
        assert "completed" in phases

    def test_elapsed_time_increases(self, executor: executor) -> None:  # type: ignore[name-defined]
        """elapsed() should report increasing time."""
        config = AgentConfig(max_steps=2, max_tokens=1_000_000, timeout_seconds=60)
        proposals = [
            ToolProposal("read_file", {"path": "/tmp/a"}, "step 1"),
            ToolProposal("read_file", {"path": "/tmp/b"}, "step 2"),
        ]
        agent = StubAgent(config, executor, proposals)
        t0 = time.time()
        agent.run()
        t1 = time.time()
        assert 0 < agent.state.elapsed() <= t1 - t0 + 0.1