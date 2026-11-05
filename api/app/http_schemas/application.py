"""Application tracker HTTP and relevance result schemas."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.safe_url import normalize_http_url
from app.scanner.results import ScanResult, SemanticScoreSummary


class ExtractedKeyword(BaseModel):
    text: str
    normalized: str
    weight: float


class MatchEvidence(BaseModel):
    keyword: str
    section_type: str
    library_entry_id: str | None = None
    source_row_id: str | None = None
    field_path: str
    snippet: str


class RelevanceResult(BaseModel):
    score: int
    matched_weight: float
    total_weight: float
    matched_keywords: list[str] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)
    evidence: list[MatchEvidence] = Field(default_factory=list)
    algorithm_version: str


RequirementType = Literal[
    "hard_skill",
    "responsibility",
    "quantitative",
    "education",
    "certification",
    "language",
    "project",
    "research",
    "other",
]

RequirementImportance = Literal["required", "preferred", "unknown"]


class JobRequirement(BaseModel):
    """One atomic, explainable requirement extracted from a job description."""

    id: str
    text: str
    normalized: str
    canonical: str | None = None
    type: RequirementType
    required: bool
    weight: float
    constraint: dict | None = None
    # Additive provenance and semantic fields. The legacy required/weight and
    # singular constraint fields remain because the matcher and old persisted
    # relevance JSON still consume them.
    importance: RequirementImportance | None = None
    concepts: list[str] = Field(default_factory=list)
    constraints: list[dict[str, object]] = Field(default_factory=list)
    source_start: int | None = None
    source_end: int | None = None
    confidence: float = 0.0
    extractor: str = "unknown"
    extractor_version: str = "unknown"

    @model_validator(mode="after")
    def synchronize_compatibility_fields(self) -> "JobRequirement":
        """Keep the old matcher fields consistent with the new contract."""
        if self.importance is None:
            self.importance = "required" if self.required else "preferred"
        self.required = self.importance == "required"
        if self.constraint is None and self.constraints:
            self.constraint = self.constraints[0]
        elif self.constraint is not None and not self.constraints:
            self.constraints = [self.constraint]
        return self


class RequirementEvidence(BaseModel):
    """The strongest CV field supporting one job requirement."""

    section_type: str
    library_entry_id: str | None = None
    source_row_id: str | None = None
    field_path: str
    snippet: str
    method: Literal["taxonomy", "constraint", "fts5", "fuzzy"]
    score: float


class RequirementMatch(BaseModel):
    requirement: JobRequirement
    covered: bool
    score: float
    matched_by: list[str] = Field(default_factory=list)
    best_evidence: RequirementEvidence | None = None
    # Feedback from a local tailoring agent is attached to the requirement
    # match so the UI can show it alongside the deterministic analysis.
    tailoring_feedback: list[str] = Field(default_factory=list)


class AIRelevanceEvidence(BaseModel):
    """A location in the submitted candidate supporting an AI assessment."""

    model_config = ConfigDict(extra="forbid")

    section_id: str = Field(min_length=1, max_length=128)
    entry_id: str | None = Field(default=None, min_length=1, max_length=128)
    field_path: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^(?:\*|[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)$",
    )
    excerpt: str = Field(min_length=1, max_length=2_000)

    @field_validator("excerpt")
    @classmethod
    def trim_excerpt(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("AI relevance evidence excerpt must not be blank")
        return value


class AIRequirementAssessment(BaseModel):
    """One model-assigned requirement score.

    The model supplies the semantic judgment and citations. The server does
    the weighted aggregation after validating requirement IDs and locations.
    """

    model_config = ConfigDict(extra="forbid")

    requirement_id: str = Field(min_length=1, max_length=128)
    coverage: Literal["absent", "weak", "partial", "strong", "excellent"]
    score: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[AIRelevanceEvidence] = Field(default_factory=list, max_length=10)
    rationale: str = Field(min_length=1, max_length=2_000)

    @field_validator("rationale")
    @classmethod
    def trim_rationale(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("AI relevance rationale must not be blank")
        return value


class AIRelevanceAssessment(BaseModel):
    """Untrusted, per-requirement assessment returned by the local agent."""

    model_config = ConfigDict(extra="forbid")

    rubric_version: Literal["ai-relevance-v1"]
    requirements: list[AIRequirementAssessment] = Field(min_length=1, max_length=100)
    evaluation_mode: Literal["independent_pass", "same_agent_pass"] = "same_agent_pass"
    evaluator: str | None = Field(default=None, max_length=128)
    claimed_score: int | None = Field(default=None, ge=0, le=100)


class AIRequirementMatch(BaseModel):
    """Validated AI assessment attached to one persisted requirement."""

    requirement_id: str
    coverage: Literal["absent", "weak", "partial", "strong", "excellent"]
    score: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[AIRelevanceEvidence] = Field(default_factory=list)
    rationale: str


class AIRelevanceResult(BaseModel):
    """Server-calculated aggregate of the model's per-requirement scores."""

    status: Literal["evaluated"] = "evaluated"
    score: int = Field(ge=0, le=100)
    required_score: int | None = Field(default=None, ge=0, le=100)
    preferred_score: int | None = Field(default=None, ge=0, le=100)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    requirements: list[AIRequirementMatch] = Field(default_factory=list)
    rubric_version: str
    evaluation_mode: Literal["independent_pass", "same_agent_pass"]
    evaluator: str | None = None


