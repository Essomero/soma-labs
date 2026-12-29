"""SSE streaming handler with token tracking.

Provides a composable abstraction over Server-Sent Events (SSE) from LLM
provider APIs.  Handles connection lifecycle, event parsing, token
accumulation, and configurable callbacks for each event type.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Generator, Iterator

import httpx


# ===================================================================
# Event types
# ===================================================================


class StreamEvent(str, Enum):
    """Types of events that can occur during an SSE stream."""

    CHUNK = "chunk"  # a text delta
    DONE = "done"  # stream complete
    ERROR = "error"  # provider error
    TOOL_CALL = "tool_call"  # function/tool call delta


@dataclass
class StreamToken:
    """A single token emitted during streaming.

    Attributes:
        text: The text delta for this token (may be empty for tool calls).
        event: The type of event this token represents.
        finish_reason: Reason the stream stopped, if this is the last token.
        metadata: Arbitrary provider-specific metadata.
    """

    text: str = ""
    event: StreamEvent = StreamEvent.CHUNK
    finish_reason: str | None = None
    metadata: dict = field(default_factory=dict)


# ===================================================================
# Token tracker
# ===================================================================


@dataclass
class TokenTracker:
    """Accumulates token statistics over a streaming session.

    Usage::

        tracker = TokenTracker()
        for token in handler.stream():
            tracker.record(token)
        print(tracker.summary())
    """

    total_chunks: int = 0
    total_characters: int = 0
    estimated_tokens: int = 0
    tool_calls: int = 0
    errors: int = 0
    start_time: float = 0.0
    end_time: float = 0.0
    finish_reason: str | None = None

    def start(self) -> None:
        """Mark the start of a streaming session."""
        self.start_time = time.monotonic()

    def record(self, token: StreamToken) -> None:
        """Record one emitted token."""
        self.total_chunks += 1
        if token.text:
            self.total_characters += len(token.text)
            # Approximate token count (~4 chars per token)
            self.estimated_tokens += max(1, len(token.text) // 4)
        if token.event == StreamEvent.TOOL_CALL:
            self.tool_calls += 1
        if token.event == StreamEvent.ERROR:
            self.errors += 1
        if token.finish_reason:
            self.finish_reason = token.finish_reason

    def finish(self) -> None:
        """Mark the end of a streaming session."""
        self.end_time = time.monotonic()

    @property
    def duration(self) -> float:
        """Return wall-clock duration in seconds (0 if never started)."""
        if self.start_time == 0:
            return 0.0
        end = self.end_time or time.monotonic()
        return end - self.start_time

    @property
    def tokens_per_second(self) -> float:
        """Return estimated tokens per second."""
        dur = self.duration
        if dur <= 0:
            return 0.0
        return self.estimated_tokens / dur

    def summary(self) -> dict:
        """Return a human-readable summary dict."""
        return {
            "chunks": self.total_chunks,
            "characters": self.total_characters,
            "estimated_tokens": self.estimated_tokens,
            "tool_calls": self.tool_calls,
            "errors": self.errors,
            "duration_seconds": round(self.duration, 3),
            "tokens_per_second": round(self.tokens_per_second, 1),
            "finish_reason": self.finish_reason,
        }

    def reset(self) -> None:
        """Reset all counters (reuse the tracker)."""
        self.total_chunks = 0
        self.total_characters = 0
        self.estimated_tokens = 0
        self.tool_calls = 0
        self.errors = 0
        self.start_time = 0.0
        self.end_time = 0.0
        self.finish_reason = None


# ===================================================================
# SSE parser (low-level)
# ===================================================================


def parse_sse_lines(lines: Generator[bytes, None, None]) -> Generator[dict, None, None]:
    """Parse raw SSE ``bytes`` lines into event dicts.

    Each yielded dict has keys ``event``, ``data``, ``id``, and ``retry``
    (all optional strings).

    Implements the SSE specification (``text/event-stream``) — multi-line
    data fields are joined with newlines, and ``data: [DONE]`` produces
    an event with ``data`` set to ``"[DONE]"``.
    """
    event_type = "message"
    data_buffer: list[str] = []
    event_id: str | None = None
    retry: str | None = None

    for line in lines:
        decoded = line.decode("utf-8", errors="replace").strip()

        if decoded == "":
            # Empty line = dispatch event
            if data_buffer or event_type == "message":
                yield {
                    "event": event_type,
                    "data": "\n".join(data_buffer) if data_buffer else "",
                    "id": event_id,
                    "retry": retry,
                }
            event_type = "message"
            data_buffer = []
            event_id = None
            retry = None
            continue

        if decoded.startswith(":"):
            # Comment line — skip
            continue

        colon_pos = decoded.find(":")
        if colon_pos == -1:
            field_name = decoded
            field_value = ""
        else:
            field_name = decoded[:colon_pos]
            field_value = decoded[colon_pos + 1:]
            # Leading space in value is stripped per spec
            if field_value.startswith(" "):
                field_value = field_value[1:]

        if field_name == "event":
            event_type = field_value
        elif field_name == "data":
            data_buffer.append(field_value)
        elif field_name == "id":
            event_id = field_value
        elif field_name == "retry":
            retry = field_value

    # Flush remaining buffer on stream end
    if data_buffer:
        yield {
            "event": event_type,
            "data": "\n".join(data_buffer),
            "id": event_id,
            "retry": retry,
        }


# ===================================================================
# Stream handler
# ===================================================================


@dataclass
class StreamHandler:
    """High-level SSE stream handler with token tracking.

    Wraps an ``httpx`` streaming response and yields :class:`StreamToken`
    objects.  A :class:`TokenTracker` collects usage statistics
    automatically.

    Parameters
    ----------
    on_chunk:
        Optional callback invoked for every text chunk.
    on_error:
        Optional callback invoked on error events.
    on_done:
        Optional callback invoked when the stream completes.
    """

    on_chunk: Callable[[str], None] | None = None
    on_error: Callable[[str], None] | None = None
    on_done: Callable[[dict], None] | None = None

    tracker: TokenTracker = field(default_factory=TokenTracker)

    async def stream(
        self,
        response: httpx.Response,
    ) -> Generator[StreamToken, None, None]:
        """Iterate over *response* as an SSE stream.

        Yields :class:`StreamToken` for each event.  The tracker is
        automatically started on first iteration and finished when the
        stream ends.
        """
        self.tracker.start()
        try:
            async for event in self._iter_events(response):
                token = self._process_event(event)
                self.tracker.record(token)
                yield token
        finally:
            self.tracker.finish()

    async def _iter_events(
        self, response: httpx.Response
    ) -> Generator[dict, None, None]:
        """Yield parsed SSE events from an httpx streaming response."""
        async for line_bytes in response.aiter_lines():
            if isinstance(line_bytes, str):
                line_bytes = line_bytes.encode("utf-8")
            for event in parse_sse_lines(iter([line_bytes])):
                yield event

    def _process_event(self, event: dict) -> StreamToken:
        """Convert a parsed SSE event dict into a StreamToken."""
        event_type = event.get("event", "message")
        data_str = event.get("data", "")

        if event_type == "error" or data_str.startswith("data: {\"error\""):
            self._invoke(self.on_error, data_str)
            return StreamToken(text=data_str, event=StreamEvent.ERROR)

        # OpenAI-style: data: [DONE]
        if data_str.strip() == "[DONE]":
            self._invoke(self.on_done, {"finish_reason": "stop"})
            return StreamToken(
                text="",
                event=StreamEvent.DONE,
                finish_reason="stop",
            )

        # Try parsing JSON body for rich events
        try:
            payload = json.loads(data_str)
        except (json.JSONDecodeError, TypeError):
            # Plain text chunk
            self._invoke(self.on_chunk, data_str)
            return StreamToken(text=data_str, event=StreamEvent.CHUNK)

        # JSON payload — determine what kind
        choices = payload.get("choices", [])
        if choices:
            delta = choices[0].get("delta", {})
            content = delta.get("content", "")
            finish = choices[0].get("finish_reason")

            # Tool call?
            if "tool_calls" in delta:
                self._invoke(self.on_chunk, content)
                return StreamToken(
                    text=content,
                    event=StreamEvent.TOOL_CALL,
                    finish_reason=finish,
                    metadata={"tool_calls": delta["tool_calls"]},
                )

            # Text chunk
            if content:
                self._invoke(self.on_chunk, content)
                return StreamToken(
                    text=content,
                    event=StreamEvent.CHUNK,
                    finish_reason=finish,
                )

            # Finish-only delta
            if finish:
                self._invoke(self.on_done, {"finish_reason": finish})
                return StreamToken(
                    text="",
                    event=StreamEvent.DONE,
                    finish_reason=finish,
                )

        # Anthropic-style content_block_delta
        if "type" in payload and payload["type"] == "content_block_delta":
            delta = payload.get("delta", {})
            text = delta.get("text", "")
            if text:
                self._invoke(self.on_chunk, text)
                return StreamToken(text=text, event=StreamEvent.CHUNK)

        # Fallback: treat data as text
        self._invoke(self.on_chunk, data_str)
        return StreamToken(text=data_str, event=StreamEvent.CHUNK)

    # ------------------------------------------------------------------
    # Accumulation helpers
    # ------------------------------------------------------------------

    async def accumulate_text(
        self, response: httpx.Response
    ) -> tuple[str, TokenTracker]:
        """Stream and accumulate all text into a single string.

        Returns ``(full_text, tracker)``.
        """
        parts: list[str] = []
        async for token in self.stream(response):
            if token.text:
                parts.append(token.text)
        return "".join(parts), self.tracker

    async def accumulate_tool_calls(
        self, response: httpx.Response
    ) -> tuple[list[dict], TokenTracker]:
        """Stream and collect tool call deltas.

        Returns ``(tool_calls, tracker)`` where *tool_calls* is a list of
        raw JSON tool-call payloads.
        """
        calls: list[dict] = []
        async for token in self.stream(response):
            if token.event == StreamEvent.TOOL_CALL and "tool_calls" in token.metadata:
                calls.append(token.metadata["tool_calls"])
        return calls, self.tracker

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _invoke(fn: Callable | None, arg: object) -> None:
        if fn is not None:
            fn(arg)