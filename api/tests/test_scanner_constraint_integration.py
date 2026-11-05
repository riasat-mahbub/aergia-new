from datetime import date

import pytest

from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.requirements import (
    Concept, Expectation, ExpectationKind, ExperienceDurationConstraint, Requirement,
    RequirementImportance, RequirementLeaf, RequirementSource, WorkAuthorizationConstraint,
)


def _requirement(constraint, concept="work authorization"):
    return Requirement(
        id="r", source=RequirementSource(
            original_text="Candidate qualification", source_start=0, source_end=23,
            extraction_confidence=1, extractor_version="test",
        ), importance=RequirementImportance.REQUIRED, weight=1,
        expression=RequirementLeaf(
            kind="leaf", id="leaf", concept=Concept(name=concept, family="eligibility", confidence=1),
            expectation=Expectation(kind=ExpectationKind.PRIOR_EXPERIENCE, confidence=1),
            constraints=[constraint], confidence=1,
        ),
    )


def _profile(text):
    return {"sections": [{"id": "profile", "type": "profile", "fields": [
        {"key": "summary", "runs": [{"text": text}]},
    ]}]}


@pytest.mark.parametrize(("text", "expected", "observation"), [
    ("Authorized to work in Canada without sponsorship.", "supported", "authorization_confirmed"),
    ("Authorized to work in Canada; no sponsorship required.", "supported", "authorization_confirmed"),
    ("Authorized to work in Canada and require sponsorship.", "conflicting", "sponsorship_required_but_unavailable"),
    ("Authorized to work in Canada.", "unverifiable", "sponsorship_need_unconfirmed"),
    ("Authorized to work in Canada; I might require sponsorship.", "unverifiable", "sponsorship_need_unconfirmed"),
    ("Authorized to work in the United States without sponsorship.", "unverifiable", "sponsorship_need_unconfirmed"),
])
def test_no_sponsorship_constraint_requires_explicit_confirmation(text, expected, observation):
    constraint = WorkAuthorizationConstraint(
        kind="work_authorization", id="authorization", jurisdiction="Canada", sponsorship_available=False,
        source_text="Authorized to work in Canada without sponsorship", confidence=1,
    )
    result = evaluate_semantic_coverage([_requirement(constraint)], _profile(text))
    observations = [item for evidence in result.evidence for item in evidence.constraints]
    assert observations[0].status == expected
    assert observations[0].observation == observation
    if expected == "unverifiable":
        assert result.requirements[0].uncertainty_reason == "eligibility_unconfirmed"


def test_absent_authorization_is_unknown_and_explained_without_fake_evidence():
    constraint = WorkAuthorizationConstraint(
        kind="work_authorization", id="authorization", jurisdiction="Canada",
        source_text="Authorized to work in Canada", confidence=1,
    )
    result = evaluate_semantic_coverage([_requirement(constraint)], _profile("Software developer"))
    assert result.requirements[0].status == "unverifiable"
    assert result.requirements[0].uncertainty_reason == "eligibility_unconfirmed"
    assert result.evidence == []


def test_explicitly_allowed_academic_project_counts_dated_duration():
    constraint = ExperienceDurationConstraint(
        kind="experience_duration", id="duration", min_years=1,
        allowed_evidence_sources=["academic project"], source_text="One year Python, academic projects accepted", confidence=1,
    )
    document = {"sections": [{"id": "projects", "type": "projects", "entries": [{
        "id": "academic", "fields": [
            {"key": key, "runs": [{"text": value}]} for key, value in {
                "title": "Academic project", "description": "Built a Python application.",
                "start_date": "2023-01", "end_date": "2024-06",
            }.items()
        ],
    }]}]}
    result = evaluate_semantic_coverage([_requirement(constraint, "Python")], document, as_of=date(2025, 1, 1))
    evidence = [item for bundle in result.evidence for item in bundle.constraints]
    assert evidence[0].status == "supported"
    # The same project cannot satisfy an internship-only source qualifier.
    constraint.allowed_evidence_sources = ["internship"]
    result = evaluate_semantic_coverage([_requirement(constraint, "Python")], document, as_of=date(2025, 1, 1))
    evidence = [item for bundle in result.evidence for item in bundle.constraints]
    assert evidence[0].status == "unverifiable"
