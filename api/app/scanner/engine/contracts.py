"""Frozen scanner engine contracts. Reuses scanner.requirements/results types; owned models are frozen. Change only with orchestrator approval."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.scanner.requirements import (
    Concept,
    Constraint,
    Expectation,
    Requirement,
    RequirementExtraction,
    RequirementFamily,
    RequirementImportance,
    RequirementLeaf,
)
from app.scanner.results import Evidence, EvidenceStatus, SemanticAnalysis

CorpusOrigin = Literal["library", "document"]


class SentenceUnit(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str = Field(min_length=1)
    start: int = Field(ge=0)
    end: int
    section_heading: str | None = None
    section_hint: str | None = None

    @model_validator(mode="after")
    def validate_range(self) -> SentenceUnit:
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


class ConceptSpan(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str = Field(min_length=1, max_length=300)
    start: int = Field(ge=0)
    end: int
    confidence: float = Field(ge=0, le=1)
    esco_id: str | None = None
    esco_label: str | None = None

    @model_validator(mode="after")
    def validate_range(self) -> ConceptSpan:
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


class ConstraintSpan(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: Literal[
        "minimum_years",
        "experience_duration",
        "degree",
        "certification",
        "language",
        "work_authorization",
        "geographic",
        "numeric",
    ]
    text: str = Field(min_length=1)
    start: int = Field(ge=0)
    end: int
    parsed: Constraint | None = None

    @model_validator(mode="after")
    def validate_range(self) -> ConstraintSpan:
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


class ObligationClassification(BaseModel):
    model_config = ConfigDict(frozen=True)

    sentence: SentenceUnit
    candidate_facing: bool
    confidence: float = Field(ge=0, le=1)
    importance: RequirementImportance
    family: RequirementFamily
    concept_spans: list[ConceptSpan] = Field(default_factory=list, max_length=50)
    constraint_spans: list[ConstraintSpan] = Field(default_factory=list, max_length=20)
    relation_hint: Literal["all", "any", "examples"] | None = None


class StructuredFact(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str = Field(min_length=1, max_length=100)
    value: str = Field(max_length=2000)


class EvidenceClaim(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1, max_length=120)
    source_id: str = Field(min_length=1, max_length=120)
    corpus: CorpusOrigin = "library"
    statement: str = Field(min_length=1, max_length=2000)
    excerpt: str = Field(min_length=1, max_length=2000)
    excerpt_start: int = Field(ge=0)
    excerpt_end: int
    entry_id: str | None = None
    row_index: int | None = None
    field_path: str = Field(min_length=1, max_length=200)
    section_hint: str | None = None

    @model_validator(mode="after")
    def validate_excerpt_range(self) -> EvidenceClaim:
        if self.excerpt_end <= self.excerpt_start:
            raise ValueError("excerpt_end must be greater than excerpt_start")
        return self


class EvidenceSourceInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str = Field(min_length=1, max_length=120)
    kind: str = Field(min_length=1, max_length=32)
    entry_id: str | None = None
    row_index: int | None = None
    field_path: str = Field(min_length=1, max_length=200)
    narrative_hash: str = Field(min_length=8)
    identity: dict[str, str] = Field(default_factory=dict, max_length=20)
    facts: list[StructuredFact] = Field(default_factory=list, max_length=100)


class CandidateEvidenceIndex(BaseModel):
    model_config = ConfigDict(frozen=True)

    library_hash: str = Field(min_length=8)
    sources: list[EvidenceSourceInfo] = Field(default_factory=list, max_length=500)
    claims: list[EvidenceClaim] = Field(default_factory=list, max_length=5000)

    @model_validator(mode="after")
    def validate_unique_claim_ids(self) -> CandidateEvidenceIndex:
        seen: set[str] = set()
        for claim in self.claims:
            if claim.id in seen:
                raise ValueError(f"duplicate claim id: {claim.id}")
            seen.add(claim.id)
        return self

    @model_validator(mode="after")
    def validate_unique_source_ids(self) -> CandidateEvidenceIndex:
        seen: set[str] = set()
        for source in self.sources:
            if source.source_id in seen:
                raise ValueError(f"duplicate source id: {source.source_id}")
            seen.add(source.source_id)
        return self

    @model_validator(mode="after")
    def validate_claim_sources(self) -> CandidateEvidenceIndex:
        source_ids = {source.source_id for source in self.sources}
        for claim in self.claims:
            if claim.source_id not in source_ids:
                raise ValueError(
                    f"claim {claim.id} references unknown source_id {claim.source_id}"
                )
        return self


class RetrievalHit(BaseModel):
    model_config = ConfigDict(frozen=True)

    claim_id: str
    score: float = Field(ge=0)
    rank: int = Field(ge=1)


class SkillResolution(BaseModel):
    model_config = ConfigDict(frozen=True)

    phrase: str = Field(min_length=1)
    esco_id: str | None = None
    esco_label: str | None = None
    confidence: float = Field(ge=0, le=1)
    matched_alias: str | None = None


class AdjudicationVerdict(BaseModel):
    model_config = ConfigDict(frozen=True)

    claim_id: str | None = None
    status: EvidenceStatus
    quote: str = ""
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(max_length=200)

    @field_validator("quote", mode="before")
    @classmethod
    def strip_quote(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @model_validator(mode="after")
    def validate_quote_for_status(self) -> AdjudicationVerdict:
        if self.status in {
            EvidenceStatus.SUPPORTED,
            EvidenceStatus.PARTIAL,
            EvidenceStatus.CONFLICTING,
        } and not self.quote:
            raise ValueError(f"quote is required when status is {self.status.value}")
        return self


class LeafAdjudication(BaseModel):
    model_config = ConfigDict(frozen=True)

    leaf_id: str = Field(min_length=1)
    hypothesis: str = Field(min_length=1)
    corpus: CorpusOrigin
    verdicts: list[AdjudicationVerdict] = Field(default_factory=list, max_length=10)
    status: EvidenceStatus
    reason: str = Field(max_length=200)


class ModelDescriptor(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    revision: str = Field(min_length=7)
    kind: Literal["classifier", "embedding", "nli", "llm"]
    size_params_m: float | None = Field(default=None, ge=0)


@runtime_checkable
class ObligationClassifier(Protocol):
    def classify(self, sentences: Sequence[SentenceUnit]) -> list[ObligationClassification]:
        ...


@runtime_checkable
class EmbeddingFunction(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        ...


@runtime_checkable
class SkillPivot(Protocol):
    def resolve(self, phrase: str) -> SkillResolution:
        ...


@runtime_checkable
class EvidenceRetriever(Protocol):
    def retrieve(
        self, query: str, index: CandidateEvidenceIndex, *, top_k: int = 3
    ) -> list[RetrievalHit]:
        ...


@runtime_checkable
class Adjudicator(Protocol):
    def adjudge(
        self,
        hypothesis: str,
        claims: Sequence[EvidenceClaim],
        *,
        index: CandidateEvidenceIndex,
    ) -> list[AdjudicationVerdict]:
        ...


__all__ = [
    "AdjudicationVerdict",
    "Adjudicator",
    "CandidateEvidenceIndex",
    "Concept",
    "ConceptSpan",
    "Constraint",
    "ConstraintSpan",
    "CorpusOrigin",
    "EmbeddingFunction",
    "Evidence",
    "EvidenceClaim",
    "EvidenceRetriever",
    "EvidenceSourceInfo",
    "EvidenceStatus",
    "Expectation",
    "LeafAdjudication",
    "ModelDescriptor",
    "ObligationClassification",
    "ObligationClassifier",
    "Requirement",
    "RequirementExtraction",
    "RequirementFamily",
    "RequirementImportance",
    "RequirementLeaf",
    "RetrievalHit",
    "SemanticAnalysis",
    "SentenceUnit",
    "SkillPivot",
    "SkillResolution",
    "StructuredFact",
]
