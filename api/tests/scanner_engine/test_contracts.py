import pytest
from pydantic import ValidationError

from app.scanner.requirements import (
    MinimumYearsConstraint,
    RequirementFamily,
    RequirementImportance,
)
from app.scanner.results import EvidenceStatus
from app.scanner.engine import contracts
from app.scanner.engine.contracts import (
    AdjudicationVerdict,
    CandidateEvidenceIndex,
    ConceptSpan,
    ConstraintSpan,
    EvidenceClaim,
    EvidenceSourceInfo,
    ObligationClassification,
    SentenceUnit,
)


def _sentence(text: str = "Experience with Python", start: int = 0) -> SentenceUnit:
    return SentenceUnit(text=text, start=start, end=start + len(text))


def _source(source_id: str = "src-1") -> EvidenceSourceInfo:
    return EvidenceSourceInfo(
        source_id=source_id,
        kind="experience",
        field_path="experience[0].description",
        narrative_hash="a" * 16,
    )


def _claim(
    claim_id: str = "claim-1",
    source_id: str = "src-1",
    excerpt: str = "Built services in Python",
    excerpt_start: int = 0,
) -> EvidenceClaim:
    return EvidenceClaim(
        id=claim_id,
        source_id=source_id,
        statement="Candidate built Python services",
        excerpt=excerpt,
        excerpt_start=excerpt_start,
        excerpt_end=excerpt_start + len(excerpt),
        field_path="experience[0].description",
    )


def test_sentence_unit_requires_end_after_start() -> None:
    with pytest.raises(ValidationError, match="end must be greater than start"):
        SentenceUnit(text="Python", start=5, end=5)

    with pytest.raises(ValidationError, match="end must be greater than start"):
        SentenceUnit(text="Python", start=5, end=4)


def test_verdict_requires_quote_for_positive_statuses() -> None:
    for status in (
        EvidenceStatus.SUPPORTED,
        EvidenceStatus.PARTIAL,
        EvidenceStatus.CONFLICTING,
    ):
        with pytest.raises(ValidationError):
            AdjudicationVerdict(status=status, quote="", confidence=0.9, reason="test")
        with pytest.raises(ValidationError):
            AdjudicationVerdict(status=status, quote="   ", confidence=0.9, reason="test")

    for status in (EvidenceStatus.NOT_EVIDENCED, EvidenceStatus.UNVERIFIABLE):
        verdict = AdjudicationVerdict(status=status, quote="", confidence=0.9, reason="test")
        assert verdict.quote == ""


def test_evidence_index_rejects_duplicate_claim_ids() -> None:
    with pytest.raises(ValidationError, match="duplicate claim id: claim-dup"):
        CandidateEvidenceIndex(
            library_hash="a" * 16,
            sources=[_source()],
            claims=[_claim("claim-dup"), _claim("claim-dup")],
        )


def test_evidence_index_rejects_duplicate_source_ids() -> None:
    with pytest.raises(ValidationError, match="duplicate source id: src-dup"):
        CandidateEvidenceIndex(
            library_hash="a" * 16,
            sources=[_source("src-dup"), _source("src-dup")],
            claims=[],
        )


def test_evidence_index_rejects_orphan_claim_source() -> None:
    with pytest.raises(ValidationError, match="claim-orphan"):
        CandidateEvidenceIndex(
            library_hash="a" * 16,
            sources=[_source("src-1")],
            claims=[_claim("claim-orphan", source_id="missing-source")],
        )


def test_obligation_classification_defaults() -> None:
    classification = ObligationClassification(
        sentence=_sentence(),
        candidate_facing=True,
        confidence=0.8,
        importance=RequirementImportance.REQUIRED,
        family=RequirementFamily.TECHNICAL_SKILL,
    )

    assert classification.relation_hint is None
    assert classification.concept_spans == []
    assert classification.constraint_spans == []


def test_non_candidate_family_members() -> None:
    assert RequirementFamily.BENEFIT.value == "benefit"
    assert RequirementFamily.COMPANY_INFO.value == "company_info"
    assert RequirementFamily.PROCESS.value == "process"

    classification = ObligationClassification(
        sentence=_sentence("Comprehensive health benefits"),
        candidate_facing=False,
        confidence=0.9,
        importance=RequirementImportance.UNKNOWN,
        family=RequirementFamily.BENEFIT,
    )

    assert classification.family is RequirementFamily.BENEFIT
    assert classification.candidate_facing is False


def test_reexports_are_shared_types() -> None:
    import app.scanner.requirements as requirements
    import app.scanner.results as results

    assert contracts.RequirementExtraction is requirements.RequirementExtraction
    assert contracts.EvidenceStatus is results.EvidenceStatus


def test_models_are_frozen() -> None:
    sentence = _sentence()

    with pytest.raises(ValidationError):
        sentence.text = "changed"


def test_constraint_span_accepts_parsed_constraint() -> None:
    parsed = MinimumYearsConstraint(
        id="python-years",
        kind="minimum_years",
        years=3,
        source_text="at least three years",
        confidence=0.99,
    )
    span = ConstraintSpan(
        kind="minimum_years",
        text="at least three years",
        start=0,
        end=20,
        parsed=parsed,
    )

    assert isinstance(span.parsed, MinimumYearsConstraint)
    assert span.parsed.years == 3


def test_verdict_strips_quote() -> None:
    verdict = AdjudicationVerdict(
        status=EvidenceStatus.SUPPORTED,
        quote="  x  ",
        confidence=0.9,
        reason="test",
    )

    assert verdict.quote == "x"


def test_concept_span_requires_end_after_start() -> None:
    with pytest.raises(ValidationError, match="end must be greater than start"):
        ConceptSpan(
            text="Python",
            start=10,
            end=10,
            confidence=0.9,
        )
