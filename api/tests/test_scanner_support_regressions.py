"""Cross-layer regressions from support-role and ordinary posting layouts."""

from datetime import date

import pytest

from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.pdf_recovery import _RenderLink, _normalized_visible_web_url
from app.scanner.quality import analyze_presentation_quality
from app.scanner.requirements import ExpectationKind, Requirement
from app.scanner.results import EvidenceStatus
from app.scanner.scoring import score_semantic_analysis


def candidate(text, *, degree="Bachelor of Computer Science"):
    return {"sections": [
        {"id": "profile", "type": "profile", "data": {"name": "Example", "email": "example@example.com"}},
        {"id": "work", "type": "experience", "data": [{
            "id": "job", "position": "Software Engineer", "start_date": "2020-01",
            "end_date": "2025-01", "description": text,
        }]},
        {"id": "education", "type": "education", "data": [{"id": "degree", "degree": degree}]},
    ]}


def requirement(name, *, qualifier=None, constraints=None, family="responsibility"):
    return Requirement.model_validate({
        "id": "req", "importance": "required", "family": family, "weight": 1,
        "classification": "candidate_requirement",
        "source": {"original_text": qualifier or name, "source_start": 0,
                   "source_end": len(qualifier or name), "extraction_confidence": 0.9,
                   "extractor_version": "fixture"},
        "expression": {"kind": "leaf", "id": "leaf", "confidence": 0.9, "concept": {
            "name": name, "family": family, "confidence": 0.8},
            "expectation": {"kind": "ability_to_perform", "qualifier": qualifier, "confidence": 0.9},
            "constraints": constraints or []},
    })


@pytest.mark.parametrize("heading", ["Job Requirements:", "Job Responsibilities", "In this role, you will:", "Job Duties in Brief"])
def test_ordinary_posting_headings_produce_scorable_requirements(heading):
    extraction = extract_requirements_from_entities(f"{heading}\n\n    Develop Python applications.\n", {})
    assert len(extraction.requirements) == 1
    req = extraction.requirements[0]
    assert req.source.original_text == "Develop Python applications."
    result = evaluate_semantic_coverage(extraction.requirements, candidate("Developed Python applications."))
    assert score_semantic_analysis(result, extraction.requirements).job_fit is not None


def test_plain_posting_paragraphs_are_independent_and_benefits_stay_excluded():
    extraction = extract_requirements_from_entities(
        "Job Requirements\n\nBachelor's degree.\n\nExperience with Python.\n\n"
        "Job Benefits\n\nA comprehensive rewards program.\n\n"
        "Use of Artificial Intelligence (AI): Example uses AI during screening and selection.", {}
    )
    assert len(extraction.requirements) == 2
    assert all("rewards" not in req.source.original_text and "screening" not in req.source.original_text for req in extraction.requirements)


def test_asset_management_is_a_duty_but_an_asset_is_a_preference():
    extraction = extract_requirements_from_entities(
        "Responsibilities\n\nJob Duties in Brief\n\n    Verify IT Asset Management records.\n\n"
        "Qualifications\n\n    Python experience is an asset.", {}
    )
    assert len(extraction.requirements) == 2
    assert [req.importance.value for req in extraction.requirements] == ["required", "preferred"]


@pytest.mark.parametrize("degree,status", [
    ("Master of Computer Science", EvidenceStatus.SUPPORTED),
    ("Bachelor of Music", EvidenceStatus.CONFLICTING),
    ("Diploma in Computer Science", EvidenceStatus.CONFLICTING),
])
def test_generic_degree_concept_uses_its_structured_constraint(degree, status):
    req = requirement("education degree", family="education", constraints=[{
        "id": "degree", "kind": "degree", "level": "bachelor", "field_of_study": "computer science",
        "source_text": "Bachelor's in Computer Science", "confidence": 0.9,
    }])
    result = evaluate_semantic_coverage([req], candidate("Developed applications.", degree=degree))
    assert result.requirements[0].status is status


@pytest.mark.parametrize("credential,level", [
    ("High School diploma", "high school"),
    ("Undergraduate degree or equivalent", "bachelor"),
])
@pytest.mark.parametrize("typed", [False, True])
def test_credential_labels_are_not_mistaken_for_fields_of_study(credential, level, typed):
    job = f"Job Requirements\n{credential} is required."
    start = job.index(credential)
    entities = {"entities": {"education_requirement": [{
        "text": credential, "start": start, "end": start + len(credential), "confidence": 0.8,
    }]}} if typed else {}
    req = extract_requirements_from_entities(job, entities).requirements[0]
    constraint = req.expression.constraints[0]
    assert constraint.level == level
    assert constraint.field_of_study is None
    result = evaluate_semantic_coverage([req], candidate("Developed applications."))
    assert result.requirements[0].status is EvidenceStatus.SUPPORTED


