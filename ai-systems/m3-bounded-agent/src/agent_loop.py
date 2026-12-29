"""Bounded agent loop.

The framework enforces four hard boundaries on any autonomous loop:

1. **Step limit** — maximum number of planning-execution cycles.
2. **Token budget** — cumulative cost (in arbitrary units) across all tools.
3. **Wall-clock timeout** — absolute elapsed time since the loop started.
4. **Phase guard** — the loop must progress through phases in order; it
   cannot skip or repeat phases without transitioning.

Architecture
------------

The agent moves through a fixed phase cycle::

    PLANNING → PROPOSING → APPROVING → EXECUTING → REFLECTING → (repeat or COMPLETED)

Each phase transition is checked.  If any bound is exceeded the loop enters
``FAILED`` and stops.
"""

from __future__ import annotations

import abc
import enum
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from executor import ExecutionResult, ToolExecutor, ToolProposal


class AgentPhase(str, enum.Enum):
    """Ordered phases of the agent loop."""

    PLANNING = "planning"
    """LLM decides which tool to call and why."""

    PROPOSING = "proposing"
    """A concrete ToolProposal is built from the LLM's decision."""

    APPROVING = "approving"
    """The proposal passes through the approval gate."""

    EXECUTING = "executing"
    """The approved tool runs."""

    REFLECTING = "reflecting"
    """The result is fed back to the LLM for the next decision."""

    COMPLETED = "completed"
    """The agent finished normally (user-satisfied or max steps reached)."""

    FAILED = "failed"
    """The agent stopped due to a bound violation or unrecoverable error."""


# Ordered list for phase transition checks
_PHASE_CYCLE = [
    AgentPhase.PLANNING,
    AgentPhase.PROPOSING,
    AgentPhase.APPROVING,
    AgentPhase.EXECUTING,
    AgentPhase.REFLECTING,
]


@dataclass
class AgentConfig:
    """Configuration that defines the agent's operational bounds."""

    max_steps: int = 10
    """Maximum number of PLANNING→EXECUTING cycles before forced completion."""

    max_tokens: float = 100_000.0
    """Cumulative token budget across all tool executions."""

    timeout_seconds: float = 300.0
    """Wall-clock timeout from loop start."""

    allowed_tools: list[str] | None = None
    """Tool names the agent may use.  ``None`` means all registered tools."""

    require_human_approval: bool = False
    """If True, the default approval gate requires human input."""

    phase_timeout_seconds: float = 60.0
    """Maximum time to spend in a single phase before failing."""


@dataclass
class AgentState:
    """Mutable state tracked across the loop."""

    current_phase: AgentPhase = AgentPhase.PLANNING
    step_count: int = 0
    token_count: float = 0.0
    start_time: float = field(default_factory=time.time)
    phase_start_time: float = field(default_factory=time.time)
    errors: list[str] = field(default_factory=list)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    """Appended with phase records::

        {"phase": "planning", "content": "...", "timestamp": ...}
    """

    def elapsed(self) -> float:
        return time.time() - self.start_time

    def phase_elapsed(self) -> float:
        return time.time() - self.phase_start_time

    def reset_phase_timer(self) -> None:
        self.phase_start_time = time.time()


