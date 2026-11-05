from datetime import date

import pytest

from app.scanner.constraint_matching import parse_numeric_thresholds, parse_duration_allowed_sources
from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.requirements import RequirementLeaf


def leaves(node):
    if isinstance(node, RequirementLeaf):
        return [node]
    if node.kind == "examples":
        return [*leaves(node.subject), *[leaf for child in node.examples for leaf in leaves(child)]]
    return [leaf for child in node.children for leaf in leaves(child)]


def profile(text, section_type="profile"):
    return {"sections": [{"id": "facts", "type": section_type, "fields": [{
        "key": "summary", "runs": [{"text": text}],
    }]}]}


@pytest.mark.parametrize(("connector", "kind"), [("and", "all"), ("or", "any")])
def test_atomic_duties_keep_logic_source_ranges_and_unknown_assessment(connector, kind):
    source = f"Responsibilities\nReview account alerts {connector} resolve customer disputes."
    requirement = extract_requirements_from_entities(source, {}).requirements[0]
    assert requirement.expression.kind == kind
    atoms = leaves(requirement.expression)
    assert len(atoms) == 2
    for leaf in atoms:
        assert source[leaf.source_start:leaf.source_end] == leaf.concept.source_text
        assert leaf.expectation.qualifier == leaf.concept.source_text
    analysis = evaluate_semantic_coverage([requirement], profile("Software developer"))
    assert analysis.requirements[0].status == "unverifiable"
    assert analysis.requirements[0].uncertainty_reason == "requirement_not_understood"


def test_shared_object_does_not_create_a_write_only_obligation():
    requirement = extract_requirements_from_entities("Responsibilities\nWrite and maintain automated tests.", {}).requirements[0]
    assert all(leaf.concept.name.casefold() != "write" for leaf in leaves(requirement.expression))


@pytest.mark.parametrize(("text", "expected"), [
    ("My home internet connection has 100 Mbps download speed.", "supported"),
    ("My home internet connection has 20 Mbps download speed.", "conflicting"),
    ("My home internet connection has 100 Mbps upload speed.", "unverifiable"),
    ("I plan to upgrade my home internet connection to 100 Mbps download speed.", "unverifiable"),
    ("My home internet connection cannot reach 100 Mbps download speed.", "unverifiable"),
    ("My home internet connection is advertised up to 100 Mbps download speed.", "unverifiable"),
    ("The course describes a home internet connection with 100 Mbps download speed.", "unverifiable"),
    ("My home internet connection has 100 MBps download speed.", "unverifiable"),
])
def test_bandwidth_is_an_explicit_same_direction_candidate_fact(text, expected):
    extraction = extract_requirements_from_entities(
        "Requirements\nYou must have an internet connection with at least 50 Mbps download speed.", {},
    )
    assert len(leaves(extraction.requirements[0].expression)) == 1
    result = evaluate_semantic_coverage(extraction.requirements, profile(text))
    assert result.requirements[0].status == expected


def test_project_network_benchmark_cannot_prove_home_internet():
    extraction = extract_requirements_from_entities(
        "Requirements\nYou must have an internet connection with at least 50 Mbps download speed.", {},
    )
    result = evaluate_semantic_coverage(extraction.requirements, profile(
        "Benchmarked a home internet connection with 100 Mbps download speed.", "projects",
    ))
    assert result.requirements[0].status == "unverifiable"


def test_two_bandwidth_directions_preserve_independent_thresholds():
    extraction = extract_requirements_from_entities(
        "Requirements\nYou must have home internet with at least 50 Mbps download speed and at least 10 Mbps upload speed.", {},
    )
    atoms = leaves(extraction.requirements[0].expression)
    assert extraction.requirements[0].expression.kind == "all"
    assert [leaf.constraints[0].value for leaf in atoms] == [50, 10]
    result = evaluate_semantic_coverage(extraction.requirements, profile(
        "My home internet connection has 100 Mbps download speed and 5 Mbps upload speed.",
    ))
    assert result.requirements[0].status == "conflicting"


@pytest.mark.parametrize(("source", "text", "expected"), [
    ("You must be authorized to work in Canada without visa sponsorship.", "Authorized to work in Canada without sponsorship.", "supported"),
    ("You must be authorized to work in Canada without visa sponsorship.", "Authorized to work in Canada.", "partial"),
    ("You must reside in Toronto or Halifax.", "Halifax, Canada", "supported"),
])
def test_extracted_eligibility_is_a_typed_condition(source, text, expected):
    extraction = extract_requirements_from_entities("Requirements\n" + source, {})
    document = profile(text)
    if "reside" in source:
        document["sections"][0]["fields"][0]["key"] = "location"
    result = evaluate_semantic_coverage(extraction.requirements, document, as_of=date(2026, 11, 5))
    assert result.requirements[0].status == expected


@pytest.mark.parametrize("source", [
    "Build work authorization software for clients.",
    "Support customers based in Toronto.",
    "Work authorization is not required.",
])
def test_customer_locations_and_authorization_software_are_not_personal_eligibility(source):
    extraction = extract_requirements_from_entities("Responsibilities\n" + source, {})
    assert not any(leaf.concept.canonical_id and leaf.concept.canonical_id.startswith("constraint:")
                   for requirement in extraction.requirements for leaf in leaves(requirement.expression))


def test_duration_including_examples_does_not_exclude_employment():
    assert parse_duration_allowed_sources("Two years including internships and academic projects") == [
        "internship", "academic project", "professional experience",
    ]
    assert parse_duration_allowed_sources("Two years only in internships") == ["internship"]


def test_numeric_measurements_require_bits_and_recognized_dimensions():
    assert not parse_numeric_thresholds("At least 100 MBps internet connection", "r")
    assert not parse_numeric_thresholds("At least 100 customers", "r")


def test_production_scope_is_not_proved_by_a_tool_listing_or_sandbox():
    extraction = extract_requirements_from_entities("Requirements\nExperience with Kafka in production.", {})
    for document in [profile("Kafka", "skills"), profile("Used Kafka in a sandbox.", "experience")]:
        result = evaluate_semantic_coverage(extraction.requirements, document)
        assert result.requirements[0].status != "supported"


def test_recruitment_tools_are_employer_process_but_assessing_applications_can_be_a_duty():
    source = (
        "Responsibilities\nAssess applications and recommend suitable candidates.\n"
        "These tools may help screen and assess applications and recommend potential matches based on the job description."
    )
    result = extract_requirements_from_entities(source, {})
    assert len(result.requirements) == 1
    assert result.requirements[0].source.original_text.startswith("Assess applications")


def test_subordinate_qa_methods_do_not_replace_the_known_umbrella():
    source = "Responsibilities\nSupport testing and quality assurance activities by reviewing functionality, documenting issues, and helping validate fixes."
    result = extract_requirements_from_entities(source, {})
    assert all(not (leaf.concept.canonical_id or "").startswith("scanner:duty_")
               for leaf in leaves(result.requirements[0].expression))
