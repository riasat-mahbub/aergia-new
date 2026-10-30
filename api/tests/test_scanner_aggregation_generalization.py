from __future__ import annotations

from pytest import approx

from app.scanner.aggregation import evaluate_requirement
from app.scanner.requirements import (
    AllExpression,
    AnyExpression,
    CandidateFacingKind,
    Concept,
    Expectation,
    ExpectationKind,
    ExamplesExpression,
    ExpressionModifiers,
    ExpressionNode,
    Requirement,
    RequirementFamily,
    RequirementImportance,
    RequirementLeaf,
    RequirementSource,
    SectionContext,
    SectionPurpose,
)
from app.scanner.results import (
    AnalysisStatus,
    CVLocation,
    Evidence,
    EvidenceMethod,
    EvidenceStatus,
    EvidenceStrength,
    RequirementEvaluation,
    SemanticAnalysis,
    SemanticScoreSummary,
    ScoreStatus,
)
from app.scanner.scoring import score_semantic_analysis


def _leaf(node_id: str, name: str, *, optional: bool = False) -> RequirementLeaf:
    return RequirementLeaf(
        kind="leaf",
        id=node_id,
        concept=Concept(name=name, confidence=0.95),
        expectation=Expectation(kind=ExpectationKind.PRIOR_EXPERIENCE, confidence=0.9),
        modifiers=ExpressionModifiers(optional=optional),
        confidence=0.9,
    )


def _requirement(requirement_id: str, expression: ExpressionNode) -> Requirement:
    source_text = f"Generalized requirement {requirement_id}"
    return Requirement(
        id=requirement_id,
        source=RequirementSource(
            original_text=source_text,
            source_start=0,
            source_end=len(source_text),
            section=SectionContext(
                title="Qualifications",
                purpose=SectionPurpose.CANDIDATE_QUALIFICATIONS,
                confidence=0.95,
            ),
            extraction_confidence=0.95,
            extractor_version="generalization-test",
        ),
        importance=RequirementImportance.REQUIRED,
        family=RequirementFamily.TECHNICAL_SKILL,
        weight=1.0,
        expression=expression,
        classification=CandidateFacingKind.CANDIDATE_REQUIREMENT,
    )


def _evidence(node_id: str, status: EvidenceStatus) -> Evidence:
    return Evidence(
        id=f"ev-{node_id}-1",
        locations=[
            CVLocation(
                field_path=f"experience[0].{node_id}",
                excerpt=f"Evidence associated with {node_id}.",
            )
        ],
        concept_status=status,
        expectation_status=status,
        confidence=0.9,
        method=EvidenceMethod.HUMAN_ANNOTATION,
        strength=(
            EvidenceStrength.DIRECT_DEMONSTRATION
            if status is EvidenceStatus.SUPPORTED
            else EvidenceStrength.UNSUPPORTED
        ),
    )


def _evaluate(
    requirement: Requirement,
    statuses: dict[str, EvidenceStatus],
) -> tuple[RequirementEvaluation, list[Evidence]]:
    evidence_by_node: dict[str, list[Evidence]] = {}
    unverifiable_node_ids: set[str] = set()
    for node_id, status in statuses.items():
        if status is EvidenceStatus.UNVERIFIABLE:
            unverifiable_node_ids.add(node_id)
        elif status is not EvidenceStatus.NOT_EVIDENCED:
            evidence_by_node[node_id] = [_evidence(node_id, status)]
    return (
        evaluate_requirement(
            requirement,
            evidence_by_node,
            unverifiable_node_ids=unverifiable_node_ids,
        ),
        [item for items in evidence_by_node.values() for item in items],
    )


def _score(
    requirements: list[Requirement],
    evaluations: list[RequirementEvaluation],
    evidence: list[Evidence],
) -> SemanticScoreSummary:
    analysis = SemanticAnalysis(
        status=AnalysisStatus.EVALUATED,
        requirements=evaluations,
        evidence=evidence,
    )
    return score_semantic_analysis(analysis, requirements)


