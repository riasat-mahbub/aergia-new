"""Cross-job extraction regressions for reusable concepts and source scope."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.scanner.extraction import extract_requirements_from_entities
from app.scanner.matching import evaluate_semantic_coverage
from app.scanner.requirements import (
    AllExpression,
    AnyExpression,
    DegreeConstraint,
    ExamplesExpression,
    RequirementLeaf,
)
from app.scanner.results import EvidenceStatus
from app.services.relevance_taxonomy import (
    ALIAS_TO_CANONICAL,
    RESPONSIBILITY_ALIASES,
    TAXONOMY,
    TECHNICAL_CONCEPT_ALIASES,
)


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "scanner" / "job-fit-repair"


def _walk_leaves(expression: Any) -> list[RequirementLeaf]:
    if isinstance(expression, RequirementLeaf):
        return [expression]
    if isinstance(expression, ExamplesExpression):
        return [
            *_walk_leaves(expression.subject),
            *[leaf for example in expression.examples for leaf in _walk_leaves(example)],
        ]
    return [leaf for child in expression.children for leaf in _walk_leaves(child)]


def _leaf_names(requirement: Any) -> list[str]:
    return [leaf.concept.name for leaf in _walk_leaves(requirement.expression)]


def test_abbreviations_parentheses_bullets_and_offsets_stay_in_source_scope() -> None:
    source = (
        "What You'll Do\n"
        "- Design a RAG pipeline using patterns like PEFT (e.g. LoRA, QLoRA, etc.) for tenant models.\n"
        "- Use Databricks capabilities, esp. Unity Catalog, to govern LLM outputs.\n"
        "- Document API behavior, i.e. LLM inputs and response contracts.\n"
        "- Support Python 3.11 and API v2.3 deployments.\n"
    )

    result = extract_requirements_from_entities(source, {"entities": {}})

    expected_lines = [line[2:] for line in source.splitlines()[1:]]
    requirements = result.requirements
    assert [item.source.original_text for item in requirements] == expected_lines
    for item in requirements:
        assert source[item.source.source_start : item.source.source_end] == item.source.original_text

    pattern_requirement = requirements[0]
    assert isinstance(pattern_requirement.expression, AllExpression)
    examples = next(
        node
        for node in pattern_requirement.expression.children
        if isinstance(node, ExamplesExpression)
    )
    assert all(
        leaf.modifiers.optional
        for example in examples.examples
        for leaf in _walk_leaves(example)
    )
    assert {leaf.concept.source_text for leaf in _walk_leaves(examples)} >= {"PEFT", "LoRA", "QLoRA"}
    assert {"databricks", "unity catalog"} <= set(_leaf_names(requirements[1]))


def test_multiline_parenthetical_example_remains_with_its_bullet() -> None:
    source = (
        "What You'll Do\n"
        "- Build LLM pipelines using patterns like PEFT (e.g.,\n"
        "  LoRA, QLoRA) for internal services.\n"
        "- Document deployment behavior.\n"
    )

    result = extract_requirements_from_entities(source, {"entities": {}})

    assert len(result.requirements) == 2
    first = result.requirements[0]
    assert first.source.original_text == "Build LLM pipelines using patterns like PEFT (e.g.,\n  LoRA, QLoRA) for internal services."
    assert source[first.source.source_start : first.source.source_end] == first.source.original_text
    leaves = _walk_leaves(first.expression)
    assert {"parameter-efficient fine-tuning", "LoRA", "QLoRA"} <= {
        leaf.concept.name for leaf in leaves
    }
    peft = next(leaf for leaf in leaves if leaf.concept.name == "parameter-efficient fine-tuning")
    assert peft.concept.source_text == "PEFT"


@pytest.mark.parametrize(
    ("heading", "expected_purpose"),
    [
        ("What You'll Bring", "candidate_qualifications"),
        ("What You’ll Bring", "candidate_qualifications"),
        ("What You'll Do", "candidate_responsibilities"),
        ("What You’ll Do", "candidate_responsibilities"),
    ],
)
def test_common_what_youll_headings_are_classified(heading: str, expected_purpose: str) -> None:
    source = f"{heading}\nExperience with software delivery lifecycle practices.\n"

    result = extract_requirements_from_entities(source, {"entities": {}})

    assert result.requirements
    assert result.requirements[0].source.section.purpose.value == expected_purpose


def test_reusable_concepts_normalize_held_out_wording() -> None:
    source = (
        "What You'll Do\n"
        "Convert customer goals into implementation-ready software specifications.\n"
        "Carry releases through the software delivery life cycle.\n"
        "Own hands-on technical delivery for customer-facing inventory improvements.\n"
        "Use evidence-based choices to improve product outcomes.\n"
        "Present complex technical findings to product and operations partners.\n"
    )

    result = extract_requirements_from_entities(source, {"entities": {}})
    by_source = {item.source.original_text: item for item in result.requirements}

    expected = {
        source.splitlines()[1]: "requirements translation",
        source.splitlines()[2]: "software development lifecycle",
        source.splitlines()[3]: "technical execution",
        source.splitlines()[4]: "data-driven decision making",
        source.splitlines()[5]: "communication",
    }
    for original_text, canonical in expected.items():
        requirement = by_source[original_text]
        assert canonical in _leaf_names(requirement)
        concept = next(leaf.concept for leaf in _walk_leaves(requirement.expression) if leaf.concept.name == canonical)
        assert concept.canonical_id == canonical
        assert concept.source_text

    execution_leaf = next(
        leaf for leaf in _walk_leaves(by_source[source.splitlines()[3]].expression)
        if leaf.concept.name == "technical execution"
    )
    assert "customer-facing inventory improvements" in (execution_leaf.expectation.qualifier or "")


def test_llm_patterns_keep_named_methods_distinct_and_examples_optional() -> None:
    source = (
        "What You'll Do\n"
        "Build an LLM application using retrieval-augmented generation, agentic workflows, "
        "and PEFT methods such as LoRA and QLoRA.\n"
    )

    requirement = extract_requirements_from_entities(source, {"entities": {}}).requirements[0]
    names = _leaf_names(requirement)

    assert "large language models" in names
    assert "retrieval-augmented generation" in names
    assert "agentic AI" in names
    assert "parameter-efficient fine-tuning" in names
    assert "LoRA" in names
    assert "QLoRA" in names
    assert len(set(names)) == len(names)
    assert isinstance(requirement.expression, (AllExpression, ExamplesExpression))
    example_nodes = [
        node for node in _walk_expression(requirement.expression)
        if isinstance(node, ExamplesExpression)
    ]
    assert example_nodes
    assert all(
        leaf.modifiers.optional
        for example in example_nodes
        for item in example.examples
        for leaf in _walk_leaves(item)
    )


def test_pipeline_delivery_duties_are_mandatory_siblings_of_nested_examples() -> None:
    source = (
        "What You'll Do\n"
        "Design, develop and deploy LLM based pipelines involving patterns like RAG, "
        "Agentic workflows, PEFT (e.g. LoRA, QLoRA).\n"
    )

    requirement = extract_requirements_from_entities(source, {"entities": {}}).requirements[0]
    assert isinstance(requirement.expression, AllExpression)
    top_level_leaf_names = {
        node.concept.name
        for node in requirement.expression.children
        if isinstance(node, RequirementLeaf)
    }
    assert top_level_leaf_names >= {
        "pipeline design",
        "pipeline development",
        "pipeline deployment",
    }

    example = next(
        node
        for node in _walk_expression(requirement.expression)
        if isinstance(node, ExamplesExpression)
        and isinstance(node.subject, RequirementLeaf)
        and node.subject.concept.name == "large language model pipelines"
    )
    assert example.min_supporting_examples == 2
    assert [
        item.subject.concept.name if isinstance(item, ExamplesExpression) else item.concept.name
        for item in example.examples
    ] == [
        "retrieval-augmented generation",
        "agentic AI",
        "parameter-efficient fine-tuning",
    ]
    peft_examples = next(item for item in example.examples if isinstance(item, ExamplesExpression))
    assert peft_examples.subject.concept.name == "parameter-efficient fine-tuning"
    assert [item.concept.name for item in peft_examples.examples] == ["LoRA", "QLoRA"]
    assert all(
        leaf.modifiers.optional
        for item in example.examples
        for leaf in _walk_leaves(item)
    )


def test_patterns_only_cv_skills_cannot_establish_pipeline_deployment() -> None:
    source = (
        "What You'll Do\n"
        "Design, develop and deploy LLM based pipelines involving patterns like RAG, "
        "Agentic workflows, PEFT (e.g. LoRA, QLoRA).\n"
    )
    requirement = extract_requirements_from_entities(source, {"entities": {}}).requirements[0]
    cv = {
        "sections": [{
            "id": "skills",
            "type": "skills",
            "enabled": True,
            "data": [{"id": "methods", "items": ["RAG", "LoRA", "QLoRA"]}],
        }]
    }

    result = evaluate_semantic_coverage([requirement], cv, as_of=date(2026, 10, 30))

    def evaluations(node: Any) -> list[Any]:
        return [node, *[child for item in node.children for child in evaluations(item)]]

    deployment_leaf = next(
        leaf for leaf in _walk_leaves(requirement.expression)
        if leaf.concept.name == "pipeline deployment"
    )
    deployment_result = next(
        node
        for node in evaluations(result.requirements[0].expression)
        if node.node_id == deployment_leaf.id
    )
    assert deployment_result.status is EvidenceStatus.NOT_EVIDENCED
    assert result.requirements[0].status is not EvidenceStatus.SUPPORTED


def test_scale_product_outcomes_and_execution_qualifiers_are_separate_components() -> None:
    source = (
        "Responsibilities\n"
        "Take ownership of architecture design and development of scalable and distributed software systems.\n"
        "Data driven decision making skills with focus on achieving product goals.\n"
        "Own technical execution, ensuring code quality, adherence to deadlines, and efficient resource allocation.\n"
    )

    result = extract_requirements_from_entities(source, {"entities": {}})
    by_text = {item.source.original_text: item for item in result.requirements}
    ownership = by_text[source.splitlines()[1]]
    data_decisions = by_text[source.splitlines()[2]]
    execution = by_text[source.splitlines()[3]]

    assert isinstance(ownership.expression, AllExpression)
    assert set(_leaf_names(ownership)) >= {
        "ownership",
        "architecture",
        "system scalability",
        "distributed systems",
    }
    assert isinstance(data_decisions.expression, AllExpression)
    assert set(_leaf_names(data_decisions)) >= {
        "data-driven decision making",
        "product outcomes",
    }
    assert isinstance(execution.expression, AllExpression)
    assert set(_leaf_names(execution)) >= {
        "ownership",
        "technical execution",
        "code quality",
        "deadline adherence",
        "resource allocation",
    }
    for requirement in (ownership, data_decisions, execution):
        for leaf in _walk_leaves(requirement.expression):
            if leaf.concept.name in {
                "system scalability",
                "distributed systems",
                "product outcomes",
                "deadline adherence",
                "resource allocation",
            }:
                assert leaf.expectation.qualifier == requirement.source.original_text


def _walk_expression(expression: Any) -> list[Any]:
    if isinstance(expression, RequirementLeaf):
        return [expression]
    if isinstance(expression, ExamplesExpression):
        return [expression, *_walk_expression(expression.subject), *[
            node for example in expression.examples for node in _walk_expression(example)
        ]]
    return [expression, *[node for child in expression.children for node in _walk_expression(child)]]


def test_ai_governance_and_guardrails_do_not_normalize_to_coding_assistance() -> None:
    source = (
        "What You'll Do\n"
        "Design prompt and response guardrails for AI governance while meeting responsible AI requirements.\n"
    )

    requirement = extract_requirements_from_entities(source, {"entities": {}}).requirements[0]
    names = _leaf_names(requirement)

    assert "AI-assisted development" not in names
    assert "prompt and response guardrails" in names
    assert "responsible AI" in names
    assert "AI governance" in names
    assert ALIAS_TO_CANONICAL.get("ai") is None


def test_model_integration_coding_assistance_and_governance_remain_distinct() -> None:
    source = (
        "What You'll Do\n"
        "Integrate AI models into customer-facing services.\n"
        "Use an AI coding assistant to draft tests.\n"
        "Set AI governance policies for model evaluation.\n"
        "Design prompt and response guardrails for generated outputs.\n"
    )

    requirements = extract_requirements_from_entities(source, {"entities": {}}).requirements
    by_text = {item.source.original_text: _leaf_names(item) for item in requirements}

    assert "model integration" in by_text[source.splitlines()[1]]
    assert "AI-assisted development" in by_text[source.splitlines()[2]]
    assert "AI governance" in by_text[source.splitlines()[3]]
    assert "prompt and response guardrails" in by_text[source.splitlines()[4]]
    assert all("AI-assisted development" not in names for text, names in by_text.items() if "governance" in text or "guardrails" in text)


def test_degree_fields_and_equivalent_experience_are_structured_alternatives() -> None:
    source = (
        "Qualifications\n"
        "Bachelor's degree in Computer Science, Information Systems, or Software Engineering "
        "(or equivalent professional experience).\n"
    )

    requirement = extract_requirements_from_entities(source, {"entities": {}}).requirements[0]

    assert isinstance(requirement.expression, AnyExpression)
    field_alternatives, equivalent = requirement.expression.children
    assert isinstance(field_alternatives, AnyExpression)
    assert [child.concept.name for child in field_alternatives.children] == [
        "Computer Science",
        "Information Systems",
        "Software Engineering",
    ]
    assert equivalent.concept.name == "equivalent professional experience"
    for field_leaf in _walk_leaves(field_alternatives):
        degree = next(item for item in field_leaf.constraints if isinstance(item, DegreeConstraint))
        assert degree.level == "bachelor"
        assert degree.field_of_study == field_leaf.concept.name


def test_unknown_fallback_is_retained_with_source_grounded_uncertainty() -> None:
    source = (
        "What You Bring\n"
        "Experience with geospatial telemetry orchestration across eVTOL fleet transition programs.\n"
    )

    result = extract_requirements_from_entities(source, {"entities": {}})

    assert len(result.requirements) == 1
    requirement = result.requirements[0]
    assert requirement.source.original_text == source.splitlines()[1]
    leaf = _walk_leaves(requirement.expression)[0]
    assert leaf.concept.canonical_id is None
    assert leaf.concept.confidence <= 0.30
    assert any(
        warning == f"uncertain_concept_fallback:{requirement.source.source_start}"
        for warning in result.warnings
    )


@pytest.mark.parametrize(
    ("alias", "canonical", "family"),
    [
        ("SDLC", "software development lifecycle", "responsibility"),
        ("translate business requirements into software", "requirements translation", "responsibility"),
        ("technical delivery", "technical execution", "responsibility"),
        ("data-informed decisions", "data-driven decision making", "responsibility"),
        ("communicating technical findings", "communication", "responsibility"),
        ("LLMs", "large language models", "hard_skill"),
        ("RAG", "retrieval-augmented generation", "hard_skill"),
        ("agentic workflows", "agentic AI", "hard_skill"),
        ("PEFT", "parameter-efficient fine-tuning", "hard_skill"),
        ("low-rank adaptation", "LoRA", "hard_skill"),
        ("quantized low-rank adaptation", "QLoRA", "hard_skill"),
    ],
)
def test_canonical_taxonomy_exports_reusable_matching_aliases(alias: str, canonical: str, family: str) -> None:
    assert ALIAS_TO_CANONICAL[alias.casefold()] == canonical
    assert canonical in TAXONOMY
    assert TAXONOMY[canonical][0] == family
    aliases = RESPONSIBILITY_ALIASES if family == "responsibility" else TECHNICAL_CONCEPT_ALIASES
    assert alias.casefold() in {item.casefold() for item in aliases[canonical]}


def test_captured_model_spans_compose_with_deterministic_normalization() -> None:
    job_path = FIXTURE_DIR / "job.txt"
    spans_path = FIXTURE_DIR / "model-spans.json"
    source = job_path.read_text(encoding="utf-8")
    output = json.loads(spans_path.read_text(encoding="utf-8"))
    rules_result = extract_requirements_from_entities(source, {"entities": {}})
    model_result = extract_requirements_from_entities(source, output["spans"])

    def concepts(result: Any) -> set[str]:
        return {
            leaf.concept.name
            for requirement in result.requirements
            for leaf in _walk_leaves(requirement.expression)
        }

    expected = {
        "requirements translation",
        "software development lifecycle",
        "communication",
        "retrieval-augmented generation",
        "parameter-efficient fine-tuning",
    }
    assert expected <= concepts(rules_result)
    assert expected <= concepts(model_result)
    pipeline_source = next(
        line
        for line in source.splitlines()
        if "patterns like RAG, Agentic workflows" in line
    ).strip()
    for result in (rules_result, model_result):
        requirement = next(item for item in result.requirements if item.source.original_text == pipeline_source)
        assert {
            "pipeline design",
            "pipeline development",
            "pipeline deployment",
            "large language model pipelines",
        } <= set(_leaf_names(requirement))