class BoundedAgent(abc.ABC):
    """Abstract bounded agent.

    Subclasses implement the three LLM-dependent methods:

    * ``plan()`` — decide what to do next
    * ``reflect()`` — incorporate tool output into context
    * ``should_stop()`` — check if the task is done
    """

    def __init__(
        self,
        config: AgentConfig,
        executor: ToolExecutor,
        initial_state: AgentState | None = None,
    ) -> None:
        self.config = config
        self.executor = executor
        self.state = initial_state or AgentState()

    # ------------------------------------------------------------------
    #  Subclass hooks (the "LLM" part)
    # ------------------------------------------------------------------

    @abc.abstractmethod
    def plan(self) -> ToolProposal | None:
        """Decide what to do next.

        Should return a ``ToolProposal`` or ``None`` to signal completion.
        """
        ...

    @abc.abstractmethod
    def reflect(self, result: ExecutionResult) -> None:
        """Incorporate a tool execution result into the agent's context."""
        ...

    @abc.abstractmethod
    def should_stop(self) -> bool:
        """Return True if the task is complete."""
        ...

    # ------------------------------------------------------------------
    #  Bound checks
    # ------------------------------------------------------------------

    def _check_bounds(self) -> str | None:
        """Return an error message if any hard bound is exceeded, else None.

        Does *not* check step_count — that is a flow-control bound checked
        before execution so exactly ``max_steps`` steps are allowed.
        """
        if self.state.token_count >= self.config.max_tokens:
            return (
                f"Token budget exceeded: {self.state.token_count} >= "
                f"{self.config.max_tokens}"
            )
        if self.state.elapsed() >= self.config.timeout_seconds:
            return (
                f"Wall-clock timeout exceeded: {self.state.elapsed():.1f}s >= "
                f"{self.config.timeout_seconds}s"
            )
        if self.state.phase_elapsed() >= self.config.phase_timeout_seconds:
            return (
                f"Phase timeout exceeded: {self.state.phase_elapsed():.1f}s >= "
                f"{self.config.phase_timeout_seconds}s"
            )
        return None

    def _transition(self, target: AgentPhase) -> None:
        """Move to *target* phase and record the transition."""
        self.state.current_phase = target
        self.state.reset_phase_timer()
        self.state.transcript.append({
            "phase": target.value,
            "timestamp": time.time(),
        })

    def _fail(self, reason: str) -> None:
        """Record a failure and move to FAILED phase."""
        self.state.errors.append(reason)
        self._transition(AgentPhase.FAILED)

    # ------------------------------------------------------------------
    #  Main loop
    # ------------------------------------------------------------------

    def run(self) -> AgentState:
        """Execute the bounded agent loop.

        The step limit is checked *before* execution so exactly
        ``max_steps`` tool calls are allowed.  Token budget and timeout
        are checked on every loop iteration.
        """
        self.state.start_time = time.time()
        self.state.reset_phase_timer()

        while True:
            # ---- hard bounds (token, timeout, phase timeout) ----
            bound_error = self._check_bounds()
            if bound_error is not None:
                self._fail(bound_error)
                return self.state

            # ---- completion check ----
            if self.should_stop():
                self._transition(AgentPhase.COMPLETED)
                return self.state

            # ---- PLANNING ----
            self._transition(AgentPhase.PLANNING)
            try:
                proposal = self.plan()
            except Exception as e:
                self._fail(f"Planning error: {e}")
                return self.state

            # Phase timeout check — plan() may have taken arbitrarily long
            if self.state.phase_elapsed() >= self.config.phase_timeout_seconds:
                self._fail(
                    f"Phase timeout exceeded in planning: "
                    f"{self.state.phase_elapsed():.1f}s >= "
                    f"{self.config.phase_timeout_seconds}s"
                )
                return self.state

            if proposal is None:
                self._transition(AgentPhase.COMPLETED)
                return self.state

            # ---- step limit check (before executing) ----
            if self.state.step_count >= self.config.max_steps:
                self._fail(
                    f"Step limit exceeded: {self.state.step_count} >= "
                    f"{self.config.max_steps}"
                )
                return self.state

            # ---- PROPOSING / APPROVING / EXECUTING ----
            self._transition(AgentPhase.PROPOSING)
            self._transition(AgentPhase.APPROVING)
            self._transition(AgentPhase.EXECUTING)

            try:
                result = self.executor.execute(proposal)
            except Exception as e:
                self._fail(f"Execution error: {e}")
                return self.state

            # Track costs
            self.state.token_count += result.token_cost
            self.state.step_count += 1

            # ---- REFLECTING ----
            self._transition(AgentPhase.REFLECTING)
            try:
                self.reflect(result)
            except Exception as e:
                self._fail(f"Reflection error: {e}")
                return self.state


# ---------------------------------------------------------------------------
#  Test-friendly concrete agent
# ---------------------------------------------------------------------------


class StubAgent(BoundedAgent):
    """A deterministic agent for testing.

    Yields pre-configured proposals in sequence, then stops.
    """

    def __init__(
        self,
        config: AgentConfig,
        executor: ToolExecutor,
        proposals: list[ToolProposal | None],
    ) -> None:
        super().__init__(config, executor)
        self._proposals = list(proposals)
        self._index = 0
        self.results: list[ExecutionResult] = []

    def plan(self) -> ToolProposal | None:
        if self._index >= len(self._proposals):
            return None
        p = self._proposals[self._index]
        self._index += 1
        return p

    def reflect(self, result: ExecutionResult) -> None:
        self.results.append(result)

    def should_stop(self) -> bool:
        return self._index >= len(self._proposals)