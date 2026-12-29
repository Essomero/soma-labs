"""End-to-end tracing for evaluation runs.

A ``TraceSpan`` records every stage of a single query through the
system: retrieval, generation, and scoring.  Traces are cheap enough
to collect on every eval run and can be replayed for debugging,
drift analysis, or visualisation.

Typical usage::

    from src.tracer import Tracer

    tracer = Tracer()
    with tracer.span("retrieve") as span:
        span.set_input(query="…", top_k=5)
        docs = retriever(query, top_k=5)
        span.set_output(docs=docs, count=len(docs))

    tracer.dump("trace.jsonl")
"""

from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Iterator


@dataclass
class TraceSpan:
    """A single named span within a trace.

    Spans nest via the ``parent_id`` field.  Each span records its
    input, output, timing, and any child spans.
    """

    name: str
    span_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    parent_id: str | None = None
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    started_at: float | None = None
    finished_at: float | None = None
    input: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    children: list[TraceSpan] = field(default_factory=list)

    @property
    def duration_ms(self) -> float:
        """Wall-clock duration in milliseconds, or 0 if not finished."""
        if self.started_at is None or self.finished_at is None:
            return 0.0
        return (self.finished_at - self.started_at) * 1000

    def set_input(self, **kwargs: Any) -> None:
        self.input = kwargs

    def set_output(self, **kwargs: Any) -> None:
        self.output = kwargs

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "span_id": self.span_id,
            "parent_id": self.parent_id,
            "trace_id": self.trace_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": round(self.duration_ms, 3),
            "input": self.input,
            "output": self.output,
            "error": self.error,
            "children": [c.to_dict() for c in self.children],
        }


class Tracer:
    """Collects and serialises trace spans.

    Usage::

        tracer = Tracer()

        with tracer.span("full_query") as root:
            with tracer.span("retrieve", parent=root) as span:
                span.set_input(query="…")
                span.set_output(docs=[…])
    """

    def __init__(self) -> None:
        self._spans: list[TraceSpan] = []

    @contextmanager
    def span(
        self,
        name: str,
        parent: TraceSpan | None = None,
    ) -> Iterator[TraceSpan]:
        """Create and yield a new ``TraceSpan``.

        The span is automatically started on entry and finished on exit.
        If *parent* is provided it is recorded as a child span.
        """
        span = TraceSpan(
            name=name,
            parent_id=parent.span_id if parent else None,
            trace_id=parent.trace_id if parent else uuid.uuid4().hex[:12],
            started_at=time.perf_counter(),
        )
        try:
            yield span
        except BaseException as exc:
            span.error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            span.finished_at = time.perf_counter()
            if parent is not None:
                parent.children.append(span)
            self._spans.append(span)

    def dump(self, path: str | Path) -> None:
        """Write all collected spans as newline-delimited JSON."""
        with Path(path).open("w") as f:
            for span in self._spans:
                f.write(json.dumps(span.to_dict(), default=str) + "\n")

    def clear(self) -> None:
        """Remove all collected spans."""
        self._spans.clear()

    def latest(self) -> list[TraceSpan]:
        """Return all spans collected so far (shallow copy)."""
        return list(self._spans)