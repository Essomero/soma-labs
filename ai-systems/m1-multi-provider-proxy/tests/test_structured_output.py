"""Tests for structured output models — schema validation and business rules."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.structured_output import (
    ClassificationResult,
    CodeReview,
    CodeReviewFinding,
    Confidence,
    QueryPlan,
    Sentiment,
    Severity,
    ToolCall,
    validate_or_errors,
)


# ===================================================================
# CodeReviewFinding — basic schema validation
# ===================================================================


class TestCodeReviewFindingSchema:
    def test_minimal_valid_finding(self) -> None:
        finding = CodeReviewFinding(
            finding_id="F001",
            file_path="src/main.py",
            line_start=10,
            severity="medium",
            category="correctness",
            title="Unused variable",
            description="Variable `x` is assigned but never used.",
        )
        assert finding.finding_id == "F001"
        assert finding.severity == Severity.MEDIUM
        assert finding.suggestion is None

    def test_full_finding(self) -> None:
        finding = CodeReviewFinding(
            finding_id="F002",
            file_path="src/auth.py",
            line_start=42,
            line_end=45,
            severity="high",
            category="security",
            title="SQL injection risk",
            description="User input is concatenated into SQL query.",
            suggestion="Use parameterised queries.",
            code_snippet="cursor.execute(f\"SELECT * FROM users WHERE id = {user_id}\")",
        )
        assert finding.suggestion == "Use parameterised queries."

    def test_empty_finding_id_raises(self) -> None:
        with pytest.raises(ValidationError, match="must not be empty"):
            CodeReviewFinding(
                finding_id="   ",
                file_path="f.py",
                line_start=1,
                severity="low",
                category="style",
                title="Formatting",
                description="Fix indentation.",
            )

    def test_empty_file_path_raises(self) -> None:
        with pytest.raises(ValidationError, match="must not be empty"):
            CodeReviewFinding(
                finding_id="F003",
                file_path="",
                line_start=1,
                severity="info",
                category="documentation",
                title="Missing docstring",
                description="Add a docstring.",
            )

    def test_invalid_category_raises(self) -> None:
        with pytest.raises(ValidationError, match="must be one of"):
            CodeReviewFinding(
                finding_id="F004",
                file_path="f.py",
                line_start=1,
                severity="low",
                category="invalid_cat",
                title="Test",
                description="Test description.",
            )


# ===================================================================
# CodeReviewFinding — business rules
# ===================================================================


class TestCodeReviewFindingBusinessRules:
    def test_critical_requires_suggestion(self) -> None:
        with pytest.raises(ValueError, match="must include a suggestion"):
            CodeReviewFinding(
                finding_id="F001",
                file_path="src/app.py",
                line_start=1,
                severity="critical",
                category="security",
                title="Remote code execution",
                description="Arbitrary code execution via eval.",
                suggestion=None,
            )

    def test_high_requires_suggestion(self) -> None:
        with pytest.raises(ValueError, match="must include a suggestion"):
            CodeReviewFinding(
                finding_id="F002",
                file_path="src/app.py",
                line_start=1,
                severity="high",
                category="security",
                title="Injection risk",
                description="SQL injection in query.",
                suggestion=None,
            )

    def test_low_with_line_end_equal_to_start_raises(self) -> None:
        with pytest.raises(ValueError, match="line_end"):
            CodeReviewFinding(
                finding_id="F003",
                file_path="src/app.py",
                line_start=5,
                line_end=5,
                severity="low",
                category="style",
                title="Minor formatting",
                description="Extra whitespace.",
            )

    def test_info_with_line_end_equal_to_start_raises(self) -> None:
        with pytest.raises(ValueError, match="line_end"):
            CodeReviewFinding(
                finding_id="F004",
                file_path="src/app.py",
                line_start=10,
                line_end=10,
                severity="info",
                category="documentation",
                title="Nitpick",
                description="Comment typo.",
            )

    def test_line_end_before_line_start_raises(self) -> None:
        with pytest.raises(ValueError, match="must be >= line_start"):
            CodeReviewFinding(
                finding_id="F005",
                file_path="src/app.py",
                line_start=20,
                line_end=10,
                severity="medium",
                category="correctness",
                title="Weird range",
                description="End before start.",
            )

    def test_critical_security_with_suggestion_ok(self) -> None:
        finding = CodeReviewFinding(
            finding_id="F006",
            file_path="src/app.py",
            line_start=1,
            severity="critical",
            category="security",
            title="RCE",
            description="Remote code execution.",
            suggestion="Sanitise input.",
        )
        assert finding.severity == Severity.CRITICAL

    def test_critical_style_raises(self) -> None:
        with pytest.raises(ValueError, match="cannot have category"):
            CodeReviewFinding(
                finding_id="F007",
                file_path="src/app.py",
                line_start=1,
                severity="critical",
                category="style",
                title="Bold naming",
                description="Critical severity but style category.",
                suggestion="Rename variable.",
            )

    def test_high_documentation_raises(self) -> None:
        with pytest.raises(ValueError, match="cannot have category"):
            CodeReviewFinding(
                finding_id="F008",
                file_path="src/app.py",
                line_start=1,
                severity="high",
                category="documentation",
                title="Docs issue",
                description="High severity doc issue.",
                suggestion="Update docs.",
            )

    def test_low_without_line_end_ok(self) -> None:
        finding = CodeReviewFinding(
            finding_id="F009",
            file_path="src/app.py",
            line_start=5,
            severity="low",
            category="style",
            title="Formatting",
            description="Minor whitespace issue.",
        )
        assert finding.severity == Severity.LOW


# ===================================================================
# CodeReview
# ===================================================================


class TestCodeReview:
    def test_valid_code_review(self) -> None:
        review = CodeReview(
            summary="Found 2 issues in the codebase.",
            findings=[
                CodeReviewFinding(
                    finding_id="F001",
                    file_path="src/main.py",
                    line_start=10,
                    severity="critical",
                    category="security",
                    title="RCE",
                    description="Remote code execution risk.",
                    suggestion="Sanitise input.",
                ),
                CodeReviewFinding(
                    finding_id="F002",
                    file_path="src/main.py",
                    line_start=25,
                    severity="low",
                    category="style",
                    title="Formatting",
                    description="Extra whitespace.",
                ),
            ],
            score=75,
        )
        assert len(review.findings) == 2
        assert review.score == 75

    def test_duplicate_finding_ids_raises(self) -> None:
        with pytest.raises(ValueError, match="must be unique"):
            CodeReview(
                summary="Review with dupes.",
                findings=[
                    CodeReviewFinding(
                        finding_id="F001",
                        file_path="src/main.py",
                        line_start=1,
                        severity="low",
                        category="style",
                        title="Issue 1",
                        description="First issue.",
                    ),
                    CodeReviewFinding(
                        finding_id="F001",
                        file_path="src/main.py",
                        line_start=2,
                        severity="low",
                        category="style",
                        title="Issue 2",
                        description="Second issue.",
                    ),
                ],
                score=50,
            )

    def test_empty_findings_raises(self) -> None:
        with pytest.raises(ValidationError, match="at least 1 item"):
            CodeReview(
                summary="Empty review.",
                findings=[],
                score=0,
            )

    def test_score_out_of_range_raises(self) -> None:
        with pytest.raises(ValidationError):
            CodeReview(
                summary="Bad score.",
                findings=[
                    CodeReviewFinding(
                        finding_id="F001",
                        file_path="f.py",
                        line_start=1,
                        severity="info",
                        category="documentation",
                        title="Nit",
                        description="Minor.",
                    ),
                ],
                score=150,
            )


# ===================================================================
# ClassificationResult
# ===================================================================


class TestClassificationResultSchema:
    def test_valid_classification(self) -> None:
        result = ClassificationResult(
            text_hash="a1b2c3d4e5f6a7b8",
            sentiment="positive",
            confidence="high",
            topics=["performance", "scalability"],
            contains_criticism=False,
            supporting_evidence=["The system performs well under load."],
        )
        assert result.sentiment == Sentiment.POSITIVE
        assert result.confidence == Confidence.HIGH
        assert len(result.topics) == 2

    def test_minimal_classification(self) -> None:
        result = ClassificationResult(
            text_hash="abcdef1234567890",
            sentiment="neutral",
            confidence="low",
            topics=["general"],
        )
        assert not result.supporting_evidence

    def test_invalid_hash_raises(self) -> None:
        with pytest.raises(ValidationError, match="hex string"):
            ClassificationResult(
                text_hash="not-a-hex-string!",
                sentiment="neutral",
                confidence="medium",
                topics=["general"],
            )

    def test_short_hash_raises(self) -> None:
        with pytest.raises(ValidationError, match="at least 8 characters"):
            ClassificationResult(
                text_hash="abc",
                sentiment="neutral",
                confidence="medium",
                topics=["general"],
            )

    def test_empty_topics_raises(self) -> None:
        with pytest.raises(ValidationError, match="at least 1 item"):
            ClassificationResult(
                text_hash="abcdef1234567890",
                sentiment="neutral",
                confidence="medium",
                topics=[],
            )

    def test_topics_all_empty_strings_raises(self) -> None:
        with pytest.raises(ValidationError, match="at least one non-empty"):
            ClassificationResult(
                text_hash="abcdef1234567890",
                sentiment="neutral",
                confidence="medium",
                topics=["", "  ", ""],
            )


class TestClassificationResultBusinessRules:
    def test_high_confidence_needs_evidence(self) -> None:
        with pytest.raises(ValueError, match="supporting_evidence"):
            ClassificationResult(
                text_hash="abcdef1234567890",
                sentiment="positive",
                confidence="high",
                topics=["performance"],
                supporting_evidence=[],
            )

    def test_high_confidence_negative_needs_criticism(self) -> None:
        with pytest.raises(ValueError, match="requires contains_criticism=True"):
            ClassificationResult(
                text_hash="abcdef1234567890",
                sentiment="negative",
                confidence="high",
                topics=["bugs"],
                supporting_evidence=["This code has several bugs."],
                contains_criticism=False,
            )

    def test_high_confidence_negative_with_criticism_ok(self) -> None:
        result = ClassificationResult(
            text_hash="abcdef1234567890",
            sentiment="negative",
            confidence="high",
            topics=["bugs", "regression"],
            supporting_evidence=["The latest commit introduced a regression."],
            contains_criticism=True,
        )
        assert result.sentiment == Sentiment.NEGATIVE

    def test_low_confidence_no_evidence_ok(self) -> None:
        result = ClassificationResult(
            text_hash="abcdef1234567890",
            sentiment="negative",
            confidence="low",
            topics=["general"],
        )
        assert len(result.supporting_evidence) == 0

    def test_medium_confidence_no_evidence_ok(self) -> None:
        result = ClassificationResult(
            text_hash="abcdef1234567890",
            sentiment="neutral",
            confidence="medium",
            topics=["analysis"],
        )
        assert len(result.supporting_evidence) == 0


# ===================================================================
# QueryPlan
# ===================================================================


class TestQueryPlan:
    def test_valid_single_step(self) -> None:
        plan = QueryPlan(
            query="What is the weather in London?",
            steps=[ToolCall(tool_name="get_weather", arguments={"city": "London"})],
        )
        assert len(plan.steps) == 1
        assert not plan.parallel

    def test_valid_parallel_plan(self) -> None:
        plan = QueryPlan(
            query="Compare prices of iPhone and Samsung Galaxy",
            steps=[
                ToolCall(tool_name="search_prices", arguments={"product": "iPhone"}),
                ToolCall(tool_name="search_prices", arguments={"product": "Samsung Galaxy"}),
            ],
            parallel=True,
            reasoning="Both searches are independent.",
        )
        assert plan.parallel

    def test_empty_steps_raises(self) -> None:
        with pytest.raises(ValidationError, match="at least 1 item"):
            QueryPlan(
                query="Test",
                steps=[],
            )

    def test_parallel_with_depends_on_raises(self) -> None:
        with pytest.raises(ValueError, match="cannot have dependencies"):
            QueryPlan(
                query="Test",
                steps=[
                    ToolCall(tool_name="step_a", arguments={"depends_on": ["step_b"]}),
                    ToolCall(tool_name="step_b", arguments={}),
                ],
                parallel=True,
            )

    def test_sequential_with_depends_on_ok(self) -> None:
        plan = QueryPlan(
            query="Test sequential",
            steps=[
                ToolCall(tool_name="search", arguments={"depends_on": []}),
                ToolCall(tool_name="analyze", arguments={"depends_on": ["search"]}),
            ],
            parallel=False,
        )
        assert len(plan.steps) == 2

    def test_reasoning_optional(self) -> None:
        plan = QueryPlan(
            query="Test",
            steps=[ToolCall(tool_name="search", arguments={})],
        )
        assert plan.reasoning is None


# ===================================================================
# validate_or_errors utility
# ===================================================================


class TestValidateOrErrors:
    def test_valid_data_returns_model(self) -> None:
        result = validate_or_errors(
            ClassificationResult,
            {
                "text_hash": "abcdef1234567890",
                "sentiment": "positive",
                "confidence": "low",
                "topics": ["general"],
            },
        )
        assert isinstance(result, ClassificationResult)

    def test_invalid_data_returns_errors(self) -> None:
        result = validate_or_errors(
            ClassificationResult,
            {
                "text_hash": "abcdef1234567890",
                "sentiment": "positive",
                "confidence": "high",
                "topics": ["general"],
                "supporting_evidence": [],  # high confidence needs evidence
            },
        )
        assert isinstance(result, list)
        assert len(result) > 0
        assert "error" in result[0]

    def test_multiple_validation_errors(self) -> None:
        result = validate_or_errors(
            CodeReviewFinding,
            {
                "finding_id": "",
                "file_path": "",
                "line_start": 0,
                "severity": "invalid",
                "category": "bad",
                "title": "",
                "description": "",
            },
        )
        assert isinstance(result, list)
        assert len(result) >= 3  # multiple field errors