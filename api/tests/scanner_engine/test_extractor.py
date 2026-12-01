from __future__ import annotations

from app.scanner.requirements import (
    AnyExpression,
    ExamplesExpression,
    MinimumYearsConstraint,
    RequirementFamily,
    RequirementImportance,
    RequirementLeaf,
)
from app.scanner.engine.classifier import FakeObligationClassifier
from app.scanner.engine.contracts import ConceptSpan, ConstraintSpan
from app.scanner.engine.extractor import Scanner2Extractor, segment

_JD = "Requirements:\n- Know Python\n- Know Docker\nNice to have:\n- Know Rust"


def _find(text: str, substring: str, occurrence: int = 0) -> int:
    start = -1
    for _ in range(occurrence + 1):
        start = text.index(substring, start + 1)
    return start


def _concept(
    jd: str,
    text: str,
    *,
    confidence: float = 0.9,
    esco_id: str | None = None,
    occurrence: int = 0,
) -> ConceptSpan:
    start = _find(jd, text, occurrence)
    return ConceptSpan(
        text=text,
        start=start,
        end=start + len(text),
        confidence=confidence,
        esco_id=esco_id,
    )


def _constraint(jd: str, text: str, kind: str, *, occurrence: int = 0) -> ConstraintSpan:
    start = _find(jd, text, occurrence)
    return ConstraintSpan(kind=kind, text=text, start=start, end=start + len(text))


def _candidate(overrides: dict[str, object] | None = None) -> dict[str, object]:
    payload: dict[str, object] = {
        "candidate_facing": True,
        "confidence": 0.9,
        "importance": RequirementImportance.REQUIRED,
        "family": RequirementFamily.TECHNICAL_SKILL,
    }
    if overrides:
        payload.update(overrides)
    return payload


def test_blank_job_fails() -> None:
    extraction = Scanner2Extractor(FakeObligationClassifier([])).extract("   ")

    assert extraction.status == "failed"
    assert extraction.requirements == []
    assert extraction.warnings == ["empty_job_description"]


def test_segment_assigns_headings() -> None:
    units = segment(_JD)

    assert [unit.text for unit in units] == ["Know Python", "Know Docker", "Know Rust"]
    assert [unit.section_heading for unit in units] == [
        "Requirements",
        "Requirements",
        "Nice to have",
    ]
    assert [unit.section_hint for unit in units] == [
        "qualifications",
        "qualifications",
        "preferences",
    ]


def test_segment_offsets_exact() -> None:
    for unit in segment(_JD):
        assert _JD[unit.start : unit.end] == unit.text


def test_single_concept_builds_one_requirement() -> None:
    jd = "Experience with Python."
    classifier = FakeObligationClassifier(
        [
            (
                "python",
                _candidate(
                    {
                        "importance": RequirementImportance.REQUIRED,
                        "concept_spans": [
                            _concept(jd, "Python", confidence=0.95, esco_id="skill-python")
                        ],
                    }
                ),
            )
        ]
    )

    extraction = Scanner2Extractor(classifier).extract(jd)

    assert extraction.status == "evaluated"
    assert len(extraction.requirements) == 1
    requirement = extraction.requirements[0]
    assert requirement.importance is RequirementImportance.REQUIRED
    assert isinstance(requirement.expression, RequirementLeaf)
    assert requirement.expression.concept.canonical_id == "skill-python"
    assert requirement.expression.confidence == 0.95
    assert requirement.concept_group_id == "skill-python"


def test_relation_any_builds_any_expression() -> None:
    jd = "Python or Rust."
    classifier = FakeObligationClassifier(
        [
            (
                "python",
                _candidate(
                    {
                        "relation_hint": "any",
                        "concept_spans": [_concept(jd, "Python"), _concept(jd, "Rust")],
                    }
                ),
            )
        ]
    )

    extraction = Scanner2Extractor(classifier).extract(jd)

    (requirement,) = extraction.requirements
    assert isinstance(requirement.expression, AnyExpression)
    assert [child.concept.name for child in requirement.expression.children] == [
        "Python",
        "Rust",
    ]


