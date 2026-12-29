"""Human-in-the-loop approval gate.

Separates the *decision to act* from the *act itself*. Every tool proposal
passes through an ``ApprovalGate`` that decides whether to approve, deny, or
escalate.
"""

from __future__ import annotations

import abc
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable

from tool_schemas import ToolPermission, ToolProposal


class ApprovalDecision(str, Enum):
    """Outcome of an approval request."""

    APPROVED = "approved"
    DENIED = "denied"
    ESCALATED = "escalated"
    """The gate could not decide — pass to a higher authority (e.g. a human)."""


@dataclass
class ApprovalRequest:
    """Record of a single approval event."""

    proposal: ToolProposal
    """The tool call being evaluated."""

    permission: ToolPermission
    """Effective permission level for this tool at decision time."""

    timestamp: float = field(default_factory=time.time)
    reason: str = ""
    """Human-readable justification for the decision."""

    decision: ApprovalDecision | None = None
    """Set by the gate when it rules."""


@dataclass
class ApprovalCache:
    """Caches approvals for ``PROMPT_ONCE`` tools within a session."""

    approved_tools: set[str] = field(default_factory=set)

    def is_approved(self, tool_name: str) -> bool:
        return tool_name in self.approved_tools

    def mark_approved(self, tool_name: str) -> None:
        self.approved_tools.add(tool_name)


class ApprovalGate(abc.ABC):
    """Abstract gate that every tool proposal must pass through."""

    def __init__(self, cache: ApprovalCache | None = None) -> None:
        self.cache = cache or ApprovalCache()

    @abc.abstractmethod
    def decide(self, request: ApprovalRequest) -> ApprovalRequest:
        """Return the request with ``decision`` and ``reason`` filled in."""
        ...

    def evaluate(
        self,
        proposal: ToolProposal,
        permission: ToolPermission,
    ) -> ApprovalRequest:
        """Convenience: build a request and run it through ``decide``."""
        request = ApprovalRequest(
            proposal=proposal,
            permission=permission,
        )
        return self.decide(request)


# ---------------------------------------------------------------------------
#  Concrete gates
# ---------------------------------------------------------------------------


class AutoApprovalGate(ApprovalGate):
    """Approves everything that is not FORBIDDEN.

    Useful for testing and fully-autonomous operation.
    """

    def decide(self, request: ApprovalRequest) -> ApprovalRequest:
        if request.permission is ToolPermission.FORBIDDEN:
            request.decision = ApprovalDecision.DENIED
            request.reason = "Tool is forbidden in this session."
        else:
            request.decision = ApprovalDecision.APPROVED
            request.reason = "Auto-approval gate."
            self.cache.mark_approved(request.proposal.tool_name)
        return request


class PolicyGate(ApprovalGate):
    """Approval gate driven by an explicit policy callback.

    The *policy* callable receives (proposal, permission) and returns a
    decision.  This allows arbitrary logic: rate limits, time-of-day
    restrictions, budget caps, etc.
    """

    def __init__(
        self,
        policy: Callable[[ToolProposal, ToolPermission], ApprovalDecision],
        cache: ApprovalCache | None = None,
    ) -> None:
        super().__init__(cache)
        self._policy = policy

    def decide(self, request: ApprovalRequest) -> ApprovalRequest:
        if request.permission is ToolPermission.FORBIDDEN:
            request.decision = ApprovalDecision.DENIED
            request.reason = "Tool is forbidden in this session."
            return request

        if (
            request.permission is ToolPermission.PROMPT_ONCE
            and self.cache.is_approved(request.proposal.tool_name)
        ):
            request.decision = ApprovalDecision.APPROVED
            request.reason = "Cached approval from earlier in session."
            return request

        decision = self._policy(request.proposal, request.permission)
        request.decision = decision
        request.reason = f"Policy decision: {decision.value}"
        if decision is ApprovalDecision.APPROVED:
            self.cache.mark_approved(request.proposal.tool_name)
        return request


class ConsoleApprovalGate(ApprovalGate):
    """Prompts a human on the terminal for each approval.

    Falls back to DENIED on EOF or empty input.
    """

    def decide(self, request: ApprovalRequest) -> ApprovalRequest:
        if request.permission is ToolPermission.FORBIDDEN:
            request.decision = ApprovalDecision.DENIED
            request.reason = "Tool is forbidden in this session."
            return request

        if (
            request.permission is ToolPermission.PROMPT_ONCE
            and self.cache.is_approved(request.proposal.tool_name)
        ):
            request.decision = ApprovalDecision.APPROVED
            request.reason = "Cached approval from earlier in session."
            return request

        proposal = request.proposal
        print("\n--- APPROVAL REQUIRED ---")
        print(f"Tool:   {proposal.tool_name}")
        print(f"Args:   {proposal.arguments}")
        print(f"Cost:   {proposal.estimated_cost}")
        print(f"Reason: {proposal.rationale}")
        resp = input("Approve? [y/N/escalate] ").strip().lower()

        if resp in ("y", "yes"):
            request.decision = ApprovalDecision.APPROVED
            request.reason = "Approved by human operator."
            if request.permission is ToolPermission.PROMPT_ONCE:
                self.cache.mark_approved(request.proposal.tool_name)
        elif resp == "escalate":
            request.decision = ApprovalDecision.ESCALATED
            request.reason = "Escalated by human operator."
        else:
            request.decision = ApprovalDecision.DENIED
            request.reason = "Denied by human operator."

        return request