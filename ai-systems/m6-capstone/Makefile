.PHONY: install test test-integration test-red-team ci clean lint

# ── Install ──────────────────────────────────────────────────────────

install:
	uv sync --extra test

# ── Test targets ─────────────────────────────────────────────────────

test:
	uv run pytest tests/ -v --tb=short $(ARGS)

test-integration:
	uv run pytest tests/test_integration.py -v --tb=short $(ARGS)

test-red-team:
	uv run pytest tests/test_red_team.py -v --tb=short $(ARGS)

# ── CI target (runs all tests, exits non-zero on failure) ────────────

ci: install
	uv run pytest tests/ -v --tb=short --junitxml=report.xml
	@echo ""
	@echo "╔══════════════════════════════════════════╗"
	@echo "║  All CI checks passed.                   ║"
	@echo "╚══════════════════════════════════════════╝"

# ── Lint ─────────────────────────────────────────────────────────────

lint:
	uv run ruff check src/ tests/
	uv run ruff format --check src/ tests/
	uv run mypy src/ --ignore-missing-imports

# ── Clean ────────────────────────────────────────────────────────────

clean:
	rm -rf .pytest_cache __pycache__ */__pycache__ .ruff_cache report.xml
	find . -name '*.pyc' -delete