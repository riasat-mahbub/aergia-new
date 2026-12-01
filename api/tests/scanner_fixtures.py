"""Deterministic scanner engine fixtures for tests that never load model weights."""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.scanner.requirements import (
    RequirementFamily,
    RequirementImportance,
)
from app.scanner.skills import SKILL_ALIASES
from app.scanner.engine.adjudication import FakeAdjudicator
from app.scanner.engine.contracts import (
    ConceptSpan,
    ObligationClassification,
    SentenceUnit,
)
from app.scanner.engine.extractor import Scanner2Extractor
from app.scanner.engine.pipeline import Scanner2Pipeline
from app.scanner.engine.retrieval import HybridRetriever

_PREFERRED_RE = re.compile(r"\b(?:preferred|nice to have|bonus|plus)\b", re.I)


def _example_spans(sentence: SentenceUnit) -> list[ConceptSpan] | None:
    """Model a "such as" list as an umbrella concept with examples."""

    marker = re.search(r"\bsuch as\b", sentence.text, re.I)
    if marker is None:
        return None
    subject_text = sentence.text[: marker.start()].strip()
    subject_match = re.search(r"(?:in|with|to|for|of)\s+(.+)$", subject_text, re.I)
    subject = (subject_match.group(1) if subject_match else subject_text).strip(" .,;:")
    examples_text = sentence.text[marker.end() :].rstrip(" .;:")
    examples = [
        part.strip(" .,;:")
        for part in re.split(r",\s*|\s+and\s+", examples_text)
        if part.strip(" .,;:")
    ]
    if not subject or not examples:
        return None
    spans: list[ConceptSpan] = []
    for phrase in (subject, *examples):
        relative = sentence.text.casefold().find(phrase.casefold())
        if relative < 0:
            return None
        spans.append(
            ConceptSpan(
                text=sentence.text[relative : relative + len(phrase)],
                start=sentence.start + relative,
                end=sentence.start + relative + len(phrase),
                confidence=0.9,
            )
        )
    return spans


def _surface_spans(sentence: SentenceUnit) -> list[ConceptSpan]:
    """Return non-overlapping known-skill surfaces found in one sentence."""

    matches: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for aliases in SKILL_ALIASES.values():
        for alias in aliases:
            if alias in seen:
                continue
            seen.add(alias)
            escaped = re.escape(alias).replace(r"\ ", r"\s+")
            pattern = re.compile(
                rf"(?<![\w+#]){escaped}(?![\w+#])",
                re.I,
            )
            for match in pattern.finditer(sentence.text):
                matches.append((match.start(), match.end(), match.group()))
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    spans: list[ConceptSpan] = []
    cursor = 0
    for start, end, surface in matches:
        if start < cursor:
            continue
        spans.append(
            ConceptSpan(
                text=surface,
                start=sentence.start + start,
                end=sentence.start + end,
                confidence=0.9,
            )
        )
        cursor = end
    return spans


class DeterministicFixtureClassifier:
    """Candidate-facing classifier driven only by the surviving skill vocabulary."""

    def classify(
        self, sentences: Sequence[SentenceUnit]
    ) -> list[ObligationClassification]:
        classifications: list[ObligationClassification] = []
        for sentence in sentences:
            example_spans = _example_spans(sentence)
            spans = example_spans or _surface_spans(sentence)
            family = (
                RequirementFamily.TECHNICAL_SKILL
                if any(span.confidence >= 0.9 for span in spans)
                else RequirementFamily.OTHER
            )
            importance = (
                RequirementImportance.PREFERRED
                if _PREFERRED_RE.search(sentence.text)
                else RequirementImportance.REQUIRED
            )
            classifications.append(
                ObligationClassification(
                    sentence=sentence,
                    candidate_facing=bool(spans),
                    confidence=0.9,
                    importance=importance,
                    family=family,
                    concept_spans=spans,
                    relation_hint="examples" if example_spans else None,
                )
            )
        return classifications


def fixture_extractor(
    extractor_version: str = "fixture-extractor-v1",
) -> Scanner2Extractor:
    return Scanner2Extractor(
        DeterministicFixtureClassifier(), extractor_version=extractor_version
    )


def fixture_pipeline(
    extractor_version: str = "fixture-extractor-v1",
) -> Scanner2Pipeline:
    return Scanner2Pipeline(
        DeterministicFixtureClassifier(),
        HybridRetriever(),
        FakeAdjudicator({}),
        extractor_version=extractor_version,
    )
