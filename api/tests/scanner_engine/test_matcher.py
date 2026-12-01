from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.scanner.cv_text import CVTextField, flatten_cv_text
from app.scanner.requirements import (
    AnyExpression,
    Concept,
    Expectation,
    ExpectationKind,
    MinimumYearsConstraint,
    Requirement,
    RequirementFamily,
    RequirementImportance,
    RequirementLeaf,
    RequirementSource,
)
from app.scanner.results import (
    AnalysisStatus,
    ConstraintEvidence,
    EvidenceMethod,
    EvidenceStatus,
    EvidenceStrength,
)
from app.scanner.engine.adjudication import FakeAdjudicator
from app.scanner.engine.contracts import AdjudicationVerdict
from app.scanner.engine.matcher import Scanner2Matcher, document_index
from app.scanner.engine.retrieval import HybridRetriever

_QUOTED = frozenset(
    {EvidenceStatus.SUPPORTED, EvidenceStatus.PARTIAL, EvidenceStatus.CONFLICTING}
)


def _field(key: str, text: str) -> dict[str, Any]:
    return {"key": key, "runs": [{"text": text}]}


def _cv_fixture(*descriptions: str) -> dict[str, Any]:
    return {
        "sections": [
            {
                "id": "experience-1",
                "type": "experience",
                "enabled": True,
                "fields": [],
                "entries": [
                    {"id": f"job-{index}", "fields": [_field("description", text)]}
                    for index, text in enumerate(descriptions)
                ],
            }
        ]
    }


def _leaf(
    concept_name: str,
    *,
    leaf_id: str = "req-001-l1",
    constraints: tuple[Any, ...] = (),
) -> RequirementLeaf:
    return RequirementLeaf(
        kind="leaf",
        id=leaf_id,
        concept=Concept(name=concept_name, confidence=0.95),
        expectation=Expectation(
            kind=ExpectationKind.PRIOR_EXPERIENCE,
            qualifier="in production",
            confidence=0.90,
        ),
        constraints=list(constraints),
        confidence=0.95,
    )


def _requirement(expression: Any) -> Requirement:
    source_text = "Experience with the concept"
    return Requirement(
        id="req-001",
        source=RequirementSource(
            original_text=source_text,
            source_start=0,
            source_end=len(source_text),
            extraction_confidence=0.95,
            extractor_version="matcher-test-v1",
        ),
        importance=RequirementImportance.REQUIRED,
        family=RequirementFamily.TECHNICAL_SKILL,
        weight=1.0,
        expression=expression,
    )


def make_requirement(concept_name: str, *, constraints: tuple[Any, ...] = ()) -> Requirement:
    return _requirement(_leaf(concept_name, constraints=constraints))


def _verdict(
    claim_id: str,
    status: EvidenceStatus,
    *,
    confidence: float = 0.9,
) -> AdjudicationVerdict:
    return AdjudicationVerdict(
        claim_id=claim_id,
        status=status,
        quote="evidence" if status in _QUOTED else "",
        confidence=confidence,
        reason="test",
    )


def _claims_by_statement(cv: object) -> dict[str, str]:
    return {claim.statement: claim.id for claim in document_index(cv).claims}


def test_document_index_claims_quote_anchored() -> None:
    cv = _cv_fixture("Built Docker applications for teams. Shipped Python services for clients.")
    fields = {field.field_path: field for field in flatten_cv_text(cv)}

    index = document_index(cv)

    assert index.claims
    for claim in index.claims:
        field = fields[claim.field_path]
        assert field.text[claim.excerpt_start : claim.excerpt_end] == claim.statement
        assert claim.excerpt == claim.statement
        assert claim.corpus == "document"
        assert claim.section_hint == "experience"


def test_supported_verdict_becomes_evidence() -> None:
    cv = _cv_fixture("Built Docker applications for teams.")
    claim_id = _claims_by_statement(cv)["Built Docker applications for teams."]
    matcher = Scanner2Matcher(
        HybridRetriever(),
        FakeAdjudicator({claim_id: _verdict(claim_id, EvidenceStatus.SUPPORTED)}),
    )

    analysis = matcher.evaluate([make_requirement("Docker")], cv)

    assert analysis.status is AnalysisStatus.EVALUATED
    (evaluation,) = analysis.requirements
    assert evaluation.status is EvidenceStatus.SUPPORTED
    (evidence,) = analysis.evidence
    assert evidence.method is EvidenceMethod.MODEL_INFERENCE
    assert evidence.strength is EvidenceStrength.DIRECT_DEMONSTRATION


def test_conflicting_takes_precedence_within_corpus() -> None:
    cv = _cv_fixture("Built Docker applications for teams. Ran Docker services in production.")
    claims = _claims_by_statement(cv)
    matcher = Scanner2Matcher(
        HybridRetriever(),
        FakeAdjudicator(
            {
                claims["Built Docker applications for teams."]: _verdict(
                    claims["Built Docker applications for teams."], EvidenceStatus.SUPPORTED
                ),
                claims["Ran Docker services in production."]: _verdict(
                    claims["Ran Docker services in production."], EvidenceStatus.CONFLICTING
                ),
            }
        ),
    )

    analysis = matcher.evaluate([make_requirement("Docker")], cv)

    (evidence,) = analysis.evidence
    assert evidence.concept_status is EvidenceStatus.CONFLICTING
    (evaluation,) = analysis.requirements
    assert evaluation.status is EvidenceStatus.CONFLICTING


