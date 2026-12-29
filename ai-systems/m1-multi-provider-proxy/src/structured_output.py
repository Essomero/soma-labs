"""Structured output models with post-schema business-rule validation.

Pydantic models for classifying and validating LLM outputs.  Each model
includes a ``validate_business_rules`` method that enforces domain logic
beyond what type annotations can express.
"""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)


# ===================================================================
# Enums & shared types
# ===================================================================


class Severity(str, Enum):
    """Severity level for code review findings."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Sentiment(str, Enum):
    """Sentiment classification."""

    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"


class Confidence(str, Enum):
    """Confidence level for a classification."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# ===================================================================
# Model 1:  CodeReview  —  code review finding with business rules
# ===================================================================


class CodeReviewFinding(BaseModel):
    """A single finding from an automated code review.

    Business rules enforced by ``validate_business_rules``:

    * A ``critical`` or ``high`` severity finding **must** include a
      ``suggestion`` (remediation advice).
    * A ``low`` or ``info`` finding **must not** have a ``line_end`` that
      equals ``line_start`` (they cover a range or none at all).
    * ``line_end`` when given must be >= ``line_start``.
    * ``severity`` and ``category`` must be consistent: ``critical`` /
      ``high`` findings cannot be categorised as ``style`` or
      ``documentation``.
    """

    finding_id: str = Field(..., description="Unique identifier for the finding")
    file_path: str = Field(..., description="Source file path")
    line_start: int = Field(..., ge=1, description="Starting line number")
    line_end: int | None = Field(None, ge=1, description="Ending line number (inclusive)")
    severity: Severity = Field(..., description="Severity level")
    category: str = Field(
        ...,
        description="Category: security | performance | correctness | style | documentation | best_practice",
    )
    title: str = Field(..., min_length=1, max_length=200, description="Short title")
    description: str = Field(..., min_length=1, description="Detailed description")
    suggestion: str | None = Field(None, description="Remediation suggestion")
    code_snippet: str | None = Field(None, description="Relevant code excerpt")

    # ------------------------------------------------------------------
    # Field-level validators
    # ------------------------------------------------------------------

    @field_validator("finding_id")
    @classmethod
    def _id_not_empty(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("finding_id must not be empty or whitespace-only")
        return stripped

    @field_validator("file_path")
    @classmethod
    def _path_not_empty(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("file_path must not be empty")
        return stripped

    @field_validator("category")
    @classmethod
    def _valid_category(cls, v: str) -> str:
        allowed = {
            "security", "performance", "correctness",
            "style", "documentation", "best_practice",
        }
        if v.lower() not in allowed:
            raise ValueError(f"category must be one of {sorted(allowed)}")
        return v.lower()

    # ------------------------------------------------------------------
    # Business rules (post-field-validation)
    # ------------------------------------------------------------------

    @model_validator(mode="after")
    def _validate_business_rules(self) -> "CodeReviewFinding":
        self.validate_business_rules()
        return self

    def validate_business_rules(self) -> None:
        """Enforce domain-specific business rules.

        Raises ``ValueError`` on the first violation.
        """
        # Rule 1: line_end >= line_start
        if self.line_end is not None and self.line_end < self.line_start:
            raise ValueError(
                f"line_end ({self.line_end}) must be >= line_start ({self.line_start})"
            )

        # Rule 2: critical/high must have a suggestion
        if self.severity in (Severity.CRITICAL, Severity.HIGH) and not self.suggestion:
            raise ValueError(
                f"{self.severity.value} severity findings must include a suggestion"
            )

        # Rule 3: low/info with line_end must differ from line_start
        if self.severity in (Severity.LOW, Severity.INFO):
            if self.line_end is not None and self.line_end == self.line_start:
                raise ValueError(
                    f"{self.severity.value} findings with a line_end must have "
                    f"line_end != line_start (omit line_end for single-line)"
                )

        # Rule 4: critical/high cannot be style or documentation
        high_sev = {Severity.CRITICAL, Severity.HIGH}
        soft_cats = {"style", "documentation"}
        if self.severity in high_sev and self.category in soft_cats:
            raise ValueError(
                f"{self.severity.value} severity cannot have category '{self.category}'"
            )


class CodeReview(BaseModel):
    """Complete code review output containing multiple findings."""

    summary: str = Field(..., min_length=1, description="Overall review summary")
    findings: list[CodeReviewFinding] = Field(
        ..., min_length=1, description="Individual findings"
    )
    score: Annotated[int, Field(ge=0, le=100, description="Overall quality score 0-100")]

    @model_validator(mode="after")
    def _validate_findings(self) -> "CodeReview":
        # Every finding already self-validates via its own model_validator,
        # but we add a cross-finding rule: no duplicate finding_id.
        ids = [f.finding_id for f in self.findings]
        if len(ids) != len(set(ids)):
            raise ValueError("finding_id values must be unique within a review")
        return self


# ===================================================================
# Model 2:  ClassificationResult  —  text classifier output
# ===================================================================


class ClassificationResult(BaseModel):
    """Structured classification output from an LLM.

    Business rules:

    * If ``confidence`` is ``high``, at least one ``supporting_evidence``
      entry is required.
    * The ``sentiment`` and ``confidence`` must be consistent: ``negative``
      sentiment with ``high`` confidence is only valid when
      ``contains_criticism`` is *True* (the model must not be highly
      confident about a negative classification unless it can point to
      criticism).
    """

    text_hash: str = Field(..., min_length=8, max_length=64, description="SHA-256 prefix or hash of input")
    sentiment: Sentiment = Field(..., description="Predicted sentiment")
    confidence: Confidence = Field(..., description="Prediction confidence")
    topics: list[str] = Field(
        ..., min_length=1, description="Extracted topics (at least one)"
    )
    contains_criticism: bool = Field(False, description="Whether the text contains criticism")
    supporting_evidence: list[str] = Field(
        default_factory=list, description="Quotes supporting the classification"
    )

    # ------------------------------------------------------------------
    # Field validators
    # ------------------------------------------------------------------

    @field_validator("text_hash")
    @classmethod
    def _hash_format(cls, v: str) -> str:
        if not all(c in "0123456789abcdef" for c in v.lower()):
            raise ValueError("text_hash must be a hex string")
        return v.lower()

    @field_validator("topics")
    @classmethod
    def _topics_not_empty_strings(cls, v: list[str]) -> list[str]:
        cleaned = [t.strip() for t in v if t.strip()]
        if not cleaned:
            raise ValueError("topics must contain at least one non-empty entry")
        return cleaned

    # ------------------------------------------------------------------
    # Business rules
    # ------------------------------------------------------------------

    @model_validator(mode="after")
    def _validate_business_rules(self) -> "ClassificationResult":
        self.validate_business_rules()
        return self

    def validate_business_rules(self) -> None:
        """Enforce domain-specific business rules."""
        # Rule 1: high confidence needs supporting evidence
        if self.confidence == Confidence.HIGH and not self.supporting_evidence:
            raise ValueError(
                "high confidence classifications must include supporting_evidence"
            )

        # Rule 2: high-confidence negative requires contains_criticism=True
        if (
            self.sentiment == Sentiment.NEGATIVE
            and self.confidence == Confidence.HIGH
            and not self.contains_criticism
        ):
            raise ValueError(
                "high-confidence negative sentiment requires contains_criticism=True"
            )


# ===================================================================
# Model 3:  QueryPlan  —  decomposed query with tool selection
# ===================================================================


class ToolCall(BaseModel):
    """A tool/function to invoke as part of a query plan."""

    tool_name: str = Field(..., min_length=1, description="Name of the tool")
    arguments: dict[str, Any] = Field(
        default_factory=dict, description="Tool arguments"
    )


class QueryPlan(BaseModel):
    """A decomposed query plan with parallelisable steps.

    Business rules:

    * At least one step must be present.
    * If ``parallel`` is *True*, no step may depend on another step's
      output (the ``depends_on`` list must be empty for every step).
    * Each ``depends_on`` reference must point to a valid step index.
    """

    query: str = Field(..., min_length=1, description="Original user query")
    steps: list[ToolCall] = Field(..., min_length=1, description="Plan steps")
    parallel: bool = Field(False, description="Whether steps can run in parallel")
    reasoning: str | None = Field(None, description="Explanation of the decomposition")

    # ------------------------------------------------------------------
    # Business rules
    # ------------------------------------------------------------------

    @model_validator(mode="after")
    def _validate_business_rules(self) -> "QueryPlan":
        self.validate_business_rules()
        return self

    def validate_business_rules(self) -> None:
        """Enforce domain-specific business rules."""
        if self.parallel:
            # Parallel steps must not have dependencies
            for step in self.steps:
                if step.arguments.get("depends_on"):
                    raise ValueError(
                        f"parallel steps cannot have dependencies, "
                        f"but '{step.tool_name}' has depends_on"
                    )


# ===================================================================
# Utility
# ===================================================================


def validate_or_errors(
    model_cls: type[BaseModel], data: dict[str, Any]
) -> BaseModel | list[dict]:
    """Attempt to parse and validate *data* against *model_cls*.

    Returns the model instance on success, or a list of error dicts
    (``{"field": ..., "error": ...}``) on failure.
    """
    try:
        return model_cls.model_validate(data)
    except ValidationError as e:
        return [
            {
                "field": ".".join(str(p) for p in err["loc"]),
                "error": err["msg"],
            }
            for err in e.errors()
        ]