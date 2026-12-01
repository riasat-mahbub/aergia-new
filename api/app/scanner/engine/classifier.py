"""Obligation classifier seam: trained adapter (W4), deterministic fake, and conservative fallback."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import cast

from app.config import Settings
from app.scanner.requirements import RequirementFamily, RequirementImportance
from app.scanner.engine.contracts import (
    ModelDescriptor,
    ObligationClassification,
    ObligationClassifier,
    SentenceUnit,
)
from app.scanner.engine.model_registry import classifier_descriptor

_NOT_TRAINED_MESSAGE = "scanner2 obligation classifier is not trained/configured yet (wave W4)"

_FAKE_DEFAULT_CONFIDENCE = 0.9
_FAKE_OVERRIDE_KEYS = frozenset(
    {
        "candidate_facing",
        "confidence",
        "importance",
        "family",
        "concept_spans",
        "constraint_spans",
        "relation_hint",
    }
)


class FakeObligationClassifier:
    """Deterministic substring-rule classifier for downstream tests.

    ``rules`` is a sequence of ``(substring, overrides)`` pairs. Each sentence
    takes its overrides from the first rule whose substring appears in the
    case-folded sentence text, so ordering is significant.
    """

    def __init__(self, rules: Sequence[tuple[str, dict[str, object]]]) -> None:
        self._rules = tuple(rules)

    def classify(self, sentences: Sequence[SentenceUnit]) -> list[ObligationClassification]:
        classifications: list[ObligationClassification] = []
        for sentence in sentences:
            haystack = sentence.text.casefold()
            overrides: dict[str, object] | None = None
            for substring, candidate_overrides in self._rules:
                if substring.casefold() in haystack:
                    overrides = candidate_overrides
                    break

            payload: dict[str, object] = {
                "sentence": sentence,
                "candidate_facing": False,
                "confidence": _FAKE_DEFAULT_CONFIDENCE,
                "importance": RequirementImportance.UNKNOWN,
                "family": RequirementFamily.OTHER,
                "concept_spans": [],
                "constraint_spans": [],
                "relation_hint": None,
            }
            if overrides is not None:
                for key, value in overrides.items():
                    if key in _FAKE_OVERRIDE_KEYS:
                        payload[key] = value

            classifications.append(ObligationClassification.model_validate(payload))
        return classifications


class TrainedObligationClassifier:
    """Adapter scaffold for the trained obligation classifier.

    Real weights arrive in wave W4. Until then the adapter either has no
    descriptor or no loaded model, stays unavailable, and refuses to emit
    fabricated classifications.
    """

    def __init__(self, settings: Settings, *, model_loader: object | None = None) -> None:
        self._descriptor: ModelDescriptor | None = classifier_descriptor(settings)
        self.model: object | None = None
        if self._descriptor is not None and model_loader is not None:
            loader = cast(Callable[[ModelDescriptor], object], model_loader)
            self.model = loader(self._descriptor)
        self.available = self.model is not None

    @property
    def identity(self) -> str:
        if self._descriptor is None:
            return "untrained"
        return f"trained:{self._descriptor.name}@{self._descriptor.revision}"

    def classify(self, sentences: Sequence[SentenceUnit]) -> list[ObligationClassification]:
        if not self.available or self.model is None:
            raise RuntimeError(_NOT_TRAINED_MESSAGE)
        classifier = cast(ObligationClassifier, self.model)
        return classifier.classify(sentences)


class FallbackObligationClassifier:
    """Conservative placeholder: pipeline bring-up only; every obligation it
    emits is non-candidate, so downstream scoring stays empty rather than wrong.
    """

    def classify(self, sentences: Sequence[SentenceUnit]) -> list[ObligationClassification]:
        return [
            ObligationClassification(
                sentence=sentence,
                candidate_facing=False,
                confidence=0.5,
                importance=RequirementImportance.UNKNOWN,
                family=RequirementFamily.OTHER,
            )
            for sentence in sentences
        ]


__all__ = [
    "FallbackObligationClassifier",
    "FakeObligationClassifier",
    "TrainedObligationClassifier",
]