def test_relation_examples_builds_examples_expression() -> None:
    jd = "Python, Rust, Go."
    classifier = FakeObligationClassifier(
        [
            (
                "python",
                _candidate(
                    {
                        "relation_hint": "examples",
                        "concept_spans": [
                            _concept(jd, "Python"),
                            _concept(jd, "Rust"),
                            _concept(jd, "Go"),
                        ],
                    }
                ),
            )
        ]
    )

    extraction = Scanner2Extractor(classifier).extract(jd)

    (requirement,) = extraction.requirements
    expression = requirement.expression
    assert isinstance(expression, ExamplesExpression)
    assert expression.subject.concept.name == "Python"
    assert [example.concept.name for example in expression.examples] == ["Rust", "Go"]
    assert expression.min_supporting_examples == 2


def test_constraint_attaches_to_nearest_preceding_leaf() -> None:
    jd = "Kubernetes and 5+ years of experience."
    classifier = FakeObligationClassifier(
        [
            (
                "kubernetes",
                _candidate(
                    {
                        "concept_spans": [_concept(jd, "Kubernetes")],
                        "constraint_spans": [
                            _constraint(jd, "5+ years of experience", "minimum_years")
                        ],
                    }
                ),
            )
        ]
    )

    extraction = Scanner2Extractor(classifier).extract(jd)

    (requirement,) = extraction.requirements
    leaf = requirement.expression
    assert isinstance(leaf, RequirementLeaf)
    (constraint,) = leaf.constraints
    assert isinstance(constraint, MinimumYearsConstraint)
    assert constraint.years == 5.0
    assert constraint.id == "req-001-c1"


def test_invalid_classification_skipped_with_warning() -> None:
    jd = "Python required."
    bad_span = ConceptSpan(text="Python", start=100, end=106, confidence=0.9)
    classifier = FakeObligationClassifier(
        [("python", _candidate({"concept_spans": [bad_span]}))]
    )

    extraction = Scanner2Extractor(classifier).extract(jd)

    assert extraction.requirements == []
    assert extraction.warnings == ["classification_invalid:0"]


def test_non_candidate_skipped() -> None:
    jd = "We build a great company."
    classifier = FakeObligationClassifier([("company", {"candidate_facing": False})])

    extraction = Scanner2Extractor(classifier).extract(jd)

    assert extraction.requirements == []
    assert extraction.warnings == []


def test_fallback_leaf_when_no_spans() -> None:
    jd = "Build great things."
    classifier = FakeObligationClassifier([("build", _candidate())])

    extraction = Scanner2Extractor(classifier).extract(jd)

    (requirement,) = extraction.requirements
    leaf = requirement.expression
    assert isinstance(leaf, RequirementLeaf)
    assert leaf.concept.name == jd.strip()
    assert leaf.concept.canonical_id is None
    assert leaf.confidence == 0.45


def test_requirement_limit() -> None:
    jd = "Engineer Python.\nEngineer Java.\nEngineer Go."
    classifier = FakeObligationClassifier([("engineer", _candidate())])

    extraction = Scanner2Extractor(classifier, max_requirements=2).extract(jd)

    assert len(extraction.requirements) == 2
    assert extraction.status == "partial"
    assert "requirement_limit_exceeded" in extraction.warnings


def test_deterministic() -> None:
    jd = "Python or Rust."
    rules = [
        (
            "python",
            _candidate(
                {
                    "relation_hint": "any",
                    "concept_spans": [_concept(jd, "Python"), _concept(jd, "Rust")],
                }
            ),
        )
    ]

    first = Scanner2Extractor(FakeObligationClassifier(rules)).extract(jd)
    second = Scanner2Extractor(FakeObligationClassifier(rules)).extract(jd)

    assert first.model_dump_json() == second.model_dump_json()
