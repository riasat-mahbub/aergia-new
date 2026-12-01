"""Deterministic candidate-facing segments for the lexical term inventory.

This source is intentionally more inclusive than
:func:`app.scanner.extraction.candidate_facing_segments` for non-cue sentences
that fall under qualifications, responsibilities, or preferences headings.
The lexical inventory measures literal visibility of terms, so recall of
candidate-facing text matters more than precision of obligation detection.
Boilerplate sections (benefits, about, process) still only contribute when a
sentence directly addresses the candidate through a cue phrase.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.scanner2.extractor import segment

_CANDIDATE_HINTS = frozenset({"qualifications", "responsibilities", "preferences"})
_BOILERPLATE_HINTS = frozenset({"benefits", "about", "process"})

_CUE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern)
    for pattern in (
        r"\byou (?:will|must|should|have|bring|need|are)\b",
        r"\bcandidates? (?:should|must|will|need|are|with)\b",
        r"\bthe (?:ideal|successful) candidate\b",
        r"\bwe (?:are )?(?:seeking|looking) for\b",
        r"\bmust have\b",
        r"\brequired\b",
        r"\bpreferred\b",
        r"\bexperience with\b",
        r"\bproficien(?:cy|t)\b",
        r"\bfamiliar(?:ity)? with\b",
        r"\bknowledge of\b",
    )
)


@dataclass(frozen=True, slots=True)
class LexicalSegment:
    text: str
    start: int
    end: int
    section_hint: str | None


def _has_cue(text: str) -> bool:
    folded = text.casefold()
    return any(pattern.search(folded) for pattern in _CUE_PATTERNS)


def candidate_facing_segments(source: str) -> list[LexicalSegment]:
    """Return candidate-facing sentences in deterministic source order."""

    segments: list[LexicalSegment] = []
    for sentence in segment(source):
        if not sentence.text.strip():
            continue
        cued = _has_cue(sentence.text)
        if sentence.section_hint in _CANDIDATE_HINTS:
            include = True
        elif sentence.section_hint in _BOILERPLATE_HINTS:
            # Benefits/about/process prose contributes only when it directly
            # addresses the candidate.
            include = cued
        else:
            include = cued
        if not include:
            continue
        segments.append(
            LexicalSegment(
                text=sentence.text,
                start=sentence.start,
                end=sentence.end,
                section_hint=sentence.section_hint,
            )
        )
    return segments


__all__ = ["LexicalSegment", "candidate_facing_segments"]
