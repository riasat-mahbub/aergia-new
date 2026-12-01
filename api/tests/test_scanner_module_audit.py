"""Cross-layer scanner audit: ordinary layouts, uncertainty and false positives."""

import pytest

from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.lexical import analyze_lexical_visibility
from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.quality import analyze_presentation_quality
from app.scanner.requirements import Requirement, RequirementExtraction
from app.scanner.results import EvidenceStatus
from app.scanner.scoring import score_semantic_analysis
from app.scanner.service import ScannerService


def cv(text):
    return {"sections": [{"id": "work", "type": "experience", "data": [
        {"id": "role", "description": text},
    ]}]}


@pytest.mark.parametrize("heading", [
    "Role Requirements", "Required Experience:", "Soft Skills:",
    "Technical Skills - 45%", "Software Development - 40%",
    "What you will bring:", "What We're Looking For", "What it takes to succeed",
    "In this role, your responsibilities will include:", "How you'll succeed",
    "Is this role right for you? In this role, you will:",
    "Do you have the skills to succeed? We'd love to work with you if you have:",
    "Basic Qualifications", "Minimum Requirements", "Required Skills",
    "Be Prepared — What You Bring", "Be a Contributor — What You’ll Do",
    "Your Role", "Day-to-Day", "You will", "You will be expected to",
    "As a junior developer within the platform team, you will:",
])
def test_common_candidate_headings_do_not_lose_requirements_or_importance(heading):
    source = f"{heading}\n\n    Experience with Python."
    result = extract_requirements_from_entities(source, {})
    assert len(result.requirements) == 1
    assert result.requirements[0].importance.value == "required"
    semantic = evaluate_semantic_coverage(result.requirements, cv("Developed Python applications."))
    assert score_semantic_analysis(semantic, result.requirements).job_fit is not None


@pytest.mark.parametrize("bullet", ["- Python", "• Python", "    Python", "Python"])
def test_short_skill_entries_are_content_not_headings(bullet):
    source = f"Requirements\n{bullet}\n\nBenefits\nPaid vacation."
    result = extract_requirements_from_entities(source, {})
    assert len(result.requirements) == 1
    assert result.requirements[0].expression.concept.name == "python"


@pytest.mark.parametrize("heading", ["What Example Offers", "Benefits of Joining our Client", "What you need to know"])
def test_employer_and_process_sections_do_not_inherit_qualification_context(heading):
    source = f"Qualifications\nExperience with Python.\n\n{heading}\nWe offer paid training.\nOur clients use Java."
    result = extract_requirements_from_entities(source, {})
    assert len(result.requirements) == 1
    terms = [term.term for term in analyze_lexical_visibility(source, cv("")).terms]
    assert "Python" in terms
    # "What you need to know" is a bare line rather than a scanner2 heading, so
    # the lexical source deliberately keeps its sentences in the preceding
    # qualifications section instead of dropping them.
    if heading != "What you need to know":
        assert terms == ["Python"]


@pytest.mark.parametrize("text", [
    "Example is an equal opportunity employer and does not discriminate on the basis of disability.",
    "We seek applicants with a wide range of abilities and we provide an accessible candidate experience.",
    "This recognition is a milestone we are thrilled to add to our collection of awards.",
    "Example is actively involved in our communities by supporting local charity initiatives.",
    "While these tools assist our teams, our use of AI does not replace human decision making.",
])
def test_employer_boilerplate_is_not_a_candidate_gap_even_beneath_qualifications(text):
    source = f"Qualifications\nExperience with Python.\n\n{text}"
    result = extract_requirements_from_entities(source, {})
    assert len(result.requirements) == 1


@pytest.mark.parametrize("text", ["You go the extra mile.", "Go above and beyond for clients.", "Experience in asset management."])
def test_keywords_respect_language_identity_and_preference_context(text):
    source = f"Qualifications\n{text}"
    terms = analyze_lexical_visibility(source, cv("")).terms
    assert "Go" not in [term.term for term in terms]


def test_actual_go_and_c_plus_plus_keywords_keep_safe_boundaries():
    source = "Requirements\nExperience programming in Go and C++."
    terms = {term.term: term for term in analyze_lexical_visibility(source, cv("Built Go and C++ services.")).terms}
    assert "Go" in terms
    assert "C++" in terms
    assert "C" not in terms
    assert all(term.visibility.value == "exact" for term in terms.values())


def test_asset_management_remains_required_in_keyword_branch():
    terms = analyze_lexical_visibility("Responsibilities\nUse Python for asset management.", cv("")).terms
    assert terms[0].importance.value == "required"


@pytest.mark.parametrize("text", ["You love to learn.", "Strong emotional intelligence."])
def test_opaque_short_fallback_is_uncertainty_not_candidate_absence(text):
    result = extract_requirements_from_entities(f"Qualifications\n{text}", {})
    semantic = evaluate_semantic_coverage(result.requirements, cv("Developed web applications."))
    assert semantic.requirements[0].status is EvidenceStatus.UNVERIFIABLE


@pytest.mark.parametrize("text", [
    "Unified data from five databases.", "Matched requirements against supporting evidence.",
    "Organized project records and dependencies.",
])
def test_ordinary_completed_actions_are_not_reported_as_actionless(text):
    assert not any(f.code == "bullet_without_clear_action" for f in analyze_presentation_quality(cv(text)).findings)


