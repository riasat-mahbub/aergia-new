"""Generalization regressions for contextual semantic matching."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.requirements import (
    Concept,
    DegreeConstraint,
    Expectation,
    ExpectationKind,
    Requirement,
    RequirementFamily,
    RequirementImportance,
    RequirementLeaf,
    RequirementSource,
)
from app.scanner.results import EvidenceStatus


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "scanner" / "job-fit-repair"


@pytest.fixture(scope="module")
def repair_cv() -> dict[str, Any]:
    return json.loads((FIXTURE_DIR / "cv.json").read_text(encoding="utf-8"))


def _requirement(
    requirement_id: str,
    concept_name: str,
    expectation_kind: ExpectationKind,
    *,
    concept_family: str = "responsibility",
    canonical_id: str | None = None,
    requirement_family: RequirementFamily = RequirementFamily.RESPONSIBILITY,
    concept_confidence: float = 0.95,
    constraints: list[Any] | None = None,
) -> Requirement:
    source_text = f"{expectation_kind.value} {concept_name}"
    leaf = RequirementLeaf(
        kind="leaf",
        id=f"{requirement_id}-leaf",
        concept=Concept(
            name=concept_name,
            canonical_id=canonical_id,
            family=concept_family,
            confidence=concept_confidence,
        ),
        expectation=Expectation(kind=expectation_kind, confidence=0.9),
        constraints=constraints or [],
        confidence=concept_confidence,
    )
    return Requirement(
        id=requirement_id,
        source=RequirementSource(
            original_text=source_text,
            source_start=0,
            source_end=len(source_text),
            extraction_confidence=0.9,
            extractor_version="matching-generalization-test-v1",
        ),
        importance=RequirementImportance.REQUIRED,
        family=requirement_family,
        weight=1.0,
        expression=leaf,
    )


@pytest.mark.parametrize(
    ("name", "canonical_id", "cv_phrase"),
    [
        (
            "requirements translation",
            "requirements translation",
            "Translated client business requirements into Angular, Laravel and Ionic features",
        ),
        (
            "software development lifecycle",
            "software development lifecycle",
            "Worked across the software development lifecycle (SDLC)",
        ),
        (
            "communication",
            "communication",
            "communicating technical findings across disciplines",
        ),
        (
            "data-driven decision making",
            "data-driven decision making",
            "Analyzed 482 repositories to inform data-driven code-quality and refactoring decisions",
        ),
    ],
)
def test_behavioral_and_practice_concepts_match_cv_paraphrases(
    repair_cv: dict[str, Any], name: str, canonical_id: str, cv_phrase: str,
) -> None:
    requirement = _requirement(
        f"concept-{canonical_id.replace(' ', '-')}",
        name,
        ExpectationKind.PRIOR_EXPERIENCE,
        canonical_id=canonical_id,
    )

    result = evaluate_semantic_coverage([requirement], repair_cv, as_of=date(2026, 10, 30))

    assert result.requirements[0].status is EvidenceStatus.SUPPORTED, cv_phrase
    assert any(
        cv_phrase.casefold() in location.excerpt.casefold()
        for evidence in result.evidence
        for location in evidence.locations
    )


def test_agile_is_supported_by_a_paraphrased_delivery_predicate(repair_cv: dict[str, Any]) -> None:
    requirement = _requirement("agile-delivery", "Agile", ExpectationKind.PRIOR_EXPERIENCE)

    result = evaluate_semantic_coverage([requirement], repair_cv, as_of=date(2026, 10, 30))

    assert result.requirements[0].status is EvidenceStatus.SUPPORTED
    assert any("Translated client business requirements" in item.excerpt for evidence in result.evidence for item in evidence.locations)


@pytest.mark.parametrize(
    ("description", "expected_expectation"),
    [
        ("Built a billing API. Agile methodology was listed in a course outline.", EvidenceStatus.NOT_EVIDENCED),
        ("We plan to adopt Agile next year.", EvidenceStatus.NOT_EVIDENCED),
        ("We did not use Agile on the project.", EvidenceStatus.NOT_EVIDENCED),
    ],
)
def test_predicate_assessment_stays_local_and_respects_negation_and_future_intent(
    description: str, expected_expectation: EvidenceStatus,
) -> None:
    requirement = _requirement("agile-context", "Agile", ExpectationKind.PRIOR_EXPERIENCE)
    cv = {
        "sections": [{
            "id": "experience",
            "type": "experience",
            "enabled": True,
            "data": [{"id": "job", "description": description}],
        }]
    }

    result = evaluate_semantic_coverage([requirement], cv, as_of=date(2026, 10, 30))

    assert result.evidence
    assert result.evidence[0].expectation_status is expected_expectation
    assert result.requirements[0].status is not EvidenceStatus.SUPPORTED


def test_skill_only_agile_does_not_establish_prior_experience() -> None:
    requirement = _requirement("agile-skills-only", "Agile", ExpectationKind.PRIOR_EXPERIENCE)
    cv = {
        "sections": [{
            "id": "skills",
            "type": "skills",
            "enabled": True,
            "data": [{"id": "delivery", "items": ["Agile"]}],
        }]
    }

    result = evaluate_semantic_coverage([requirement], cv, as_of=date(2026, 10, 30))

    assert result.requirements[0].status is EvidenceStatus.PARTIAL
    assert result.evidence[0].expectation_status is EvidenceStatus.PARTIAL


def test_low_confidence_sentence_fallback_is_unverifiable_but_named_tool_is_absent() -> None:
    fallback = _requirement(
        "sentence-fallback",
        "Experience of SDLC and best practices while development",
        ExpectationKind.PRIOR_EXPERIENCE,
        concept_family="other",
        requirement_family=RequirementFamily.OTHER,
        concept_confidence=0.38,
    )
    named_tool = _requirement(
        "missing-kubernetes",
        "Kubernetes",
        ExpectationKind.PRIOR_EXPERIENCE,
        concept_family="hard_skill",
        requirement_family=RequirementFamily.TECHNICAL_SKILL,
    )
    cv = {
        "sections": [{
            "id": "experience",
            "type": "experience",
            "enabled": True,
            "data": [{"id": "job", "description": "Built a Python billing service and wrote integration tests."}],
        }]
    }

    result = evaluate_semantic_coverage([fallback, named_tool], cv, as_of=date(2026, 10, 30))

    assert result.requirements[0].status is EvidenceStatus.UNVERIFIABLE
    fallback_evidence = [item for item in result.evidence if item.id.startswith("ev-sentence-fallback")]
    assert not fallback_evidence  # Extraction uncertainty is not CV evidence.
    assert not result.requirements[0].expression.evidence_ids
    assert result.requirements[1].status is EvidenceStatus.NOT_EVIDENCED
    empty_result = evaluate_semantic_coverage([fallback], {"sections": []})
    assert empty_result.requirements[0].status is EvidenceStatus.UNVERIFIABLE
    assert not empty_result.evidence


@pytest.mark.parametrize("description", [
    "Built Docker applications without Kubernetes.",
    "Plan to adopt Kubernetes next year.",
    "Kubernetes experience was requested in the posting.",
    "No experience with Kubernetes.",
])
def test_named_tool_identity_does_not_credit_negation_future_or_posting(description: str) -> None:
    requirement = _requirement(
        "kubernetes", "Kubernetes", ExpectationKind.PRACTICAL_USE,
        concept_family="hard_skill", requirement_family=RequirementFamily.TECHNICAL_SKILL,
    )
    cv = {"sections": [{"id": "experience", "type": "experience", "enabled": True,
                        "data": [{"id": "job", "description": description}]}]}
    result = evaluate_semantic_coverage([requirement], cv)
    assert result.requirements[0].status is EvidenceStatus.NOT_EVIDENCED


def test_not_only_is_positive_tool_use() -> None:
    requirement = _requirement(
        "python", "Python", ExpectationKind.PRACTICAL_USE,
        concept_family="hard_skill", requirement_family=RequirementFamily.TECHNICAL_SKILL,
    )
    cv = {"sections": [{"id": "experience", "type": "experience", "enabled": True,
                        "data": [{"id": "job", "description": "Used Python not only for the API but also for deployment."}]}]}
    result = evaluate_semantic_coverage([requirement], cv)
    assert result.requirements[0].status is EvidenceStatus.SUPPORTED
    cv['sections'][0]['data'][0]['description'] = 'No Kubernetes experience, but used Python for the API.'
    result = evaluate_semantic_coverage([requirement], cv)
    assert result.requirements[0].status is EvidenceStatus.SUPPORTED


def test_exact_sentence_fallback_with_meaningful_action_can_be_supported() -> None:
    phrase = "Designed and implemented automated billing workflows for enterprise customers"
    requirement = _requirement(
        "exact-fallback",
        phrase,
        ExpectationKind.OTHER,
        concept_family="other",
        requirement_family=RequirementFamily.OTHER,
        concept_confidence=0.38,
    )
    cv = {
        "sections": [{
            "id": "experience",
            "type": "experience",
            "enabled": True,
            "data": [{"id": "job", "description": phrase + " using Python."}],
        }]
    }

    result = evaluate_semantic_coverage([requirement], cv, as_of=date(2026, 10, 30))

    assert result.requirements[0].status is EvidenceStatus.SUPPORTED
    assert result.evidence[0].expectation_status is EvidenceStatus.SUPPORTED


def test_degree_level_and_field_are_supported_with_entry_local_provenance(
    repair_cv: dict[str, Any],
) -> None:
    constraint = DegreeConstraint(
        id="bachelor-cs",
        kind="degree",
        level="bachelor",
        field_of_study="computer science",
        source_text="Bachelor's degree in computer science",
        confidence=0.95,
    )
    requirement = _requirement(
        "bachelor-cs",
        "Bachelor's degree",
        ExpectationKind.PRIOR_EXPERIENCE,
        concept_family="education",
        requirement_family=RequirementFamily.EDUCATION,
        constraints=[constraint],
    )

    result = evaluate_semantic_coverage([requirement], repair_cv, as_of=date(2026, 10, 30))

    assert result.requirements[0].status is EvidenceStatus.SUPPORTED
    bachelor_evidence = [
        evidence
        for evidence in result.evidence
        if any(location.entry_id == "bachelors" for location in evidence.locations)
    ]
    assert bachelor_evidence
    assert any(
        item.constraint_id == "bachelor-cs" and item.status is EvidenceStatus.SUPPORTED
        for evidence in bachelor_evidence
        for item in evidence.constraints
    )
    assert all(
        all(location.entry_id == "bachelors" for location in evidence.locations)
        for evidence in bachelor_evidence
    )


def test_unrelated_degree_field_does_not_satisfy_structured_degree_requirement() -> None:
    constraint = DegreeConstraint(
        id="bachelor-cs",
        kind="degree",
        level="bachelor",
        field_of_study="computer science",
        source_text="Bachelor's degree in computer science",
        confidence=0.95,
    )
    requirement = _requirement(
        "bachelor-cs-unrelated",
        "Bachelor's degree",
        ExpectationKind.PRIOR_EXPERIENCE,
        concept_family="education",
        requirement_family=RequirementFamily.EDUCATION,
        constraints=[constraint],
    )
    cv = {
        "sections": [{
            "id": "education",
            "type": "education",
            "enabled": True,
            "data": [{"id": "bachelors", "degree": "Bachelor of Music"}],
        }]
    }

    result = evaluate_semantic_coverage([requirement], cv, as_of=date(2026, 10, 30))

    assert result.requirements[0].status is EvidenceStatus.CONFLICTING
    assert result.evidence[0].constraints[0].status is EvidenceStatus.CONFLICTING


def test_degree_level_and_field_cannot_be_borrowed_between_entries() -> None:
    constraint = DegreeConstraint(
        id="bachelor-cs", kind="degree", level="bachelor", field_of_study="computer science",
        source_text="Bachelor's degree in computer science", confidence=0.95,
    )
    requirement = _requirement(
        "degree-local", "Bachelor's degree", ExpectationKind.PRIOR_EXPERIENCE,
        concept_family="education", requirement_family=RequirementFamily.EDUCATION,
        constraints=[constraint],
    )
    cv = {"sections": [{"id": "education", "type": "education", "enabled": True, "data": [
        {"id": "music", "degree": "Bachelor of Music"},
        {"id": "cs-course", "degree": "Certificate in Computer Science"},
    ]}]}
    result = evaluate_semantic_coverage([requirement], cv)
    assert result.requirements[0].status is not EvidenceStatus.SUPPORTED
    cv['sections'][0]['data'][1]['degree'] = 'Master of Computer Science'
    result = evaluate_semantic_coverage([requirement], cv)
    assert result.requirements[0].status is EvidenceStatus.SUPPORTED
    assert all(
        location.entry_id == 'cs-course'
        for evidence in result.evidence for location in evidence.locations
    )
    cv['sections'][0]['data'] = [{"id": "unspecified", "degree": "Bachelor of Science"}]
    result = evaluate_semantic_coverage([requirement], cv)
    assert result.requirements[0].status is EvidenceStatus.PARTIAL
    assert result.evidence[0].constraints[0].status is EvidenceStatus.NOT_EVIDENCED
    engineering_constraint = constraint.model_copy(update={"field_of_study": "engineering"})
    engineering_leaf = requirement.expression.model_copy(update={"constraints": [engineering_constraint]})
    engineering_requirement = requirement.model_copy(update={"expression": engineering_leaf})
    cv['sections'][0]['data'] = [{"id": "engineering", "degree": "Bachelor of Engineering"}]
    result = evaluate_semantic_coverage([engineering_requirement], cv)
    assert result.requirements[0].status is EvidenceStatus.SUPPORTED
