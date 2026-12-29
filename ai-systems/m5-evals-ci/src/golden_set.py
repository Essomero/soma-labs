"""Golden dataset definitions for AI system evaluation.

A golden set is a curated collection of input-output pairs (and optional
intermediate expectations) used as ground truth when measuring system
performance.  Each test case captures what the system *should* do; the
evaluator compares actual system output against these expectations.

GoldenTestCase is the core unit.  It supports:
- Retrieval evaluation (query → expected document IDs at each k)
- Generation evaluation (prompt → expected answer / expected metrics)
- Combined retrieval-augmented generation (RAG) evaluation
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


@dataclass
class GoldenTestCase:
    """A single ground-truth test case for evaluating an AI system.

    Parameters
    ----------
    query : str
        Input query or prompt sent to the system.
    expected_doc_ids : list[str]
        Document identifiers the system *should* retrieve for this query.
        Order matters only when a ranked metric (MRR, NDCG) is used.
    expected_answer : str | None
        Canonical answer text for generation-quality checks.  When None
        only retrieval metrics are computed.
    relevant_doc_ids : set[str] | None
        All relevant document IDs for this query, independent of ranking.
        Defaults to ``set(expected_doc_ids)`` when not provided.
    tags : list[str]
        Arbitrary labels (e.g. ``["hard", "multi-hop", "finance"]``) for
        sliced analysis.
    metadata : dict[str, Any]
        Extra context (source URL, domain, creation date, …).
    """

    query: str
    expected_doc_ids: list[str]
    expected_answer: str | None = None
    relevant_doc_ids: set[str] | None = None
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.relevant_doc_ids is None:
            self.relevant_doc_ids = set(self.expected_doc_ids)


# ---------------------------------------------------------------------------
# Sample golden dataset — a small retrieval + QA set about Python packaging.
# ---------------------------------------------------------------------------

SAMPLE_GOLDEN_SET: list[GoldenTestCase] = [
    GoldenTestCase(
        query="How do I create a virtual environment in Python?",
        expected_doc_ids=["doc-venv", "doc-pyvenv"],
        expected_answer=(
            "Use `python -m venv /path/to/venv` to create a virtual "
            "environment, then activate it with `source venv/bin/activate` "
            "(Linux/macOS) or `venv\\Scripts\\activate` (Windows)."
        ),
        tags=["python", "environments"],
    ),
    GoldenTestCase(
        query="What is the difference between requirements.txt and pyproject.toml?",
        expected_doc_ids=["doc-pyproject", "doc-requirements"],
        expected_answer=(
            "``requirements.txt`` lists pinned dependencies for pip, while "
            "``pyproject.toml`` is a PEP 621 standard that declares project "
            "metadata and dependencies in a structured format. Modern tools "
            "like setuptools, flit, and hatch all read ``pyproject.toml``."
        ),
        tags=["python", "packaging"],
    ),
    GoldenTestCase(
        query="How does pip resolve dependency conflicts?",
        expected_doc_ids=["doc-pip-resolver"],
        expected_answer=(
            "Pip uses a backtracking resolver (since pip 20.3) that "
            "collects all requirements, builds a dependency graph, and "
            "backtracks when it encounters conflicts. It prefers "
            "compatible releases and reports a resolution error if no "
            "valid combination exists."
        ),
        tags=["python", "packaging", "hard"],
    ),
    GoldenTestCase(
        query="What is a wheel file in Python packaging?",
        expected_doc_ids=["doc-wheels"],
        expected_answer=(
            "A wheel (``.whl``) is a built-package format that installs "
            "faster than source distributions because it skips the build "
            "step. It follows PEP 427 and contains pre-compiled code and "
            "metadata in a ZIP archive."
        ),
        tags=["python", "packaging"],
    ),
    GoldenTestCase(
        query="Explain the Python import system and sys.path.",
        expected_doc_ids=["doc-importlib", "doc-sys-path"],
        expected_answer=(
            "Python's import system searches ``sys.path`` (a list of "
            "directories) for modules. The path includes the script's "
            "directory, ``PYTHONPATH``, site-packages, and standard "
            "library paths. The ``importlib`` module provides the "
            "underlying implementation."
        ),
        tags=["python", "internals", "hard"],
    ),
    GoldenTestCase(
        query="What is an ASGI server and how does it differ from WSGI?",
        expected_doc_ids=["doc-asgi", "doc-wsgi"],
        expected_answer=(
            "ASGI (Asynchronous Server Gateway Interface) supports async "
            "handlers and WebSocket connections, while WSGI is synchronous "
            "only. ASGI has scope, receive, and send; WSGI has environ and "
            "start_response. Examples: uvicorn (ASGI) vs gunicorn (WSGI)."
        ),
        tags=["python", "web", "async"],
    ),
    GoldenTestCase(
        query="How do I use pytest fixtures for database testing?",
        expected_doc_ids=["doc-pytest-fixtures", "doc-pytest-db"],
        expected_answer=(
            "Define fixtures with ``@pytest.fixture``, use ``yield`` for "
            "setup/teardown, and set ``scope`` (function, class, module, "
            "session). For databases, use ``tmp_path`` for SQLite or "
            "``docker compose`` for Postgres in a session-scoped fixture."
        ),
        tags=["python", "testing", "pytest"],
    ),
    GoldenTestCase(
        query="What are Python dataclasses and when should I use them?",
        expected_doc_ids=["doc-dataclasses"],
        expected_answer=(
            "Dataclasses (``@dataclass``, Python 3.7+) auto-generate "
            "``__init__``, ``__repr__``, ``__eq__``, and ``__hash__`` "
            "from field annotations. Use them for data containers, "
            "configuration objects, and value objects. They reduce "
            "boilerplate compared to manual class definitions."
        ),
        tags=["python", "language-features"],
    ),
    GoldenTestCase(
        query="How does Python's GIL affect multi-threaded programs?",
        expected_doc_ids=["doc-gil", "doc-concurrency"],
        expected_answer=(
            "The Global Interpreter Lock (GIL) prevents multiple native "
            "threads from executing Python bytecode simultaneously. For "
            "CPU-bound work use ``multiprocessing``; for I/O-bound work "
            "threads work fine. Python 3.12+ has a per-interpreter GIL "
            "opt-in with ``--disable-gil`` builds."
        ),
        tags=["python", "concurrency", "internals", "hard"],
    ),
    GoldenTestCase(
        query="What is the purpose of __pycache__ and .pyc files?",
        expected_doc_ids=["doc-pycache"],
        expected_answer=(
            "``__pycache__`` stores bytecode-compiled ``.pyc`` files so "
            "Python skips re-parsing source on subsequent runs. The "
            "``.pyc`` file includes the magic number (Python version), "
            "timestamp, and marshalled code object. Use ``-B`` or "
            "``PYTHONDONTWRITEBYTECODE`` to disable generation."
        ),
        tags=["python", "internals"],
    ),
]


def load_golden_set(path: Path | str) -> list[GoldenTestCase]:
    """Load a golden set from a JSON file.

    The JSON file should contain a list of objects matching
    ``GoldenTestCase`` fields (minus ``relevant_doc_ids`` which is
    derived from ``expected_doc_ids`` when absent).
    """
    with Path(path).open() as f:
        data = json.load(f)
    return [GoldenTestCase(**item) for item in data]


def save_golden_set(cases: list[GoldenTestCase], path: Path | str) -> None:
    """Serialize a golden set to a JSON file."""
    with Path(path).open("w") as f:
        json.dump(
            [asdict(c) for c in cases],
            f,
            indent=2,
            default=str,
        )