def test_all_keeps_supported_missing_and_unverifiable_components_distinct() -> None:
    compound = AllExpression(
        kind="all",
        id="delivery-capabilities",
        confidence=0.9,
        children=[
            _leaf("business-translation", "business needs translation"),
            _leaf("production-deployment", "production deployment"),
            _leaf("model-evaluation", "model evaluation"),
        ],
    )
    compound_requirement = _requirement("delivery-capabilities", compound)
    separate_supported = _requirement("separate-skill", _leaf("python", "Python"))
    compound_evaluation, compound_evidence = _evaluate(
        compound_requirement,
        {
            "business-translation": EvidenceStatus.SUPPORTED,
            "model-evaluation": EvidenceStatus.UNVERIFIABLE,
        },
    )
    supported_evaluation, supported_evidence = _evaluate(
        separate_supported,
        {"python": EvidenceStatus.SUPPORTED},
    )

    assert compound_evaluation.status is EvidenceStatus.PARTIAL
    assert compound_evaluation.expression.mandatory_total == 3
    assert compound_evaluation.expression.mandatory_supported == 1
    assert [child.status for child in compound_evaluation.expression.children] == [
        EvidenceStatus.SUPPORTED,
        EvidenceStatus.NOT_EVIDENCED,
        EvidenceStatus.UNVERIFIABLE,
    ]
    assert compound_evaluation.expression.evidence_ids == [
        "ev-business-translation-1",
    ]
    assert [item.id for item in compound_evidence] == ["ev-business-translation-1"]
    assert compound_evaluation.expression.children[-1].evidence_ids == []

    summary = _score(
        [compound_requirement, separate_supported],
        [compound_evaluation, supported_evaluation],
        [*compound_evidence, *supported_evidence],
    )

    assert summary.status is ScoreStatus.AVAILABLE
    assert summary.job_fit == approx(0.8)
    assert summary.evidence_scorable_fraction == approx(5 / 6)
    assert summary.partial_requirement_count == 1
    assert summary.supported_requirement_count == 1
    assert summary.not_evidenced_requirement_count == 0
    assert summary.unverifiable_requirement_count == 0
    assert summary.unverifiable_component_count == 1


def test_supported_and_unverifiable_all_siblings_are_partial_without_fake_evidence() -> None:
    compound = AllExpression(
        kind="all",
        id="known-and-unknown-delivery",
        confidence=0.7,
        children=[
            _leaf("supported-delivery", "supported delivery capability"),
            _leaf("unassessable-delivery", "unassessable delivery capability"),
        ],
    )
    requirement = _requirement("known-and-unknown-delivery", compound)
    evaluation, evidence = _evaluate(
        requirement,
        {
            "supported-delivery": EvidenceStatus.SUPPORTED,
            "unassessable-delivery": EvidenceStatus.UNVERIFIABLE,
        },
    )

    summary = _score([requirement], [evaluation], evidence)

    assert evaluation.status is EvidenceStatus.PARTIAL
    assert evaluation.expression.mandatory_total == 2
    assert evaluation.expression.mandatory_supported == 1
    assert evaluation.expression.evidence_ids == ["ev-supported-delivery-1"]
    assert evidence == [_evidence("supported-delivery", EvidenceStatus.SUPPORTED)]
    assert evaluation.expression.children[1].status is EvidenceStatus.UNVERIFIABLE
    assert evaluation.expression.children[1].evidence_ids == []
    assert summary.status is ScoreStatus.INSUFFICIENT_SCORABLE_EVIDENCE
    assert summary.job_fit is None
    assert summary.evidence_scorable_fraction == 0.5
    assert summary.unverifiable_requirement_count == 0
    assert summary.unverifiable_component_count == 1


def test_real_leaf_evidence_takes_precedence_over_unverifiable_marker() -> None:
    leaf = _leaf("recognized-concept", "recognized concept")
    requirement = _requirement("recognized-concept", leaf)
    evidence = _evidence(leaf.id, EvidenceStatus.SUPPORTED)

    evaluation = evaluate_requirement(
        requirement,
        {leaf.id: [evidence]},
        unverifiable_node_ids={leaf.id},
    )

    assert evaluation.status is EvidenceStatus.SUPPORTED
    assert evaluation.expression.evidence_ids == [evidence.id]


def test_all_unknown_components_make_the_requirement_unverifiable() -> None:
    compound = AllExpression(
        kind="all",
        id="unknown-delivery-capabilities",
        confidence=0.4,
        children=[
            _leaf("pipeline-design", "pipeline design"),
            _leaf("deployment", "deployment"),
        ],
    )
    requirement = _requirement("unknown-delivery", compound)
    evaluation, evidence = _evaluate(
        requirement,
        {
            "pipeline-design": EvidenceStatus.UNVERIFIABLE,
            "deployment": EvidenceStatus.UNVERIFIABLE,
        },
    )

    summary = _score([requirement], [evaluation], evidence)

    assert evaluation.status is EvidenceStatus.UNVERIFIABLE
    assert evidence == []
    assert evaluation.expression.evidence_ids == []
    assert evaluation.expression.mandatory_total == 2
    assert evaluation.expression.mandatory_supported == 0
    assert summary.status is ScoreStatus.INSUFFICIENT_SCORABLE_EVIDENCE
    assert summary.job_fit is None
    assert summary.evidence_scorable_fraction == 0.0
    assert summary.unverifiable_requirement_count == 1
    assert summary.unverifiable_component_count == 2


