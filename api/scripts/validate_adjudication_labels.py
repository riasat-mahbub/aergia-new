"""Validate teacher adjudication verdicts against their pairs or tasks.

The label file is untrusted. Every verdict must name a known pair, use one of
the five final statuses, and obey the quote rule: supported, partial, and
conflicting verdicts need an exact evidence substring; not_evidenced and
unverifiable verdicts must not carry a quote.

Accepted verdicts are merged with their pair data into a labeled corpus.
Usage, from ``api/``:

    python scripts/validate_adjudication_labels.py \
        --labels data/scanner2_corpus/verdicts.json \
        --pairs data/scanner2_corpus/real_pairs_unlabeled.json \
        --out data/scanner2_corpus/real_pairs_labeled.json \
        --report data/scanner2_corpus/real_pairs_labeled.report.json
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

CORPUS_VERSION = "scanner2-corpus-v1"
LABELED_KIND = "adjudication_pairs_labeled"

QUOTE_STATUSES = frozenset({"supported", "partial", "conflicting"})
NULL_QUOTE_STATUSES = frozenset({"not_evidenced", "unverifiable"})
VALID_STATUSES = QUOTE_STATUSES | NULL_QUOTE_STATUSES

ERROR_CODES = (
    "invalid_status",
    "unknown_id",
    "quote_not_found",
    "quote_unexpected",
)


def load_items(path: str | Path) -> list[dict[str, object]]:
    """Read an envelope's items or a bare item list."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    raw_items = payload.get("items") if isinstance(payload, Mapping) else payload
    if not isinstance(raw_items, Sequence) or isinstance(
        raw_items, (str, bytes, bytearray)
    ):
        return []
    return [dict(item) for item in raw_items if isinstance(item, Mapping)]


def validate_labels(
    labels: Sequence[Mapping[str, object]],
    pairs: Sequence[Mapping[str, object]],
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Return accepted labeled items and the validation report."""

    pair_by_id = {
        pair.get("id"): pair
        for pair in pairs
        if isinstance(pair.get("id"), str)
    }
    errors: dict[str, int] = {}
    accepted: list[dict[str, object]] = []

    for label in labels:
        label_id = label.get("id")
        if not isinstance(label_id, str) or label_id not in pair_by_id:
            _bump(errors, "unknown_id")
            continue

        status = label.get("gold_status")
        if not isinstance(status, str) or status not in VALID_STATUSES:
            _bump(errors, "invalid_status")
            continue

        pair = pair_by_id[label_id]
        raw_quote = label.get("gold_quote")

        if status in QUOTE_STATUSES:
            quote = raw_quote.strip() if isinstance(raw_quote, str) else ""
            evidence = pair.get("evidence")
            if (
                not quote
                or not isinstance(evidence, str)
                or quote not in evidence
            ):
                _bump(errors, "quote_not_found")
                continue
            output_quote: str | None = quote
        else:
            if not _is_empty_quote(raw_quote):
                _bump(errors, "quote_unexpected")
                continue
            output_quote = None

        accepted.append(
            {
                "id": label_id,
                "hypothesis": pair.get("hypothesis"),
                "evidence": pair.get("evidence"),
                "gold_status": status,
                "gold_quote": output_quote,
            }
        )

    total = len(labels)
    report: dict[str, object] = {
        "total": total,
        "accepted": len(accepted),
        "rejected": total - len(accepted),
        "errors": errors,
    }
    return accepted, report


def labeled_envelope(
    items: Sequence[Mapping[str, object]],
    source: str,
) -> dict[str, object]:
    return {
        "version": CORPUS_VERSION,
        "kind": LABELED_KIND,
        "source": source,
        "count": len(items),
        "items": list(items),
    }


def write_json(path: str | Path, payload: object) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _is_empty_quote(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _bump(errors: dict[str, int], code: str) -> None:
    errors[code] = errors.get(code, 0) + 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validate-adjudication-labels",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--labels", required=True, help="teacher verdicts JSON")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--pairs", help="unlabeled or labeled pairs JSON")
    source.add_argument("--tasks", help="synthetic teacher-tasks JSON")
    parser.add_argument("--out", required=True, help="accepted labeled corpus JSON")
    parser.add_argument("--report", required=True, help="validation report JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    labels = load_items(args.labels)
    source_path = args.pairs or args.tasks
    assert source_path is not None
    pairs = load_items(source_path)
    accepted, report = validate_labels(labels, pairs)

    write_json(args.out, labeled_envelope(accepted, Path(args.labels).name))
    write_json(args.report, report)
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
