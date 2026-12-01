"""Scanner engine extraction: deterministic segmentation, injected classification, validation, typed assembly."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from app.scanner.requirements import (
    AllExpression,
    AnyExpression,
    CandidateFacingKind,
    CandidateFacingSignal,
    CandidateSignalKind,
    CandidateSignalPolarity,
    Concept,
    ExamplesExpression,
    Expectation,
    ExpectationKind,
    Requirement,
    RequirementExtraction,
    RequirementLeaf,
    RequirementSource,
    SectionContext,
    SectionPurpose,
)
from app.scanner.engine.constraint_detection import detect_constraint_spans
from app.scanner.engine.contracts import (
    ObligationClassification,
    ObligationClassifier,
    SentenceUnit,
)
from app.scanner.engine.evidence_index import split_sentences
from app.scanner.engine.validators import parse_constraint_span, validate_classification

_HEADING_HINTS: dict[str, str] = {
    "requirement": "qualifications",
    "qualification": "qualifications",
    "must have": "qualifications",
    "skill": "qualifications",
    "responsibilit": "responsibilities",
    "duties": "responsibilities",
    "what you": "responsibilities",
    "role": "responsibilities",
    "prefer": "preferences",
    "nice to have": "preferences",
    "bonus": "preferences",
    "benefit": "benefits",
    "perk": "benefits",
    "about": "about",
    "company": "about",
    "who we": "about",
    "apply": "process",
    "process": "process",
}

_BULLET_MARKERS = frozenset("-*\u2022\u25aa\u2023")
_TERMINAL_PUNCTUATION = (".", "!", "?", ";")
_MAX_HEADING_WORDS = 12
_MAX_WARNINGS = 100
_MAX_REQUIREMENTS = 100


def _heading_hint(text: str) -> str | None:
    folded = text.casefold()
    for marker, hint in _HEADING_HINTS.items():
        if marker in folded:
            return hint
    return None


def _is_uppercase_word(word: str) -> bool:
    if word[0].isupper():
        return True
    return len(word) >= 3 and word.isupper()


def _is_heading(line: str) -> bool:
    if line[0] in _BULLET_MARKERS:
        return False
    words = line.split()
    if not words or len(words) > _MAX_HEADING_WORDS:
        return False
    if line.endswith(":"):
        return True
    if line.endswith(_TERMINAL_PUNCTUATION):
        return False
    alphabetic = [word for word in words if any(char.isalpha() for char in word)]
    if not alphabetic:
        return False
    uppercase = sum(1 for word in alphabetic if _is_uppercase_word(word))
    return uppercase / len(alphabetic) >= 0.6


def segment(text: str) -> list[SentenceUnit]:
    """Split raw JD text into sentence units carrying their nearest heading."""

    units: list[SentenceUnit] = []
    current_heading: str | None = None
    current_hint: str | None = None
    offset = 0

    for raw_line in text.splitlines(keepends=True):
        line_start = offset
        offset += len(raw_line)
        stripped = raw_line.strip()
        if not stripped:
            continue
        if _is_heading(stripped):
            heading = stripped[:-1].strip() if stripped.endswith(":") else stripped
            current_heading = heading
            current_hint = _heading_hint(heading)
            continue
        for sentence, relative_start, relative_end in split_sentences(raw_line):
            units.append(
                SentenceUnit(
                    text=sentence,
                    start=line_start + relative_start,
                    end=line_start + relative_end,
                    section_heading=current_heading,
                    section_hint=current_hint,
                )
            )
    return units


def _cap_warnings(warnings: list[str]) -> list[str]:
    if len(warnings) <= _MAX_WARNINGS:
        return warnings
    return [*warnings[: _MAX_WARNINGS - 1], "warnings_truncated"]


def _nearest_leaf(leaves: Sequence[RequirementLeaf], position: int) -> RequirementLeaf:
    best: RequirementLeaf | None = None
    for leaf in leaves:
        if leaf.source_start is None or leaf.source_end is None:
            continue
        if leaf.source_end > position:
            continue
        if best is None or leaf.source_end > (best.source_end or 0):
            best = leaf
    return best if best is not None else leaves[0]


def _build_expression(
    req_id: str,
    leaves: Sequence[RequirementLeaf],
    classification: ObligationClassification,
) -> RequirementLeaf | AllExpression | AnyExpression | ExamplesExpression:
    if len(leaves) == 1:
        return leaves[0]
    relation = classification.relation_hint
    if relation == "any":
        return AnyExpression(
            id=f"{req_id}-x",
            kind="any",
            children=list(leaves),
            confidence=classification.confidence,
        )
    if relation == "examples":
        return ExamplesExpression(
            id=f"{req_id}-x",
            kind="examples",
            subject=leaves[0],
            examples=list(leaves[1:]),
            min_supporting_examples=min(2, max(1, len(leaves) - 1)),
            confidence=classification.confidence,
        )
    return AllExpression(
        id=f"{req_id}-x",
        kind="all",
        children=list(leaves),
        confidence=classification.confidence,
    )


class Scanner2Extractor:
    def __init__(
        self,
        classifier: ObligationClassifier,
        *,
        extractor_version: str | None = None,
        max_requirements: int = 100,
    ) -> None:
        self._classifier = classifier
        self._extractor_version = (
            "scanner2-extractor-v1" if extractor_version is None else extractor_version
        )
        self._max_requirements = max(0, min(max_requirements, _MAX_REQUIREMENTS))

    def extract(self, job_description: str) -> RequirementExtraction:
        source_hash = hashlib.sha256(job_description.encode("utf-8")).hexdigest()
        if not job_description.strip():
            return RequirementExtraction(
                status="failed",
                source_hash=source_hash,
                extractor_version=self._extractor_version,
                requirements=[],
                warnings=["empty_job_description"],
            )

        sentences = segment(job_description)
        classifications = self._classifier.classify(sentences)
        requirements: list[Requirement] = []
        warnings: list[str] = []
        limit_hit = False

        for classification in classifications:
            report = validate_classification(job_description, classification)
            if report.errors:
                warnings.append(f"classification_invalid:{classification.sentence.start}")
                continue
            if not classification.candidate_facing:
                continue
            if len(requirements) >= self._max_requirements:
                warnings.append("requirement_limit_exceeded")
                limit_hit = True
                break
            requirement = self._build_requirement(classification, len(requirements) + 1, warnings)
            if requirement is not None:
                requirements.append(requirement)

        return RequirementExtraction(
            status="partial" if limit_hit else "evaluated",
            source_hash=source_hash,
            extractor_version=self._extractor_version,
            requirements=requirements,
            warnings=_cap_warnings(warnings),
        )

    def _build_requirement(
        self,
        classification: ObligationClassification,
        count: int,
        warnings: list[str],
    ) -> Requirement | None:
        sentence = classification.sentence
        req_id = f"req-{count:03d}"
        leaves: list[RequirementLeaf] = []

        for index, span in enumerate(classification.concept_spans, start=1):
            name = span.text.strip()
            if not name:
                warnings.append(f"concept_invalid:{span.start}")
                continue
            leaves.append(
                RequirementLeaf(
                    id=f"{req_id}-l{index}",
                    kind="leaf",
                    concept=Concept(
                        name=name,
                        canonical_id=span.esco_id,
                        family=classification.family.value,
                        source_text=span.text,
                        confidence=span.confidence,
                    ),
                    expectation=Expectation(
                        kind=ExpectationKind.PRACTICAL_USE,
                        qualifier=None,
                        source_text=sentence.text[:2000],
                        confidence=classification.confidence,
                    ),
                    constraints=[],
                    confidence=span.confidence,
                    source_start=span.start,
                    source_end=span.end,
                )
            )

        if not leaves:
            fallback_name = sentence.text.strip()[:300]
            if not fallback_name:
                warnings.append(f"empty_fallback:{sentence.start}")
                return None
            leaves.append(
                RequirementLeaf(
                    id=f"{req_id}-l1",
                    kind="leaf",
                    concept=Concept(
                        name=fallback_name,
                        canonical_id=None,
                        family=classification.family.value,
                        source_text=sentence.text[:2000],
                        confidence=0.45,
                    ),
                    expectation=Expectation(
                        kind=ExpectationKind.PRACTICAL_USE,
                        qualifier=None,
                        source_text=sentence.text[:2000],
                        confidence=classification.confidence,
                    ),
                    constraints=[],
                    confidence=0.45,
                    source_start=sentence.start,
                    source_end=sentence.end,
                )
            )

        # Classifier/teacher spans always win. Deterministic detection only
        # fills the empty case for candidate-facing classifications.
        constraint_spans = classification.constraint_spans
        if classification.candidate_facing and not constraint_spans:
            constraint_spans = detect_constraint_spans(
                sentence.text, sentence_start=sentence.start
            )

        for constraint_index, span in enumerate(constraint_spans, start=1):
            parsed = parse_constraint_span(span, constraint_id=f"{req_id}-c{constraint_index}")
            if parsed is None:
                warnings.append(f"constraint_unparsed:{span.start}")
                continue
            _nearest_leaf(leaves, span.start).constraints.append(parsed)

        expression = _build_expression(req_id, leaves, classification)
        concept_group_id = (
            leaves[0].concept.canonical_id if len(leaves) == 1 and leaves[0].concept.canonical_id else None
        )
        return Requirement(
            id=req_id,
            source=RequirementSource(
                original_text=sentence.text,
                source_start=sentence.start,
                source_end=sentence.end,
                section=SectionContext(
                    title=sentence.section_heading,
                    purpose=SectionPurpose.UNKNOWN,
                    confidence=0.5,
                ),
                candidate_signals=[
                    CandidateFacingSignal(
                        kind=CandidateSignalKind.SENTENCE_CLASSIFIER,
                        polarity=CandidateSignalPolarity.SUPPORTS,
                        confidence=classification.confidence,
                    )
                ],
                extraction_confidence=classification.confidence,
                extractor_version=self._extractor_version,
            ),
            importance=classification.importance,
            importance_confidence=classification.confidence,
            family=classification.family,
            weight=1.0,
            expression=expression,
            classification=CandidateFacingKind.CANDIDATE_REQUIREMENT,
            concept_group_id=concept_group_id,
        )


__all__ = ["Scanner2Extractor", "_HEADING_HINTS", "segment"]
