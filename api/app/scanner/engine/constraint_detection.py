"""Deterministic constraint-span detection from JD sentence text.

The trained classifier emits concept spans but not constraint spans.  This
module recovers typed constraint spans with source-exact offsets so the
existing validator parsers can build the constraints.

Detection is deliberately conservative: each kind produces at most one span
(the first match in the sentence), and no span is inferred from a bare number.

Kinds are detected in this order (first match per kind wins)::

    experience_duration, minimum_years, degree, certification, language,
    work_authorization, geographic, numeric

When more than four kinds match, spans are kept by cue specificity (highest
first), as documented in ``_CAP_PRIORITY``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Literal

from app.scanner.constraint_matching import (
    parse_numeric_thresholds,
    parse_work_authorization,
)
from app.scanner.engine.contracts import ConstraintSpan
from app.scanner.engine.validators import parse_duration_bounds

ConstraintKind = Literal[
    "minimum_years",
    "experience_duration",
    "degree",
    "certification",
    "language",
    "work_authorization",
    "geographic",
    "numeric",
]

_MAX_SPANS_PER_SENTENCE = 4

# Highest cue specificity first.  Used only to choose which detected spans to
# keep when a sentence yields more than ``_MAX_SPANS_PER_SENTENCE`` kinds.
_CAP_PRIORITY: tuple[ConstraintKind, ...] = (
    "degree",
    "minimum_years",
    "experience_duration",
    "certification",
    "work_authorization",
    "geographic",
    "language",
    "numeric",
)

_DETECTION_ORDER: tuple[ConstraintKind, ...] = (
    "experience_duration",
    "minimum_years",
    "degree",
    "certification",
    "language",
    "work_authorization",
    "geographic",
    "numeric",
)

_NUMBER_TOKEN = r"(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)"

# A numeric-numeric range that ends in "year(s)", e.g. "3-5 years" or
# "3 to 5 years".  Single bounds are handled by ``minimum_years`` instead.
_RANGE_DURATION_RE = re.compile(
    rf"(?<![\w.])(?P<minimum>{_NUMBER_TOKEN})\s*(?:[-–—−]|to)\s*"
    rf"(?P<maximum>{_NUMBER_TOKEN})\+?\s*years?\b",
    re.IGNORECASE,
)

# The number/"+"/"or more" through "year(s)" fragment for a single bound.
_YEARS_FRAGMENT_RE = re.compile(
    rf"(?<![\w.])(?P<number>{_NUMBER_TOKEN})(?:\s*(?:\+|or\s+more))?"
    rf"\s*[^.;!?]{{0,30}}?\byears?\b",
    re.IGNORECASE,
)

# Mirrors validators._DEGREE_PATTERNS.
_DEGREE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("doctorate", re.compile(r"\b(?:ph\.?\s?d\.?|doctorate|doctoral)\b", re.IGNORECASE)),
    ("master", re.compile(r"\bmaster(?:['’]s)?\b", re.IGNORECASE)),
    (
        "bachelor",
        re.compile(r"\b(?:bachelor(?:['’]s)?|undergraduate|b\.?\s?sc)\b", re.IGNORECASE),
    ),
    ("associate", re.compile(r"\bassociate(?:['’]s)?\b", re.IGNORECASE)),
)
_DEGREE_FOLLOW_RE = re.compile(r"\b(?:degrees?|diplomas?)\b", re.IGNORECASE)
_DEGREE_FOLLOW_WINDOW = 40

_CERTIFICATION_CUE_RE = re.compile(
    r"\b(?:certifications?|certified|certificate|licen[cs]e[ds]?|licensing)\b",
    re.IGNORECASE,
)
_CERTIFICATION_NAME_RE = re.compile(r"\b[A-Z][A-Za-z0-9.+#/−-]{1,}")
_CERTIFICATION_WINDOW = 40
_CERTIFICATION_MAX_LENGTH = 120
_CERTIFICATION_NOISE = frozenset(
    {
        "A",
        "An",
        "Ability",
        "Applicant",
        "Applicants",
        "Candidate",
        "Candidates",
        "Excellent",
        "Experience",
        "Good",
        "Knowledge",
        "Minimum",
        "Must",
        "Our",
        "Preferred",
        "Relevant",
        "Required",
        "Should",
        "Strong",
        "That",
        "The",
        "These",
        "This",
        "Those",
        "We",
        "You",
        "Your",
    }
)

_LANGUAGE_RE = re.compile(
    r"\b(?:english|french|german|spanish|portuguese|italian|dutch|mandarin|japanese|hindi)\b",
    re.IGNORECASE,
)
# A proficiency cue that sits immediately before a language, optionally with
# "knowledge"/"proficiency" and a connector such as "of" or "in".
_LANGUAGE_LEADING_RE = re.compile(
    r"(?P<cue>\b(?:fluent(?:ly)?|proficien(?:t|cy)|native|strong|bilingual|adequate|"
    r"working|spoken|written)\b(?:\s+(?:knowledge|proficiency))?)"
    r"(?:\s+(?:in|of|with))?\s*$",
    re.IGNORECASE,
)
# A proficiency cue immediately after a language, e.g. "English (fluent)".
_LANGUAGE_TRAILING_RE = re.compile(
    r"^\s*[\(\-–—:]?\s*(?P<cue>fluent(?:ly)?|proficien(?:t|cy)|native|strong|bilingual|"
    r"language\s+skills?)\b",
    re.IGNORECASE,
)

_WORK_AUTH_CUE_RE = re.compile(
    r"\b(?:authori[sz]ed|authori[sz]ation|eligible|right\s+to\s+work|"
    r"work\s+permit|visa\s+sponsorship)\b",
    re.IGNORECASE,
)
_WORK_AUTH_WINDOW = 60

_GEO_CUE_RE = re.compile(
    r"\b(?:located|based|resid(?:e|es|ing)|living)\s+in\b",
    re.IGNORECASE,
)
# Case-sensitive on purpose: the place must be capitalized.
_GEO_PLACE_RE = re.compile(
    r"\s*(?:the\s+)?(?P<place>[A-Z][\w.'’\-]*(?:\s+(?:[A-Z][\w.'’\-]*|of|the|and|or))*\b)"
)
_GEO_MAX_LENGTH = 80


def _trim_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _cap_end(text: str, start: int, end: int, limit: int) -> int:
    """Keep ``end - start`` within ``limit`` characters without splitting a word."""

    if end - start <= limit:
        return end
    capped = start + limit
    space = text.rfind(" ", start, capped)
    if space > start:
        capped = space
    return capped


def _detect_experience_duration(text: str) -> tuple[int, int] | None:
    match = _RANGE_DURATION_RE.search(text)
    if match is None:
        return None
    return match.start(), match.end()


def _detect_minimum_years(text: str) -> tuple[int, int] | None:
    bounds = parse_duration_bounds(text)
    if bounds["years"] is None:
        return None
    # A range is experience_duration, not a minimum bound.
    if bounds["min_years"] is not None or bounds["max_years"] is not None:
        return None
    match = _YEARS_FRAGMENT_RE.search(text)
    if match is None:
        return None
    return match.start(), match.end()


def _detect_degree(text: str) -> tuple[int, int] | None:
    best: tuple[int, int, re.Match[str]] | None = None
    for order, (_level, pattern) in enumerate(_DEGREE_PATTERNS):
        match = pattern.search(text)
        if match is None:
            continue
        candidate = (match.start(), order, match)
        if best is None or candidate[:2] < best[:2]:
            best = candidate
    if best is None:
        return None
    match = best[2]
    tail = text[match.end() : match.end() + _DEGREE_FOLLOW_WINDOW]
    follow = _DEGREE_FOLLOW_RE.search(tail)
    end = match.end() + follow.end() if follow is not None else match.end()
    return match.start(), end


def _detect_certification(text: str) -> tuple[int, int] | None:
    cue = _CERTIFICATION_CUE_RE.search(text)
    if cue is None:
        return None

    after_start = cue.end()
    after_end = min(len(text), cue.start() + _CERTIFICATION_MAX_LENGTH)
    after = text[after_start:after_end]
    before_start = max(0, cue.start() - _CERTIFICATION_WINDOW)
    before = text[before_start : cue.start()]

    start = cue.start()
    if not _has_certification_name(after):
        before_match = _last_certification_name(before)
        if before_match is None:
            return None
        start = before_start + before_match.start()

    end = after_end
    boundary = re.search(r"[.;!?]", text[start:end])
    if boundary is not None:
        end = start + boundary.start()
    end = _cap_end(text, start, end, _CERTIFICATION_MAX_LENGTH)
    return start, end


def _has_certification_name(fragment: str) -> bool:
    return any(
        match.group(0) not in _CERTIFICATION_NOISE
        for match in _CERTIFICATION_NAME_RE.finditer(fragment)
    )


def _last_certification_name(fragment: str) -> re.Match[str] | None:
    matches = [
        match
        for match in _CERTIFICATION_NAME_RE.finditer(fragment)
        if match.group(0) not in _CERTIFICATION_NOISE
    ]
    return matches[-1] if matches else None


def _detect_language(text: str) -> tuple[int, int] | None:
    for language in _LANGUAGE_RE.finditer(text):
        leading = _LANGUAGE_LEADING_RE.search(text[: language.start()])
        if leading is not None:
            return leading.start("cue"), language.end()
        trailing = _LANGUAGE_TRAILING_RE.search(text[language.end() :])
        if trailing is not None:
            return language.start(), language.end() + trailing.end("cue")
    return None


def _detect_work_authorization(text: str) -> tuple[int, int] | None:
    if parse_work_authorization(text, "c-detect") is None:
        return None
    cue = _WORK_AUTH_CUE_RE.search(text)
    if cue is None:
        return None
    start = cue.start()
    end = min(len(text), start + _WORK_AUTH_WINDOW)
    boundary = re.search(r"[.;!?,]", text[start:end])
    if boundary is not None:
        end = start + boundary.start()
    if end < len(text) and not text[end].isspace():
        space = text.rfind(" ", start, end)
        if space > start:
            end = space
    return start, end


def _detect_geographic(text: str) -> tuple[int, int] | None:
    cue = _GEO_CUE_RE.search(text)
    if cue is None:
        return None
    place = _GEO_PLACE_RE.match(text, cue.end())
    if place is None:
        return None
    start = cue.start()
    end = _cap_end(text, start, place.end(), _GEO_MAX_LENGTH)
    return start, end


def _detect_numeric(text: str) -> tuple[int, int] | None:
    matches = parse_numeric_thresholds(text, "c-detect")
    if not matches:
        return None
    first = matches[0]
    return first.start, first.end


_DETECTORS: dict[ConstraintKind, Callable[[str], tuple[int, int] | None]] = {
    "experience_duration": _detect_experience_duration,
    "minimum_years": _detect_minimum_years,
    "degree": _detect_degree,
    "certification": _detect_certification,
    "language": _detect_language,
    "work_authorization": _detect_work_authorization,
    "geographic": _detect_geographic,
    "numeric": _detect_numeric,
}


def detect_constraint_spans(sentence_text: str, *, sentence_start: int) -> list[ConstraintSpan]:
    """Return typed constraint spans with offsets absolute in the source JD.

    At most one span per kind is produced, and at most four spans per
    sentence.  ``parsed`` stays ``None``; the extractor's existing
    ``parse_constraint_span`` step fills it.
    """

    if not sentence_text:
        return []

    detected: dict[ConstraintKind, tuple[int, int]] = {}
    for kind in _DETECTION_ORDER:
        bounds = _DETECTORS[kind](sentence_text)
        if bounds is None:
            continue
        start, end = _trim_bounds(sentence_text, *bounds)
        if 0 <= start < end <= len(sentence_text):
            detected[kind] = (start, end)

    ordered = [kind for kind in _CAP_PRIORITY if kind in detected][:_MAX_SPANS_PER_SENTENCE]
    return [
        ConstraintSpan(
            kind=kind,
            text=sentence_text[detected[kind][0] : detected[kind][1]],
            start=sentence_start + detected[kind][0],
            end=sentence_start + detected[kind][1],
        )
        for kind in ordered
    ]


__all__ = ["detect_constraint_spans"]