def constrained_requirement(constraint):
    return Requirement.model_validate({
        "id": "req", "importance": "required", "family": "eligibility", "weight": 1,
        "source": {"original_text": constraint["source_text"], "source_start": 0,
                   "source_end": len(constraint["source_text"]), "extraction_confidence": 0.9,
                   "extractor_version": "fixture"},
        "expression": {"kind": "leaf", "id": "leaf", "confidence": 0.9,
                       "concept": {"name": "eligibility", "family": "eligibility", "confidence": 0.9},
                       "expectation": {"kind": "knowledge", "confidence": 0.9},
                       "constraints": [{"id": "condition", "confidence": 0.9, **constraint}]},
    })


@pytest.mark.parametrize("text", [
    "Not authorized to work in Canada.",
    "Plan to become eligible to work in Canada next year.",
    "Authorized to work in France.",
])
def test_work_authorization_does_not_ignore_polarity_or_jurisdiction(text):
    req = constrained_requirement({"kind": "work_authorization", "jurisdiction": "Canada",
                                 "source_text": "Must be authorized to work in Canada."})
    candidate = {"sections": [{"id": "profile", "type": "profile", "data": {"summary": text}}]}
    result = evaluate_semantic_coverage([req], candidate)
    assert not any(c.status is EvidenceStatus.SUPPORTED for ev in result.evidence for c in ev.constraints)


@pytest.mark.parametrize("data", [
    {"summary": "Seeking a position in Halifax."},
    {"location": "Open to relocation to Halifax."},
])
def test_target_city_is_not_evidence_of_residence(data):
    req = constrained_requirement({"kind": "geographic_eligibility", "locations": ["Halifax"],
                                 "source_text": "Must reside in Halifax."})
    result = evaluate_semantic_coverage([req], {"sections": [{"id": "profile", "type": "profile", "data": data}]})
    assert not any(c.status is EvidenceStatus.SUPPORTED for ev in result.evidence for c in ev.constraints)


def test_all_geographic_constraints_require_every_location():
    req = constrained_requirement({"kind": "geographic_eligibility", "locations": ["Halifax", "Toronto"],
                                 "relation": "all", "source_text": "Must be eligible in Halifax and Toronto."})
    result = evaluate_semantic_coverage([req], {"sections": [{"id": "profile", "type": "profile", "data": {"location": "Halifax"}}]})
    assert not any(c.status is EvidenceStatus.SUPPORTED for ev in result.evidence for c in ev.constraints)


def test_long_unparsed_duty_keeps_source_without_crashing_the_contract():
    text = "Manage " + "specialized customer processes and obligations " * 12 + "."
    result = extract_requirements_from_entities(f"Responsibilities\n{text}", {})
    assert result.requirements[0].source.original_text == text
    assert len(result.requirements[0].expression.concept.name) <= 300
    semantic = evaluate_semantic_coverage(result.requirements, cv("Developed software."))
    assert semantic.requirements[0].status is EvidenceStatus.UNVERIFIABLE


def test_requirement_limit_is_explicit_and_does_not_score_a_truncated_job():
    class Extractor:
        def extract(self, job):
            return extract_requirements_from_entities(job, {})
    job = "Qualifications\n" + "\n".join("- Experience with Python." for _ in range(101))
    result = ScannerService(extractor=Extractor()).scan(job, cv("Developed Python applications."))
    assert result.requirement_extraction.status == "partial"
    assert "requirement_limit_exceeded" in result.requirement_extraction.warnings
    assert result.semantic.summary.job_fit is None
    assert result.lexical.status.value == "evaluated"


def test_invalid_extractor_output_does_not_break_independent_analyses():
    class InvalidExtractor:
        extractor_version = "fixture"

        def extract(self, _job):
            return RequirementExtraction.model_validate({})

    result = ScannerService(extractor=InvalidExtractor()).scan("Requirements\nExperience with Python.", cv("Developed Python applications."))
    assert result.requirement_extraction.status == "failed"
    assert result.semantic.summary.job_fit is None
    assert result.lexical.status.value == "evaluated"
    assert result.presentation_quality.status.value == "evaluated"


@pytest.mark.parametrize("constraint,data", [
    ({"kind": "work_authorization", "jurisdiction": "Canada", "source_text": "Must be authorized to work in Canada."},
     {"summary": "Authorized to work in Canada."}),
    ({"kind": "geographic_eligibility", "locations": ["Halifax"], "source_text": "Must reside in Halifax."},
     {"location": "Halifax, NS"}),
])
def test_positive_eligibility_facts_still_satisfy_constraints(constraint, data):
    req = constrained_requirement(constraint)
    result = evaluate_semantic_coverage([req], {"sections": [{"id": "profile", "type": "profile", "data": data}]})
    assert any(c.status is EvidenceStatus.SUPPORTED for ev in result.evidence for c in ev.constraints)


def test_explicit_duties_and_admission_requirements_work_without_a_section_heading():
    source = "Duties will include debugging, testing and programming in C++ and JavaScript.\n\nTo be considered you must have experience with Python."
    result = extract_requirements_from_entities(source, {})
    assert len(result.requirements) == 2
    assert result.requirements[0].classification.value == "job_responsibility"
    assert result.requirements[1].importance.value == "required"


@pytest.mark.parametrize("credential,level", [("University degree", "bachelor"), ("College degree", "associate")])
def test_generic_institution_degree_keeps_its_level_and_field(credential, level):
    result = extract_requirements_from_entities(f"Qualifications\n{credential} in finance.", {})
    constraint = result.requirements[0].expression.constraints[0]
    assert constraint.level == level
    assert constraint.field_of_study == "finance"
