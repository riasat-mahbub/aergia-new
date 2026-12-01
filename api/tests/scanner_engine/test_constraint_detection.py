from __future__ import annotations

from app.scanner.requirements import (
    ExperienceDurationConstraint,
    MinimumYearsConstraint,
    RequirementFamily,
    RequirementImportance,
    RequirementLeaf,
)
from app.scanner.engine.classifier import FakeObligationClassifier
from app.scanner.engine.constraint_detection import detect_constraint_spans
from app.scanner.engine.contracts import ConceptSpan, ConstraintSpan
from app.scanner.engine.extractor import Scanner2Extractor

_SENTENCE_START = 100


def _find(text: str, substring: str) -> int:
    return text.index(substring)


def _concept(jd: str, text: str) -> ConceptSpan:
    start = _find(jd, text)
    return ConceptSpan(text=text, start=start, end=start + len(text), confidence=0.9)


def _constraint(jd: str, text: str, kind: str) -> ConstraintSpan:
    start = _find(jd, text)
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


def test_minimum_years_detection() -> None:
    sentence = "Candidates should have 5+ years of professional experience"

    spans = detect_constraint_spans(sentence, sentence_start=_SENTENCE_START)

    (span,) = spans
    assert span.kind == "minimum_years"
    assert span.text == "5+ years"
    assert span.start == _SENTENCE_START + sentence.index("5+ years")
    assert span.end == span.start + len(span.text)
    assert sentence[span.start - _SENTENCE_START : span.end - _SENTENCE_START] == span.text
    assert span.parsed is None


def test_range_duration_detection() -> None:
    sentence = "3-5 years of relevant experience"

    spans = detect_constraint_spans(sentence, sentence_start=_SENTENCE_START)

    (span,) = spans
    assert span.kind == "experience_duration"
    assert span.text == "3-5 years"


def test_degree_detection() -> None:
    sentence = "Bachelor's degree in Computer Science or equivalent"

    spans = detect_constraint_spans(sentence, sentence_start=_SENTENCE_START)

    (span,) = spans
    assert span.kind == "degree"
    assert span.text == "Bachelor's degree"
    assert sentence[span.start - _SENTENCE_START : span.end - _SENTENCE_START] == span.text


def test_bsc_detection() -> None:
    sentence = "B.Sc. in Software Engineering required"

    spans = detect_constraint_spans(sentence, sentence_start=_SENTENCE_START)

    (span,) = spans
    assert span.kind == "degree"
    assert "B.Sc" in span.text
    assert sentence[span.start - _SENTENCE_START : span.end - _SENTENCE_START] == span.text


def test_work_authorization_detection() -> None:
    sentence = "must be authorized to work in Canada"

    spans = detect_constraint_spans(sentence, sentence_start=_SENTENCE_START)

    (span,) = spans
    assert span.kind == "work_authorization"
    assert span.text == "authorized to work in Canada"
    assert sentence[span.start - _SENTENCE_START : span.end - _SENTENCE_START] == span.text


def test_no_false_positive_on_concept_text() -> None:
    sentence = "experience with Docker and Kubernetes"

    spans = detect_constraint_spans(sentence, sentence_start=_SENTENCE_START)

    assert spans == []


def test_extractor_attaches_detected_constraints() -> None:
    jd = "Candidates should have 5+ years of professional experience."
    classifier = FakeObligationClassifier(
        [
            (
                "candidates",
                _candidate(
                    {
                        "concept_spans": [_concept(jd, "professional experience")],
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
    assert constraint.kind == "minimum_years"
    assert constraint.years == 5.0


def test_existing_spans_win() -> None:
    jd = "5+ years of professional experience required."
    classifier = FakeObligationClassifier(
        [
            (
                "years",
                _candidate(
                    {
                        "concept_spans": [_concept(jd, "professional experience")],
                        "constraint_spans": [
                            _constraint(jd, "5+ years", "experience_duration")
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
    assert isinstance(constraint, ExperienceDurationConstraint)
    assert constraint.kind == "experience_duration"
    assert [item.kind for item in leaf.constraints] == ["experience_duration"]
