"""Conversation state manager with compaction and token tracking."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

Role = Literal["system", "user", "assistant", "tool"]


@dataclass
class Message:
    """A single turn in a conversation."""

    role: Role
    content: str
    token_count: int = 0

    def __post_init__(self) -> None:
        if self.token_count <= 0:
            self.token_count = estimate_tokens(self.content)


# ---------------------------------------------------------------------------
# Token estimation
# ---------------------------------------------------------------------------


def estimate_tokens(text: str) -> int:
    """Approximate token count using a simple character-based heuristic.

    The heuristic counts 1 token per 4 characters for English text and
    adds 2 tokens for common whitespace boundaries.  This is intentionally
    simple — real tokenizers vary by provider and model.
    """
    if not text:
        return 0
    char_count = len(text)
    # ~4 chars per token on average; ceil to avoid underestimation
    base = max(1, math.ceil(char_count / 4))
    # Extra tokens for newline / paragraph boundaries
    newlines = text.count("\n")
    return base + newlines


# ---------------------------------------------------------------------------
# Conversation state
# ---------------------------------------------------------------------------


class ConversationState:
    """Manages a multi-turn conversation with automatic compaction.

    The state holds an ordered list of :class:`Message` objects and tracks
    cumulative token usage.  When ``add_message`` would exceed the token
    budget, callers should invoke :meth:`compact` to trim older messages
    while preserving the system prompt (if present) and the most recent
    turns.

    Usage::

        conv = ConversationState(max_tokens=4096, system_prompt="You are a helpful assistant.")
        conv.add_message("user", "What is the capital of France?")
        conv.add_message("assistant", "Paris.")
        print(conv.token_count)  # approximate total
        conv.compact()           # trim if over budget
    """

    def __init__(
        self,
        max_tokens: int = 8192,
        system_prompt: str | None = None,
    ) -> None:
        if max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        self._max_tokens = max_tokens
        self._messages: list[Message] = []
        self._system_prompt: Message | None = None
        if system_prompt is not None:
            self._system_prompt = Message(role="system", content=system_prompt)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def messages(self) -> list[Message]:
        """Return all messages, including the system prompt when present."""
        if self._system_prompt is not None:
            return [self._system_prompt, *self._messages]
        return list(self._messages)

    @property
    def token_count(self) -> int:
        """Return approximate total token count of all messages."""
        total = 0
        if self._system_prompt is not None:
            total += self._system_prompt.token_count
        for m in self._messages:
            total += m.token_count
        return total

    @property
    def max_tokens(self) -> int:
        return self._max_tokens

    @max_tokens.setter
    def max_tokens(self, value: int) -> None:
        if value <= 0:
            raise ValueError("max_tokens must be positive")
        self._max_tokens = value

    @property
    def is_above_budget(self) -> bool:
        """Return True if current tokens meet or exceed the configured max."""
        return self.token_count >= self._max_tokens

    @property
    def turn_count(self) -> int:
        """Return the number of user+assistant exchanges (rounds)."""
        return (len(self._messages) + 1) // 2  # floor division by 2

    # ------------------------------------------------------------------
    # Mutators
    # ------------------------------------------------------------------

    def add_message(self, role: Role, content: str) -> Message:
        """Append a new message and return it.

        The message is always added regardless of token budget — callers
        should invoke :meth:`compact` when they detect the budget is
        exceeded.
        """
        msg = Message(role=role, content=content)
        self._messages.append(msg)
        return msg

    def add_user_message(self, content: str) -> Message:
        """Convenience: add a user message."""
        return self.add_message("user", content)

    def add_assistant_message(self, content: str) -> Message:
        """Convenience: add an assistant message."""
        return self.add_message("assistant", content)

    def pop_last(self) -> Message | None:
        """Remove and return the most recent message (never the system prompt)."""
        if not self._messages:
            return None
        return self._messages.pop()

    def clear(self) -> None:
        """Remove all non-system messages."""
        self._messages.clear()

    # ------------------------------------------------------------------
    # Compaction
    # ------------------------------------------------------------------

    def compact(self, *, preserve_turns: int = 2) -> int:
        """Compact the conversation to stay within the token budget.

        The compaction strategy is:

        1. Keep the system prompt (if any) **always**.
        2. Keep the most recent ``preserve_turns * 2`` messages (each turn
           is a user + assistant pair).
        3. Summarize older messages by replacing them with a single
           compacted ``user`` message containing a summary placeholder.
        4. If still over budget, drop the oldest remaining messages one
           pair at a time (never fewer than one full turn).

        Returns
        -------
        int
            Number of tokens removed (difference before and after).
        """
        if not self._messages:
            return 0

        before = self.token_count
        if not self.is_above_budget:
            return 0

        # How many messages to keep from the tail
        keep_count = min(preserve_turns * 2, len(self._messages))

        # Messages to summarise
        summarise_count = len(self._messages) - keep_count
        if summarise_count > 0:
            to_summarise = self._messages[:summarise_count]
            # Count tokens in the summarised block
            summarised_tokens = sum(m.token_count for m in to_summarise)
            summary = Message(
                role="user",
                content=f"[Compacted summary of {summarise_count // 2} previous turns — {summarised_tokens} tokens]",
            )
            # Keep the newer messages
            self._messages = [summary] + self._messages[summarise_count:]

        # If still over budget, drop oldest messages (keep at least 1)
        while self.is_above_budget and len(self._messages) > 1:
            # Prefer dropping the oldest non-summary message
            drop_idx = 1 if summarise_count > 0 and len(self._messages) > 2 else 0
            if drop_idx >= len(self._messages):
                break
            self._messages.pop(drop_idx)

        # Last resort: if a single message is over budget, truncate its content
        if self.is_above_budget and len(self._messages) == 1:
            msg = self._messages[0]
            target_len = max(1, len(msg.content) // 2)
            msg.content = msg.content[:target_len] + "… [truncated]"
            msg.token_count = estimate_tokens(msg.content)

        after = self.token_count
        return before - after

    # ------------------------------------------------------------------
    # Export / serialisation helpers
    # ------------------------------------------------------------------

    def to_openai_messages(self) -> list[dict]:
        """Export messages as OpenAI-format dict list (for API calls)."""
        return [
            {"role": m.role, "content": m.content} for m in self.messages
        ]

    def to_anthropic_messages(self) -> tuple[list[dict], str | None]:
        """Export for Anthropic's API (separate system prompt).

        Returns ``(messages, system)`` where *system* is the system prompt
        text or *None*.
        """
        system = self._system_prompt.content if self._system_prompt else None
        msgs = [
            {"role": m.role, "content": m.content}
            for m in self._messages
        ]
        return msgs, system

    def __len__(self) -> int:
        return len(self._messages) + (1 if self._system_prompt else 0)

    def __repr__(self) -> str:
        return (
            f"ConversationState("
            f"messages={len(self._messages)}, "
            f"tokens={self.token_count}/{self._max_tokens})"
        )