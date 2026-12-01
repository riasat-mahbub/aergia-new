"""Deterministic Library-payload evidence index: narrative fields become quote-anchored sentence claims."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.scanner.engine.contracts import (
    CandidateEvidenceIndex,
    EvidenceClaim,
    EvidenceSourceInfo,
    StructuredFact,
)

NARRATIVE_KEYS: frozenset[str] = frozenset(
    {
        "description",
        "summary",
        "details",
        "achievements",
        "responsibilities",
        "findings",
        "abstract",
        "notes",
    }
)
IDENTITY_KEYS: frozenset[str] = frozenset(
    {
        "company",
        "employer",
        "position",
        "title",
        "name",
        "project",
        "institution",
        "school",
    }
)
FACT_KEYS: frozenset[str] = frozenset(
    {
        "degree",
        "credential",
        "link",
        "url",
        "tech_stack",
        "technologies",
        "skills",
        "language",
        "gpa",
        "category",
        "location",
        "start",
        "end",
        "current",
        "start_date",
        "end_date",
    }
)

_SENTENCE_BOUNDARY_RE = re.compile(r"[.!?;]+(?=\s|$)")
_LINE_RE = re.compile(r"[^\n]+")
_BULLET_MARKERS = frozenset("-*\u2022\u25aa\u2023")
_DICT_TEXT_KEYS = ("text", "content", "value", "plain_text", "insert")
_MAX_SENTENCE_LENGTH = 2000


@dataclass(frozen=True, slots=True)
class BuildResult:
    index: CandidateEvidenceIndex
    warnings: list[str]


def flatten_narrative(value: object) -> str:
    """Flatten rich-text-ish payload values into a newline-joined narrative string."""
    try:
        return _flatten(value)
    except Exception:
        return ""


def _flatten(value: object) -> str:
    if isinstance(value, str):
        return value.rstrip()
    if isinstance(value, (list, tuple)):
        parts = [part for item in value if (part := _flatten(item))]
        return "\n".join(parts)
    if isinstance(value, Mapping):
        for key in _DICT_TEXT_KEYS:
            if key not in value:
                continue
            candidate = value[key]
            if isinstance(candidate, str):
                return candidate.rstrip()
        return ""
    return ""


def split_sentences(text: str) -> list[tuple[str, int, int]]:
    """Split text into sentence spans whose slices match the sentence text exactly."""
    sentences: list[tuple[str, int, int]] = []
    for line in _LINE_RE.finditer(text):
        line_start, line_end = line.span()
        cursor = line_start
        for boundary in _SENTENCE_BOUNDARY_RE.finditer(text, line_start, line_end):
            _append_sentence(sentences, text, cursor, boundary.end())
            cursor = boundary.end()
        _append_sentence(sentences, text, cursor, line_end)
    return sentences


def _append_sentence(
    sentences: list[tuple[str, int, int]],
    text: str,
    start: int,
    end: int,
) -> None:
    while start < end and text[start].isspace():
        start += 1
    if start < end and text[start] in _BULLET_MARKERS:
        start += 1
        while start < end and text[start].isspace():
            start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if start >= end:
        return
    sentence = text[start:end]
    if len(sentence) > _MAX_SENTENCE_LENGTH:
        return
    sentences.append((sentence, start, end))


def build_evidence_index(
    entries: Sequence[Mapping[str, object]],
    *,
    max_sources: int = 500,
    max_claims: int = 5000,
) -> BuildResult:
    """Build a deterministic, quote-anchored evidence index from Library payloads."""
    warnings: list[str] = []
    sources: list[EvidenceSourceInfo] = []
    claims: list[EvidenceClaim] = []
    library_hash = library_content_hash(entries)
    stop = False

    for entry in entries:
        if stop:
            break
        entry_id = _optional_str(entry.get("id"))
        kind = _required_str(entry.get("kind"))
        payload = entry.get("payload")
        if not isinstance(payload, Sequence) or isinstance(payload, (str, bytes, bytearray)):
            payload = []

        for row_index, row in enumerate(payload):
            if stop:
                break
            if not isinstance(row, Mapping):
                continue
            identity, facts = _row_identity_and_facts(row)

            for key, value in row.items():
                if not isinstance(key, str) or key not in NARRATIVE_KEYS:
                    continue
                flat = flatten_narrative(value)
                if not flat.strip():
                    continue
                if len(sources) >= max_sources:
                    warnings.append(f"source_limit:{max_sources}")
                    stop = True
                    break

                field_path = f"{kind}.rows[{row_index}].{key}"
                source_id = _source_id(entry_id, row_index, field_path)
                sources.append(
                    EvidenceSourceInfo(
                        source_id=source_id,
                        kind=kind,
                        entry_id=entry_id,
                        row_index=row_index,
                        field_path=field_path,
                        narrative_hash=hashlib.sha256(flat.encode("utf-8")).hexdigest(),
                        identity=dict(identity),
                        facts=list(facts),
                    )
                )

                for sentence_index, (sentence, start, end) in enumerate(split_sentences(flat)):
                    if len(claims) >= max_claims:
                        warnings.append(f"claim_limit:{max_claims}")
                        stop = True
                        break
                    claims.append(
                        EvidenceClaim(
                            id=f"{source_id}#{sentence_index:04d}",
                            source_id=source_id,
                            corpus="library",
                            statement=sentence,
                            excerpt=sentence,
                            excerpt_start=start,
                            excerpt_end=end,
                            entry_id=entry_id,
                            row_index=row_index,
                            field_path=field_path,
                            section_hint=kind,
                        )
                    )
                if stop:
                    break

    return BuildResult(
        index=CandidateEvidenceIndex(
            library_hash=library_hash,
            sources=sources,
            claims=claims,
        ),
        warnings=warnings,
    )


def library_content_hash(entries: Sequence[Mapping[str, object]]) -> str:
    """Return a stable sha256 over the canonical id/kind/payload projection of entries."""
    canonical = [
        {
            "id": entry.get("id"),
            "kind": entry.get("kind"),
            "payload": entry.get("payload", []),
        }
        for entry in entries
    ]
    serialized = json.dumps(
        canonical,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _optional_str(value: object) -> str | None:
    return None if value is None else str(value)


def _required_str(value: object) -> str:
    return "unknown" if value is None else str(value)


def _is_scalar(value: object) -> bool:
    return isinstance(value, (str, int, float))


def _row_identity_and_facts(row: Mapping[str, object]) -> tuple[dict[str, str], list[StructuredFact]]:
    identity: dict[str, str] = {}
    facts: list[StructuredFact] = []
    for key, value in row.items():
        if not isinstance(key, str):
            continue
        if key in IDENTITY_KEYS:
            if _is_scalar(value):
                identity[key] = str(value)
            continue
        if key in FACT_KEYS:
            fact_value = _fact_value(value)
            if fact_value:
                facts.append(StructuredFact(key=key, value=fact_value))
    return identity, facts


def _fact_value(value: object) -> str:
    if _is_scalar(value):
        text = str(value)
    elif isinstance(value, (list, tuple)) and all(_is_scalar(item) for item in value):
        text = ", ".join(str(item) for item in value)
    else:
        return ""
    return text if text.strip() else ""


def _source_id(entry_id: str | None, row_index: int, field_path: str) -> str:
    digest = hashlib.sha1(
        f"{entry_id or ''}/{row_index}/{field_path}".encode("utf-8")
    ).hexdigest()[:16]
    return f"src:{digest}"
