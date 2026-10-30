"""Cross-layer regression for the diagnosed posting, without model/network I/O."""

import json
from pathlib import Path

import pytest

from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.results import EvidenceStatus


FIXTURE = Path(__file__).parent / "fixtures" / "scanner" / "job-fit-repair"


@pytest.fixture(scope="module", params=["rules", "captured_model"])
def repair_case(request):
    job = (FIXTURE / "job.txt").read_text()
    cv = json.loads((FIXTURE / "cv.json").read_text())
    entities = {} if request.param == "rules" else json.loads((FIXTURE / "model-spans.json").read_text())["spans"]
    extraction = extract_requirements_from_entities(job, entities)
    semantic = evaluate_semantic_coverage(extraction.requirements, cv)
    by_id = {item.requirement_id: item for item in semantic.requirements}
    return job, extraction, by_id


def _result(case, fragment):
    _, extraction, evaluations = case
    matches = [r for r in extraction.requirements if fragment.casefold() in r.source.original_text.casefold()]
    assert len(matches) == 1, [(r.id, r.source.original_text) for r in matches]
    return evaluations[matches[0].id]


@pytest.mark.parametrize("fragment", [
    "Translate business to technical requirements",
    "Bachelor’s degree",
    "Strong communication skills",
    "Experience of SDLC",
    "Experience with Agile methodology",
])
def test_explicit_cv_evidence_is_recognized_without_copying_job_phrases(repair_case, fragment):
    assert _result(repair_case, fragment).status is EvidenceStatus.SUPPORTED


def test_abbreviations_do_not_split_requirement_meaning(repair_case):
    job, extraction, _ = repair_case
    pipeline = [r for r in extraction.requirements if "LLM based pipelines" in r.source.original_text]
    assert len(pipeline) == 1
    assert "QLORA" in pipeline[0].source.original_text
    databricks = [r for r in extraction.requirements if "Utilize Databricks" in r.source.original_text]
    assert len(databricks) == 1
    assert "Unity Catalog" in databricks[0].source.original_text
    for requirement in extraction.requirements:
        source = requirement.source
        assert job[source.source_start:source.source_end] == source.original_text


@pytest.mark.parametrize("fragment", [
    "Utilize Databricks",
    "prompt and response guardrails",
    "Proficient in cloud platforms",
    "Terraform scripts",
])
def test_absent_tools_and_guardrails_do_not_receive_coding_agent_credit(repair_case, fragment):
    assert _result(repair_case, fragment).status is EvidenceStatus.NOT_EVIDENCED


@pytest.mark.parametrize("fragment", [
    "Take ownership of architecture design",
    "Own technical execution",
    "Data driven decision making",
    "Design, develop and deploy LLM based pipelines",
])
def test_relevant_experience_does_not_erase_unestablished_duty_qualifiers(repair_case, fragment):
    # Architecture is visible, distributed scale isn't. Research supports
    # evidence-based decisions, but product outcomes need separate support.
    # Implementation does not establish resource allocation or deployment
    # of a model-backed pipeline just because retrieval methods are present.
    assert _result(repair_case, fragment).status is EvidenceStatus.PARTIAL


def test_fixture_contains_no_profile_identity_or_real_project_links():
    cv = json.loads((FIXTURE / "cv.json").read_text())
    profile = next(s for s in cv["sections"] if s["type"] == "profile")
    assert set(profile["data"]) <= {"title", "summary"}
    for section in cv["sections"]:
        if section["type"] == "projects":
            assert all(row["url"].startswith("https://example.test/") for row in section["data"])


def test_held_out_inventory_role_preserves_paraphrases_and_missing_platforms():
    job = (
        "Responsibilities\n"
        "Translate stakeholder requirements into technical specifications.\n"
        "Communicate technical findings to product and operations partners.\n"
        "Qualifications\n"
        "Experience with Agile methodology.\n"
        "Experience with Kubernetes.\n"
    )
    cv = {"sections": [{"id": "work", "type": "experience", "data": [{
        "id": "inventory", "position": "Software Developer",
        "description": (
            "Converted customer goals into implementation-ready software specifications for inventory workflows. "
            "Presented complex technical findings to product and operations partners. "
            "Delivered inventory improvements using Agile and Scrum. "
            "Built and deployed Docker applications."
        ),
    }]}]}
    extraction = extract_requirements_from_entities(job, {})
    semantic = evaluate_semantic_coverage(extraction.requirements, cv)
    statuses = {r.requirement_id: r.status for r in semantic.requirements}
    assert len(extraction.requirements) == 4
    for requirement in extraction.requirements:
        expected = EvidenceStatus.NOT_EVIDENCED if "Kubernetes" in requirement.source.original_text else EvidenceStatus.SUPPORTED
        assert statuses[requirement.id] is expected, requirement.source.original_text
