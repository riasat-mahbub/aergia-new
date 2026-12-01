"""Validate teacher-produced sentence labels against exported JD sentence data.

This CLI is the mechanical gate between an LLM labeling run and the scanner2
corpus. It never trusts the label file: every concept and constraint span must
match the source JD text at the recorded offsets, enum values must be real
``RequirementImportance`` / ``RequirementFamily`` members, and unparsed
high-signal constraints are rejected.

Accepted items are passed through unchanged, so the original teacher output
stays the corpus record of truth.

Usage, from ``api/``:

    python scripts/validate_sentence_labels.py \
        --labels data/scanner2_corpus/labels_train.json \
        --sentences data/scanner2_corpus/jd_sentences_train.json \
        --texts data/scanner2_corpus/jd_texts_train.json \
        --out data/scanner2_corpus/labels_train.accepted.json \
        --report data/scanner2_corpus/labels_train.report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

API_ROOT = Path(__file__).resolve().parents[1]

CORPUS_VERSION = "scanner2-corpus-v1"
LABELS_KIND = "sentence_labels"

_CONSTRAINT_KINDS_REQUIRING_PARSE = frozenset(
    {"minimum_years", "experience_duration", "degree"}
)


class _SpanTextNotFound(Exception):
    """Raised when a text-only span does not occur inside its sentence."""


def _casefold_with_origin(value: str) -> tuple[str, list[int]]:
    """Casefold ``value`` and record the source index of each folded character."""

    folded_parts: list[str] = []
    origins: list[int] = []
    for index, char in enumerate(value):
        folded = char.casefold()
        folded_parts.append(folded)
        origins.extend([index] * len(folded))
    return "".join(folded_parts), origins


def _resolve_span_offsets(
    text: str,
    sentence_start: int,
    sentence_end: int,
    full_text: str,
) -> tuple[str, int, int]:
    """Locate ``text`` inside the sentence range and return ``(text, start, end)``."""

    stripped = text.strip()
    if not stripped:
        raise _SpanTextNotFound

    window = full_text[sentence_start:sentence_end]
    index = window.find(stripped)
    if index >= 0:
        return stripped, sentence_start + index, sentence_start + index + len(stripped)

    folded_window, origins = _casefold_with_origin(window)
    folded_text = stripped.casefold()
    folded_index = folded_window.find(folded_text)
    if folded_index < 0:
        raise _SpanTextNotFound

    start = sentence_start + origins[folded_index]
    end = sentence_start + origins[folded_index + len(folded_text) - 1] + 1
    return stripped, start, end


def _load_dependencies() -> SimpleNamespace:
    """Import scanner2 contracts and validators after making the api root importable."""

    if str(API_ROOT) not in sys.path:
        sys.path.insert(0, str(API_ROOT))

    from app.scanner.requirements import RequirementFamily, RequirementImportance
    from app.scanner.engine.contracts import (
        ConceptSpan,
        ConstraintSpan,
        ObligationClassification,
        SentenceUnit,
    )
    from app.scanner.engine.validators import parse_constraint_span, validate_classification

    return SimpleNamespace(
        RequirementFamily=RequirementFamily,
        RequirementImportance=RequirementImportance,
        ConceptSpan=ConceptSpan,
        ConstraintSpan=ConstraintSpan,
        ObligationClassification=ObligationClassification,
        SentenceUnit=SentenceUnit,
        parse_constraint_span=parse_constraint_span,
        validate_classification=validate_classification,
    )


def load_json(path: str | Path) -> Any:
    """Read UTF-8 JSON from ``path``."""

    return json.loads(Path(path).read_text(encoding="utf-8"))


def extract_items(payload: object) -> list[Any]:
    """Accept either a bare item list or an envelope with an ``items`` list."""

    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        items = payload.get("items")
        if isinstance(items, list):
            return items
    raise ValueError("labels/sentences/texts payload must be a list or an object with an items list")


def _sentence_unit(sentence_item: dict[str, Any], deps: SimpleNamespace) -> Any:
    return deps.SentenceUnit(
        text=sentence_item["sentence"],
        start=sentence_item["start"],
        end=sentence_item["end"],
        section_heading=sentence_item.get("section_heading"),
        section_hint=sentence_item.get("section_hint"),
    )


def _fill_text_only_offsets(
    span: dict[str, Any],
    sentence_start: int,
    sentence_end: int,
    full_text: str,
) -> tuple[str, int, int]:
    """Compute and record offsets for a span that omits ``start``/``end``."""

    text, start, end = _resolve_span_offsets(
        span["text"], sentence_start, sentence_end, full_text
    )
    span["text"] = text
    span["start"] = start
    span["end"] = end
    return text, start, end


def _concept_spans(
    raw_spans: object,
    deps: SimpleNamespace,
    sentence_start: int,
    sentence_end: int,
    full_text: str,
    default_confidence: float,
) -> list[Any]:
    spans = []
    for span in raw_spans or []:
        start = span.get("start")
        end = span.get("end")
        text = span["text"]
        if start is None or end is None:
            text, start, end = _fill_text_only_offsets(
                span, sentence_start, sentence_end, full_text
            )
        confidence = span.get("confidence")
        if confidence is None:
            confidence = default_confidence
            span["confidence"] = confidence
        spans.append(
            deps.ConceptSpan(
                text=text,
                start=start,
                end=end,
                confidence=confidence,
                esco_id=span.get("esco_id"),
                esco_label=span.get("esco_label"),
            )
        )
    return spans


def _constraint_spans(
    raw_spans: object,
    deps: SimpleNamespace,
    sentence_start: int,
    sentence_end: int,
    full_text: str,
    default_confidence: float,
) -> list[Any]:
    spans = []
    for span in raw_spans or []:
        start = span.get("start")
        end = span.get("end")
        text = span["text"]
        if start is None or end is None:
            text, start, end = _fill_text_only_offsets(
                span, sentence_start, sentence_end, full_text
            )
        if span.get("confidence") is None:
            span["confidence"] = default_confidence
        spans.append(
            deps.ConstraintSpan(
                kind=span["kind"],
                text=text,
                start=start,
                end=end,
            )
        )
    return spans


def evaluate_item(
    item: object,
    sentences_by_id: dict[str, dict[str, Any]],
    texts_by_jd: dict[int, str],
    deps: SimpleNamespace,
) -> str | None:
    """Return ``None`` for an accepted item or the rejection code for a bad one."""

    if not isinstance(item, dict):
        return "invalid_item"

    sentence_item = sentences_by_id.get(item.get("id"))
    if sentence_item is None:
        return "unknown_id"

    full_text = texts_by_jd.get(sentence_item.get("jd_index"))
    if full_text is None:
        return "missing_jd_text"

    if "importance" not in item or "family" not in item:
        return "invalid_label"
    try:
        importance = deps.RequirementImportance(item["importance"])
        family = deps.RequirementFamily(item["family"])
    except ValueError:
        return "invalid_enum"

    try:
        parent_confidence = item.get("confidence")
        if parent_confidence is None:
            parent_confidence = 0.5
        classification = deps.ObligationClassification(
            sentence=_sentence_unit(sentence_item, deps),
            candidate_facing=item["candidate_facing"],
            confidence=item["confidence"],
            importance=importance,
            family=family,
            concept_spans=_concept_spans(
                item.get("concept_spans"),
                deps,
                sentence_item["start"],
                sentence_item["end"],
                full_text,
                parent_confidence,
            ),
            constraint_spans=_constraint_spans(
                item.get("constraint_spans"),
                deps,
                sentence_item["start"],
                sentence_item["end"],
                full_text,
                parent_confidence,
            ),
            relation_hint=item.get("relation_hint"),
        )
    except _SpanTextNotFound:
        return "span_text_not_found"
    except (KeyError, TypeError, ValueError):
        return "invalid_label"

    report = deps.validate_classification(full_text, classification)
    if report.errors:
        # Errors that carry a span offset are keyed by their base code, e.g.
        # ``concept_span_mismatch:12`` becomes ``concept_span_mismatch``.
        return report.errors[0].split(":", 1)[0]

    for index, span in enumerate(classification.constraint_spans):
        if span.kind not in _CONSTRAINT_KINDS_REQUIRING_PARSE:
            continue
        parsed = deps.parse_constraint_span(span, constraint_id=f"c{index}")
        if parsed is None:
            return "constraint_unparsed"

    return None


def validate_labels(
    labels_payload: object,
    sentences_payload: object,
    texts_payload: object,
) -> tuple[list[Any], dict[str, Any]]:
    """Validate every label and return ``(accepted_items, report)``."""

    deps = _load_dependencies()
    labels = extract_items(labels_payload)
    sentences = extract_items(sentences_payload)
    texts = extract_items(texts_payload)

    sentences_by_id = {
        item["id"]: item
        for item in sentences
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    texts_by_jd = {
        item["jd_index"]: item["text"]
        for item in texts
        if isinstance(item, dict) and "jd_index" in item and "text" in item
    }

    accepted: list[Any] = []
    errors: dict[str, int] = {}
    for item in labels:
        code = evaluate_item(item, sentences_by_id, texts_by_jd, deps)
        if code is None:
            accepted.append(item)
        else:
            errors[code] = errors.get(code, 0) + 1

    report = {
        "total": len(labels),
        "accepted": len(accepted),
        "rejected": len(labels) - len(accepted),
        "errors": dict(sorted(errors.items())),
    }
    return accepted, report


def write_json(path: str | Path, payload: object) -> None:
    """Write compact, UTF-8 JSON and create parent directories."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def run(
    labels_path: str | Path,
    sentences_path: str | Path,
    texts_path: str | Path,
    out_path: str | Path | None = None,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """Validate from paths, optionally write the accepted corpus and report files."""

    accepted, report = validate_labels(
        load_json(labels_path),
        load_json(sentences_path),
        load_json(texts_path),
    )

    if out_path is not None:
        write_json(
            out_path,
            {
                "version": CORPUS_VERSION,
                "kind": LABELS_KIND,
                "source": Path(labels_path).name,
                "count": len(accepted),
                "items": accepted,
            },
        )

    if report_path is not None:
        write_json(report_path, report)

    print(report)
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validate-sentence-labels",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--labels", required=True, help="teacher output JSON")
    parser.add_argument("--sentences", required=True, help="jd_sentences_*.json")
    parser.add_argument("--texts", required=True, help="matching jd_texts_*.json")
    parser.add_argument("--out", default=None, help="write accepted items to this corpus file")
    parser.add_argument("--report", default=None, help="write the validation report JSON here")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    run(args.labels, args.sentences, args.texts, args.out, args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
