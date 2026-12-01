"""Deterministic validators: verify classifier output against source text and parse typed constraints."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.scanner.constraint_matching import (
    parse_duration_allowed_sources,
    parse_numeric_thresholds,
    parse_work_authorization,
)
from app.scanner.requirements import (
    CertificationConstraint,
    Constraint,
    DegreeConstraint,
    ExperienceDurationConstraint,
    GeographicEligibilityConstraint,
    LanguageProficiencyConstraint,
    MinimumYearsConstraint,
    NumericThresholdConstraint,
)
from app.scanner.engine.contracts import ConstraintSpan, ObligationClassification

_CONFIDENCE = 0.9
_MAX_SOURCE_TEXT = 2_000

_NUMBER_WORDS = {
    "one": 1.0,
    "two": 2.0,
    "three": 3.0,
    "four": 4.0,
    "five": 5.0,
    "six": 6.0,
    "seven": 7.0,
    "eight": 8.0,
    "nine": 9.0,
    "ten": 10.0,
}
_NUMBER_TOKEN = r"(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)"
_DURATION_RE = re.compile(
    rf"(?<!\w)(?:(?P<approx>approximately|approx\.?|about|around|roughly)\s+|(?P<tilde>~)\s*)?"
    rf"(?:(?P<qualifier>at\s+least|minimum(?:\s+of)?|more\s+than|over)\s+)?"
    rf"(?P<minimum>{_NUMBER_TOKEN})"
    rf"(?:\s*(?:(?P<range>[-–—−]|to)\s*(?P<maximum>{_NUMBER_TOKEN})))?"
    rf"\s*(?P<plus>\+|or\s+more)?\s+years?\b",
    re.IGNORECASE,
)

_DEGREE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("doctorate", re.compile(r"\b(?:ph\.?\s?d\.?|doctorate|doctoral)\b", re.IGNORECASE)),
    ("master", re.compile(r"\bmaster(?:['’]s)?\b", re.IGNORECASE)),
    (
        "bachelor",
        re.compile(r"\b(?:bachelor(?:['’]s)?|undergraduate|b\.?\s?sc)\b", re.IGNORECASE),
    ),
    ("associate", re.compile(r"\bassociate(?:['’]s)?\b", re.IGNORECASE)),
)

_LANGUAGE_NAMES: dict[str, str] = {
    "english": "English",
    "french": "French",
    "german": "German",
    "spanish": "Spanish",
    "portuguese": "Portuguese",
    "italian": "Italian",
    "dutch": "Dutch",
    "mandarin": "Mandarin",
    "japanese": "Japanese",
    "hindi": "Hindi",
}

_LOCATION_CUE_RE = re.compile(
    r"\b(?:located\s+in|based\s+in|reside\s+in|residing\s+in|living\s+in)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ValidationReport:
    valid: bool
    errors: list[str]


def validate_classification(
    source_text: str,
    classification: ObligationClassification,
) -> ValidationReport:
    """Check that classifier spans point at real source text and stay coherent."""

    errors: list[str] = []
    source_length = len(source_text)

    sentence = classification.sentence
    if source_text[sentence.start : sentence.end] != sentence.text:
        errors.append("sentence_range_mismatch")

    for span in classification.concept_spans:
        if source_text[span.start : span.end] != span.text:
            errors.append(f"concept_span_mismatch:{span.start}")

    for span in classification.constraint_spans:
        if source_text[span.start : span.end] != span.text:
            errors.append(f"constraint_span_mismatch:{span.start}")

    seen_concepts: set[str] = set()
    duplicate_concept = False
    for span in classification.concept_spans:
        normalized = span.text.casefold()
        if normalized in seen_concepts:
            duplicate_concept = True
            break
        seen_concepts.add(normalized)
    if duplicate_concept:
        errors.append("duplicate_concept_span")

    if not classification.candidate_facing and (
        classification.concept_spans or classification.constraint_spans
    ):
        errors.append("non_candidate_has_spans")

    ranges = [(sentence.start, sentence.end)]
    ranges.extend((span.start, span.end) for span in classification.concept_spans)
    ranges.extend((span.start, span.end) for span in classification.constraint_spans)
    if any(start < 0 or end > source_length for start, end in ranges):
        errors.append("range_out_of_bounds")

    return ValidationReport(valid=not errors, errors=errors)


def _number_from_token(token: str) -> float:
    value = token.casefold()
    if value in _NUMBER_WORDS:
        return _NUMBER_WORDS[value]
    return float(value)


def parse_duration_bounds(text: str) -> dict[str, object]:
    """Read an explicit year bound or range without inferring a missing one."""

    bounds: dict[str, object] = {
        "years": None,
        "operator": None,
        "min_years": None,
        "max_years": None,
        "approximate": False,
    }
    match = _DURATION_RE.search(text)
    if match is None:
        return bounds

    minimum = _number_from_token(match.group("minimum"))
    maximum_token = match.group("maximum")
    approximate = bool(match.group("approx") or match.group("tilde"))

    if maximum_token is not None:
        bounds["min_years"] = minimum
        bounds["max_years"] = _number_from_token(maximum_token)
        bounds["approximate"] = approximate
        return bounds

    bounds["years"] = minimum
    bounds["approximate"] = approximate
    qualifier = (match.group("qualifier") or "").casefold()
    if qualifier in {"more than", "over"}:
        bounds["operator"] = "gt"
    elif match.group("plus") or qualifier in {"at least", "minimum", "minimum of"}:
        bounds["operator"] = "gte"
    return bounds


def _parse_minimum_years(span: ConstraintSpan, constraint_id: str) -> Constraint | None:
    bounds = parse_duration_bounds(span.text)
    years = bounds["years"]
    if years is None:
        years = bounds["min_years"]
        operator = "gte"
    else:
        operator = bounds["operator"] or "gte"
    if years is None:
        return None
    return MinimumYearsConstraint(
        id=constraint_id,
        kind="minimum_years",
        years=years,
        operator=operator,
        source_text=span.text,
        confidence=_CONFIDENCE,
    )


def _parse_experience_duration(span: ConstraintSpan, constraint_id: str) -> Constraint | None:
    bounds = parse_duration_bounds(span.text)
    min_years = bounds["min_years"]
    max_years = bounds["max_years"]
    approximate = bool(bounds["approximate"])
    if min_years is None and max_years is None:
        years = bounds["years"]
        if years is None:
            return None
        min_years = years
        max_years = years if approximate else None
    if min_years is None and max_years is None:
        return None
    return ExperienceDurationConstraint(
        id=constraint_id,
        kind="experience_duration",
        min_years=min_years,
        max_years=max_years,
        approximate=approximate,
        allowed_evidence_sources=parse_duration_allowed_sources(span.text),
        source_text=span.text,
        confidence=_CONFIDENCE,
    )


def _parse_degree(span: ConstraintSpan, constraint_id: str) -> Constraint | None:
    for level, pattern in _DEGREE_PATTERNS:
        if pattern.search(span.text):
            return DegreeConstraint(
                id=constraint_id,
                kind="degree",
                level=level,
                source_text=span.text,
                confidence=_CONFIDENCE,
            )
    return None


def _parse_certification(span: ConstraintSpan, constraint_id: str) -> Constraint | None:
    name = span.text.strip().rstrip(".")
    if not name:
        return None
    return CertificationConstraint(
        id=constraint_id,
        kind="certification",
        name=name,
        source_text=span.text,
        confidence=_CONFIDENCE,
    )


def _parse_language(span: ConstraintSpan, constraint_id: str) -> Constraint | None:
    folded = span.text.casefold()
    for name, capitalized in _LANGUAGE_NAMES.items():
        if re.search(rf"\b{re.escape(name)}\b", folded):
            return LanguageProficiencyConstraint(
                id=constraint_id,
                kind="language_proficiency",
                language=capitalized,
                level=None,
                source_text=span.text,
                confidence=_CONFIDENCE,
            )
    return None


def _parse_geographic(span: ConstraintSpan, constraint_id: str) -> Constraint | None:
    cue = _LOCATION_CUE_RE.search(span.text)
    if cue is None:
        return None
    phrase = span.text[cue.end() :].strip().rstrip(".")

    relation: str = "any"
    if re.search(r"\s+or\s+", phrase, re.IGNORECASE):
        parts = re.split(r"\s+or\s+", phrase, flags=re.IGNORECASE)
    elif re.search(r"\s+and\s+", phrase, re.IGNORECASE):
        parts = re.split(r"\s+and\s+", phrase, flags=re.IGNORECASE)
        relation = "all"
    elif "," in phrase:
        parts = phrase.split(",")
    else:
        parts = [phrase]

    locations: list[str] = []
    for part in parts:
        location = re.sub(r"^the\s+", "", part.strip(), flags=re.IGNORECASE).strip()
        location = location.rstrip(".").strip()
        if location and location not in locations:
            locations.append(location)
    if not locations:
        return None
    return GeographicEligibilityConstraint(
        id=constraint_id,
        kind="geographic_eligibility",
        locations=locations[:50],
        relation=relation,
        source_text=span.text,
        confidence=_CONFIDENCE,
    )


def _parse_numeric(span: ConstraintSpan, constraint_id: str) -> Constraint | None:
    matches = parse_numeric_thresholds(span.text, constraint_id)
    if not matches:
        return None
    match = matches[0]
    return NumericThresholdConstraint(
        id=constraint_id,
        kind="numeric_threshold",
        operator=match.constraint.operator,
        value=match.constraint.value,
        minimum=match.constraint.minimum,
        maximum=match.constraint.maximum,
        source_text=span.text[:_MAX_SOURCE_TEXT],
        confidence=_CONFIDENCE,
    )


def parse_constraint_span(
    span: ConstraintSpan,
    *,
    constraint_id: str,
) -> Constraint | None:
    """Convert one classifier constraint span into a typed constraint, or None."""

    try:
        if span.kind == "minimum_years":
            return _parse_minimum_years(span, constraint_id)
        if span.kind == "experience_duration":
            return _parse_experience_duration(span, constraint_id)
        if span.kind == "degree":
            return _parse_degree(span, constraint_id)
        if span.kind == "certification":
            return _parse_certification(span, constraint_id)
        if span.kind == "language":
            return _parse_language(span, constraint_id)
        if span.kind == "work_authorization":
            return parse_work_authorization(span.text, constraint_id)
        if span.kind == "geographic":
            return _parse_geographic(span, constraint_id)
        if span.kind == "numeric":
            return _parse_numeric(span, constraint_id)
    except ValueError:
        return None
    return None


__all__ = [
    "ValidationReport",
    "parse_constraint_span",
    "parse_duration_bounds",
    "validate_classification",
]