def test_not_evidenced_emits_no_bundle() -> None:
    cv = _cv_fixture("Built Docker applications for teams.")
    matcher = Scanner2Matcher(HybridRetriever(), FakeAdjudicator({}))

    analysis = matcher.evaluate([make_requirement("Docker")], cv)

    assert analysis.evidence == []
    (evaluation,) = analysis.requirements
    assert evaluation.status is EvidenceStatus.NOT_EVIDENCED


def test_unverifiable_abstention_propagates() -> None:
    cv = _cv_fixture("Built Docker applications for teams.")
    claim_id = _claims_by_statement(cv)["Built Docker applications for teams."]
    matcher = Scanner2Matcher(
        HybridRetriever(),
        FakeAdjudicator({claim_id: _verdict(claim_id, EvidenceStatus.UNVERIFIABLE)}),
    )

    analysis = matcher.evaluate([make_requirement("Docker")], cv)

    (evidence,) = analysis.evidence
    assert evidence.concept_status is EvidenceStatus.UNVERIFIABLE
    assert evidence.expectation_status is EvidenceStatus.UNVERIFIABLE
    (evaluation,) = analysis.requirements
    assert evaluation.status is EvidenceStatus.UNVERIFIABLE


def test_constraint_leaf_gets_pending_placeholder() -> None:
    cv = _cv_fixture("Built Docker applications for teams.")
    claim_id = _claims_by_statement(cv)["Built Docker applications for teams."]
    constraint = MinimumYearsConstraint(
        id="req-001-c1",
        source_text="5+ years of experience",
        confidence=0.9,
        kind="minimum_years",
        years=5.0,
    )
    matcher = Scanner2Matcher(
        HybridRetriever(),
        FakeAdjudicator({claim_id: _verdict(claim_id, EvidenceStatus.UNVERIFIABLE)}),
    )

    analysis = matcher.evaluate(
        [make_requirement("Docker", constraints=(constraint,))], cv
    )

    (evidence,) = analysis.evidence
    (pending,) = evidence.constraints
    assert pending.constraint_id == "req-001-c1"
    assert pending.status is EvidenceStatus.UNVERIFIABLE
    assert pending.observation == "deterministic_check_pending"
    (evaluation,) = analysis.requirements
    assert evaluation.status is EvidenceStatus.UNVERIFIABLE


def test_constraint_evaluator_injection() -> None:
    cv = _cv_fixture("Built Docker applications for teams.")
    claim_id = _claims_by_statement(cv)["Built Docker applications for teams."]
    constraint = MinimumYearsConstraint(
        id="req-001-c1",
        source_text="5+ years of experience",
        confidence=0.9,
        kind="minimum_years",
        years=5.0,
    )

    def evaluate_constraints(
        leaf: RequirementLeaf, fields: Sequence[CVTextField]
    ) -> list[ConstraintEvidence]:
        return [
            ConstraintEvidence(
                constraint_id=leaf.constraints[0].id,
                status=EvidenceStatus.SUPPORTED,
                evidence_text="5 years of experience",
                observation=None,
            )
        ]

    matcher = Scanner2Matcher(
        HybridRetriever(),
        FakeAdjudicator({claim_id: _verdict(claim_id, EvidenceStatus.SUPPORTED)}),
        constraint_evaluator=evaluate_constraints,
    )

    analysis = matcher.evaluate(
        [make_requirement("Docker", constraints=(constraint,))], cv
    )

    (evaluation,) = analysis.requirements
    assert evaluation.status is EvidenceStatus.SUPPORTED


def test_any_expression_best_alternative() -> None:
    cv = _cv_fixture("Built Docker applications for teams. Wrote Python services for clients.")
    claims = _claims_by_statement(cv)
    requirement = _requirement(
        AnyExpression(
            kind="any",
            id="req-001-any",
            children=[
                _leaf("Docker", leaf_id="req-001-l1"),
                _leaf("Python", leaf_id="req-001-l2"),
            ],
            confidence=0.9,
        )
    )
    matcher = Scanner2Matcher(
        HybridRetriever(),
        FakeAdjudicator(
            {
                claims["Built Docker applications for teams."]: _verdict(
                    claims["Built Docker applications for teams."], EvidenceStatus.NOT_EVIDENCED
                ),
                claims["Wrote Python services for clients."]: _verdict(
                    claims["Wrote Python services for clients."], EvidenceStatus.SUPPORTED
                ),
            }
        ),
    )

    analysis = matcher.evaluate([requirement], cv)

    (evaluation,) = analysis.requirements
    assert evaluation.status is EvidenceStatus.SUPPORTED


def test_empty_requirements_ok() -> None:
    cv = _cv_fixture("Built Docker applications for teams.")
    matcher = Scanner2Matcher(HybridRetriever(), FakeAdjudicator({}))

    analysis = matcher.evaluate([], cv)

    assert analysis.status is AnalysisStatus.EVALUATED
    assert analysis.requirements == []
    assert analysis.evidence == []


def test_results_enum_addition() -> None:
    assert EvidenceMethod.MODEL_INFERENCE.value == "model_inference"
    for value in ("structured", "skill_identity", "taxonomy", "exact", "fts5", "fuzzy"):
        assert value in {member.value for member in EvidenceMethod}