def test_high_school_diploma_does_not_satisfy_a_college_diploma_requirement():
    req = requirement("education degree", family="education", constraints=[{
        "id": "degree", "kind": "degree", "level": "associate",
        "source_text": "College diploma", "confidence": 0.9,
    }])
    result = evaluate_semantic_coverage([req], candidate("Worked on projects.", degree="High School diploma"))
    assert result.requirements[0].status is EvidenceStatus.CONFLICTING


@pytest.mark.parametrize("text,expected", [
    ("Co-authored research papers explaining empirical findings.", EvidenceStatus.PARTIAL),
    ("Published support documentation helping users resolve incidents and service requests.", EvidenceStatus.SUPPORTED),
    ("Plan to publish support documentation for users next year.", EvidenceStatus.NOT_EVIDENCED),
])
def test_support_documentation_preserves_job_scope_and_evidence_context(text, expected):
    job = "Responsibilities\nTo create, maintain and publish relevant support documentation in order to assist all users in the quick resolution of their incidents and service requests."
    extraction = extract_requirements_from_entities(job, {})
    docs = next(req for req in extraction.requirements if "documentation" in req.source.original_text)
    assert "support documentation" in docs.expression.expectation.qualifier
    assert evaluate_semantic_coverage([docs], candidate(text)).requirements[0].status is expected


@pytest.mark.parametrize("name", ["verbal communication skills", "Mature communicator", "technical nature to non-technical audiences"])
def test_communication_labels_recognize_demonstrated_explanations(name):
    req = requirement(name)
    result = evaluate_semantic_coverage([req], candidate("Explained technical findings to colleagues across disciplines."))
    assert result.requirements[0].status is EvidenceStatus.SUPPORTED


@pytest.mark.parametrize("text,expected", [
    ("Coordinated delivery in a 20-person Agile/Scrum team.", EvidenceStatus.SUPPORTED),
    ("Plan to work in a collaborative team next year.", EvidenceStatus.NOT_EVIDENCED),
    ("Never worked in a collaborative team.", EvidenceStatus.NOT_EVIDENCED),
])
def test_team_experience_uses_local_positive_activity(text, expected):
    req = requirement("team environment")
    req.expression.expectation.kind = ExpectationKind.PRIOR_EXPERIENCE
    assert evaluate_semantic_coverage([req], candidate(text)).requirements[0].status is expected


def test_similar_role_years_do_not_count_unrelated_software_tenure():
    req = requirement("3+ years of experience in a similar role", family="experience", constraints=[{
        "id": "years", "kind": "minimum_years", "years": 3, "source_text": "3+ years", "confidence": 0.9,
    }])
    result = evaluate_semantic_coverage([req], candidate("Developed Python applications."), as_of=date(2026, 11, 4))
    assert result.requirements[0].status is not EvidenceStatus.SUPPORTED
    assert not any(c.status is EvidenceStatus.SUPPORTED for ev in result.evidence for c in ev.constraints)


@pytest.mark.parametrize("text", [
    "Investigated code-quality issues in legacy C#/.NET applications.",
    "Coordinated priorities in a 20-person team.",
    "Linked issue records and affected files in a knowledge graph.",
    "Co-authored research papers explaining technical findings.",
    "Coauthored two peer-reviewed research papers.",
    "Co-authored two peer-reviewed research papers.",
    "Explained findings to engineers and planners.",
])
def test_concrete_actions_are_not_reported_as_actionless(text):
    result = analyze_presentation_quality(candidate(text))
    assert not any(item.code == "bullet_without_clear_action" for item in result.findings)


def test_compact_printed_address_does_not_need_the_targets_trailing_slash():
    link = _RenderLink("LinkedIn", "https://www.linkedin.com/in/example/", "linkedin.com/in/example")
    assert _normalized_visible_web_url(link)
    assert not _normalized_visible_web_url(_RenderLink("LinkedIn", link.target, "LinkedIn"))
    assert not _normalized_visible_web_url(_RenderLink("LinkedIn", link.target, "linkedin.com/in/someone-else"))
