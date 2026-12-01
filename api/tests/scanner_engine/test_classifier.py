import pytest

from app.config import Settings
from app.scanner.requirements import RequirementFamily, RequirementImportance
from app.scanner.engine.classifier import (
    FallbackObligationClassifier,
    FakeObligationClassifier,
    TrainedObligationClassifier,
)
from app.scanner.engine.contracts import ConceptSpan, SentenceUnit


def _sentence(text: str, start: int = 0) -> SentenceUnit:
    return SentenceUnit(text=text, start=start, end=start + len(text))


def test_fake_default_is_non_candidate() -> None:
    classifier = FakeObligationClassifier([])

    (classification,) = classifier.classify([_sentence("Experience with Python")])

    assert classification.candidate_facing is False
    assert classification.importance is RequirementImportance.UNKNOWN


def test_fake_first_rule_wins() -> None:
    classifier = FakeObligationClassifier(
        [
            ("python", {"family": RequirementFamily.TECHNICAL_SKILL}),
            ("kubernetes", {"family": RequirementFamily.EXPERIENCE}),
        ]
    )

    (classification,) = classifier.classify([_sentence("Python and Kubernetes experience")])

    assert classification.family is RequirementFamily.TECHNICAL_SKILL


def test_fake_order_preserved() -> None:
    sentences = [
        _sentence("Build Python services"),
        _sentence("Own Kubernetes deployments"),
        _sentence("Mentor engineers"),
    ]
    classifier = FakeObligationClassifier(
        [
            ("python", {"candidate_facing": True}),
            ("kubernetes", {"candidate_facing": True}),
        ]
    )

    classifications = classifier.classify(sentences)

    assert [classification.sentence.text for classification in classifications] == [
        sentence.text for sentence in sentences
    ]
    assert [classification.candidate_facing for classification in classifications] == [
        True,
        True,
        False,
    ]


def test_fake_spans_passthrough() -> None:
    span = ConceptSpan(
        text="Python",
        start=0,
        end=6,
        confidence=0.95,
        esco_id="skill-python",
    )
    classifier = FakeObligationClassifier([("python", {"concept_spans": [span]})])

    (classification,) = classifier.classify([_sentence("Python development")])

    assert classification.concept_spans == [span]


def test_trained_raises_until_weights() -> None:
    classifier = TrainedObligationClassifier(Settings())

    assert classifier.available is False
    assert classifier.identity == "untrained"
    with pytest.raises(RuntimeError, match="W4"):
        classifier.classify([_sentence("Experience with Python")])


def test_trained_with_loader_marks_available() -> None:
    classifier = TrainedObligationClassifier(
        Settings(
            scanner2_classifier_model="test/clf",
            scanner2_classifier_revision="abc1234",
        ),
        model_loader=lambda descriptor: object(),
    )

    assert classifier.available is True
    assert classifier.identity == "trained:test/clf@abc1234"


def test_fallback_all_non_candidate() -> None:
    classifier = FallbackObligationClassifier()

    classifications = classifier.classify(
        [
            _sentence("Experience with Python"),
            _sentence("Must be authorized to work in the EU"),
        ]
    )

    assert all(classification.candidate_facing is False for classification in classifications)
    assert all(classification.confidence == 0.5 for classification in classifications)