def test_any_preserves_a_valid_alternative_without_hiding_unknown_choice() -> None:
    alternatives = AnyExpression(
        kind="any",
        id="degree-or-equivalent-experience",
        confidence=0.9,
        children=[
            _leaf("degree", "relevant degree"),
            _leaf("equivalent-experience", "equivalent experience"),
        ],
    )
    requirement = _requirement("qualification-alternative", alternatives)
    unknown_evaluation, unknown_evidence = _evaluate(
        requirement,
        {"degree": EvidenceStatus.UNVERIFIABLE},
    )

    assert unknown_evaluation.status is EvidenceStatus.UNVERIFIABLE
    assert unknown_evidence == []
    assert [child.status for child in unknown_evaluation.expression.children] == [
        EvidenceStatus.UNVERIFIABLE,
        EvidenceStatus.NOT_EVIDENCED,
    ]
    unresolved = _score([requirement], [unknown_evaluation], unknown_evidence)
    assert unresolved.status is ScoreStatus.INSUFFICIENT_SCORABLE_EVIDENCE
    assert unresolved.evidence_scorable_fraction == 0.5
    assert unresolved.unverifiable_requirement_count == 1
    assert unresolved.unverifiable_component_count == 1

    supported_evaluation, supported_evidence = _evaluate(
        requirement,
        {
            "degree": EvidenceStatus.UNVERIFIABLE,
            "equivalent-experience": EvidenceStatus.SUPPORTED,
        },
    )
    supported = _score([requirement], [supported_evaluation], supported_evidence)
    assert supported_evaluation.status is EvidenceStatus.SUPPORTED
    assert supported.status is ScoreStatus.AVAILABLE
    assert supported.job_fit == 1.0
    assert supported.evidence_scorable_fraction == 1.0
    assert supported.unverifiable_component_count == 1


def test_examples_supports_a_simple_umbrella_from_enough_actual_examples() -> None:
    expression = ExamplesExpression(
        kind="examples",
        id="team-rituals",
        subject=_leaf("team-rituals-subject", "team rituals"),
        examples=[
            _leaf("standups", "standups", optional=True),
            _leaf("demos", "demos", optional=True),
            _leaf("retrospectives", "retrospectives", optional=True),
        ],
        min_supporting_examples=2,
        confidence=0.9,
    )
    requirement = _requirement("team-rituals", expression)
    evaluation, evidence = _evaluate(
        requirement,
        {
            "standups": EvidenceStatus.SUPPORTED,
            "demos": EvidenceStatus.SUPPORTED,
        },
    )

    summary = _score([requirement], [evaluation], evidence)

    assert evaluation.status is EvidenceStatus.SUPPORTED
    assert evaluation.expression.mandatory_total == 1
    assert evaluation.expression.mandatory_supported == 1
    assert [child.status for child in evaluation.expression.children] == [
        EvidenceStatus.NOT_EVIDENCED,
        EvidenceStatus.SUPPORTED,
        EvidenceStatus.SUPPORTED,
        EvidenceStatus.NOT_EVIDENCED,
    ]
    assert summary.job_fit == 1.0
    assert summary.evidence_scorable_fraction == 1.0
    assert summary.unverifiable_component_count == 0


def test_examples_can_establish_subject_but_not_unrelated_delivery_siblings() -> None:
    examples = ExamplesExpression(
        kind="examples",
        id="llm-methods",
        subject=_leaf("llm-methods-subject", "LLM delivery methods"),
        examples=[
            _leaf("rag", "retrieval-augmented generation", optional=True),
            _leaf("lora", "LoRA fine-tuning", optional=True),
        ],
        min_supporting_examples=1,
        confidence=0.9,
    )
    requirement_tree = AllExpression(
        kind="all",
        id="llm-delivery-requirement",
        confidence=0.9,
        children=[
            examples,
            _leaf("pipeline-design", "LLM pipeline design"),
            _leaf("production-deployment", "production deployment"),
            _leaf("quality-evaluation", "model quality evaluation"),
            _leaf("responsible-ai-governance", "responsible AI governance"),
        ],
    )
    requirement = _requirement("llm-delivery", requirement_tree)
    evaluation, evidence = _evaluate(requirement, {"rag": EvidenceStatus.SUPPORTED})

    assert evaluation.status is EvidenceStatus.PARTIAL
    assert evaluation.expression.mandatory_total == 5
    assert evaluation.expression.mandatory_supported == 1
    examples_result, *duty_results = evaluation.expression.children
    assert examples_result.status is EvidenceStatus.SUPPORTED
    assert examples_result.mandatory_total == 1
    assert examples_result.mandatory_supported == 1
    assert [child.status for child in examples_result.children] == [
        EvidenceStatus.NOT_EVIDENCED,
        EvidenceStatus.SUPPORTED,
        EvidenceStatus.NOT_EVIDENCED,
    ]
    assert all(result.status is EvidenceStatus.NOT_EVIDENCED for result in duty_results)
    assert all(result.evidence_ids == [] for result in duty_results)

    summary = _score([requirement], [evaluation], evidence)
    assert summary.status is ScoreStatus.AVAILABLE
    assert summary.job_fit == approx(0.2)
    assert summary.evidence_scorable_fraction == 1.0
    assert summary.partial_requirement_count == 1
    assert summary.not_evidenced_requirement_count == 0
    assert summary.unverifiable_component_count == 0