class RequirementRelevanceResult(BaseModel):
    """Weighted requirement coverage for a generated or manually edited CV."""

    status: Literal["not_evaluated", "evaluated"]
    score: int | None
    # Added after requirement-v1. Optional keeps old persisted results readable.
    coverage_score: int | None = None
    required_score: int | None = None
    preferred_score: int | None = None
    matched_weight: float = 0.0
    total_weight: float = 0.0
    covered_requirements: int = 0
    total_requirements: int = 0
    requirements: list[RequirementMatch] = Field(default_factory=list)
    algorithm_version: str
    # Optional so historic deterministic snapshots remain readable. When a
    # tailoring agent supplies an assessment, the server stores its validated
    # result alongside the deterministic matcher output.
    ai_relevance: AIRelevanceResult | None = None


class ApplicationStatus(str, Enum):
    DRAFT = "draft"
    APPLIED = "applied"
    RESPONDED = "responded"
    INTERVIEW = "interview"
    OFFER = "offer"
    HIRED = "hired"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


class ApplicationStatusHistoryResponse(BaseModel):
    """A persisted application status transition."""

    model_config = {"from_attributes": True}

    id: str
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus
    changed_at: datetime


class CVQualityIssue(BaseModel):
    """A deterministic, actionable CV quality finding."""

    code: Literal["missing_name", "missing_contact", "empty_section", "invalid_link", "page_overflow"]
    severity: Literal["warning", "error"]
    message: str
    section_type: str | None = None
    field_path: str | None = None


class CVQualityResult(BaseModel):
    """Persisted quality summary for the linked generated CV."""

    status: Literal["pass", "warning", "error"] = "pass"
    page_count: int | None = None
    issues: list[CVQualityIssue] = Field(default_factory=list)


class ApplicationCreate(BaseModel):
    company: str = Field(max_length=255)
    role: str = Field(max_length=255)
    job_description: str = Field(max_length=100_000)
    job_url: str | None = Field(default=None, max_length=2048)
    notes: str | None = Field(default=None, max_length=20_000)
    next_follow_up_at: date | None = None

    @field_validator("company", "role", "job_description")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("job_url")
    @classmethod
    def validate_job_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = normalize_http_url(value)
        if not normalized:
            raise ValueError("job_url must be an HTTP(S) URL")
        return normalized


class ApplicationUpdate(BaseModel):
    cv_id: str | None = Field(default=None, max_length=36)
    company: str | None = Field(default=None, max_length=255)
    role: str | None = Field(default=None, max_length=255)
    job_description: str | None = Field(default=None, max_length=100_000)
    job_url: str | None = Field(default=None, max_length=2048)
    notes: str | None = Field(default=None, max_length=20_000)
    next_follow_up_at: date | None = None
    status: ApplicationStatus | None = None
    applied_at: datetime | None = None

    @field_validator("company", "role", "job_description")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value

    @field_validator("job_url")
    @classmethod
    def validate_job_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = normalize_http_url(value)
        if not normalized:
            raise ValueError("job_url must be an HTTP(S) URL")
        return normalized


class ApplicationResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: str
    user_id: str
    cv_id: str | None
    company: str
    role: str
    job_url: str | None
    job_description: str
    notes: str | None
    status: ApplicationStatus
    applied_at: datetime | None
    next_follow_up_at: date | None
    status_history: list[ApplicationStatusHistoryResponse] = Field(default_factory=list)
    extracted_keywords: list[dict]
    scanner_result: ScanResult | None = None
    scanner_status: Literal["current", "stale", "not_scanned", "needs_rescan"] = "not_scanned"
    relevance: RequirementRelevanceResult | RelevanceResult | dict
    quality: CVQualityResult | dict
    algorithm_version: str
    created_at: datetime
    updated_at: datetime


class ApplicationListItem(BaseModel):
    model_config = {"from_attributes": True}

    id: str
    cv_id: str | None
    company: str
    role: str
    job_url: str | None
    job_description: str
    notes: str | None
    status: ApplicationStatus
    applied_at: datetime | None
    next_follow_up_at: date | None
    extracted_keywords: list[dict]
    algorithm_version: str
    scanner_summary: SemanticScoreSummary | None = None
    scanner_status: Literal["current", "stale", "not_scanned", "needs_rescan"] = "not_scanned"
    relevance: RequirementRelevanceResult | RelevanceResult | dict
    quality: CVQualityResult | dict
    created_at: datetime
    updated_at: datetime


__all__ = [
    "ApplicationCreate",
    "ApplicationListItem",
    "ApplicationResponse",
    "ApplicationStatusHistoryResponse",
    "ApplicationStatus",
    "ApplicationUpdate",
    "AIRelevanceAssessment",
    "AIRelevanceEvidence",
    "AIRelevanceResult",
    "AIRequirementAssessment",
    "AIRequirementMatch",
    "CVQualityIssue",
    "CVQualityResult",
    "ExtractedKeyword",
    "JobRequirement",
    "MatchEvidence",
    "RequirementEvidence",
    "RequirementImportance",
    "RequirementMatch",
    "RequirementRelevanceResult",
    "RequirementType",
    "RelevanceResult",
]
