"""Apply the user's review corrections to the scanner2 corpora.

The corrections file is an overlay: it names sentence-label ids and adjudication
pair ids plus only the fields that changed in review. This CLI applies those
changes in memory, validates every corrected sentence label with the same
mechanics as ``validate_sentence_labels.py``, and only then rewrites the corpus
files. A failed correction leaves every file untouched.

Usage, from ``api/``:

    python scripts/apply_review_corrections.py
    python scripts/apply_review_corrections.py --dry-run
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import validate_sentence_labels as sentence_validator  # noqa: E402

API_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = API_ROOT / "data" / "scanner2_corpus"
DEFAULT_CORRECTIONS = "data/scanner2_corpus/review_corrections.json"

SENTENCE_LABEL_FILES = {
    "train": "corpus_sentence_labels.json",
    "eval_a": "accepted_labels_eval_a.json",
    "eval_b": "accepted_labels_eval_b.json",
}
EVAL_SPLITS = ("eval_a", "eval_b")
TRAIN_SENTENCES = "jd_sentences_train.json"
TRAIN_TEXTS = "jd_texts_train.json"
EVAL_SENTENCES = "jd_sentences_eval.json"
EVAL_TEXTS = "jd_texts_eval.json"
PAIRS_FILE = "corpus_adjudication_pairs.json"

POSITIVE_PAIR_STATUSES = frozenset({"supported", "partial", "conflicting"})
AGILE_QUOTE = "Studied agile development principles in a certification course"


class ReviewCorrectionError(Exception):
    """A correction could not be applied safely."""

    def __init__(self, message: str, summary: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.summary = summary


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: str | Path, payload: object) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def _items_by_id(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        item["id"]: item
        for item in payload["items"]
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }


def resolve_quote(candidate: str, evidence: str) -> str:
    """Return the longest exact prefix of ``candidate`` found in ``evidence``."""

    if candidate in evidence:
        return candidate
    for end in range(len(candidate) - 1, 0, -1):
        prefix = candidate[:end]
        if prefix in evidence:
            return prefix
    raise ReviewCorrectionError(f"no exact quote prefix of {candidate!r} occurs in the pair evidence")


def _find_sentence_item(
    correction: dict[str, Any],
    items_by_split: dict[str, dict[str, dict[str, Any]]],
) -> tuple[str, dict[str, Any]]:
    sentence_id = correction["id"]
    split = correction.get("split", "train")
    candidates = EVAL_SPLITS if split == "eval" else (split,)
    for candidate_split in candidates:
        item = items_by_split[candidate_split].get(sentence_id)
        if item is not None:
            return candidate_split, item
    raise ReviewCorrectionError(f"sentence correction id {sentence_id!r} not found in {list(candidates)}")


def _apply_sentence_corrections(
    corrections: Sequence[dict[str, Any]],
    data_dir: Path,
) -> tuple[dict[str, dict[str, Any]], list[tuple[str, dict[str, Any]]]]:
    payloads = {
        split: load_json(data_dir / filename)
        for split, filename in SENTENCE_LABEL_FILES.items()
    }
    items_by_split = {split: _items_by_id(payload) for split, payload in payloads.items()}

    corrected: list[tuple[str, dict[str, Any]]] = []
    for correction in corrections:
        split, item = _find_sentence_item(correction, items_by_split)
        if "family" in correction:
            item["family"] = correction["family"]
        if "candidate_facing" in correction:
            item["candidate_facing"] = correction["candidate_facing"]
        if "confidence" in correction:
            item["confidence"] = correction["confidence"]
        if "importance" in correction:
            item["importance"] = correction["importance"]
        if "remove_concept_spans_matching" in correction:
            targets = {text.strip() for text in correction["remove_concept_spans_matching"]}
            item["concept_spans"] = [
                span
                for span in item.get("concept_spans") or []
                if str(span.get("text", "")).strip() not in targets
            ]
        corrected.append((split, item))

    return payloads, corrected


def _validation_sources(split: str, data_dir: Path) -> tuple[object, object]:
    if split == "train":
        return (
            load_json(data_dir / TRAIN_SENTENCES),
            load_json(data_dir / TRAIN_TEXTS),
        )
    return (
        load_json(data_dir / EVAL_SENTENCES),
        load_json(data_dir / EVAL_TEXTS),
    )


def _validate_corrected_labels(
    corrected: Sequence[tuple[str, dict[str, Any]]],
    data_dir: Path,
) -> None:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for split, item in corrected:
        grouped.setdefault(split, []).append(copy.deepcopy(item))

    failures: dict[str, Any] = {}
    for split, items in grouped.items():
        sentences_payload, texts_payload = _validation_sources(split, data_dir)
        _, report = sentence_validator.validate_labels(
            {"items": items},
            sentences_payload,
            texts_payload,
        )
        if report["rejected"]:
            failures[split] = report
    if failures:
        raise ReviewCorrectionError(f"sentence label validation failed: {failures}")


def _apply_pair_corrections(
    corrections: Sequence[dict[str, Any]],
    data_dir: Path,
) -> tuple[dict[str, Any], int]:
    payload = load_json(data_dir / PAIRS_FILE)
    items_by_id = _items_by_id(payload)

    for correction in corrections:
        pair_id = correction["id"]
        item = items_by_id.get(pair_id)
        if item is None:
            raise ReviewCorrectionError(f"adjudication pair correction id {pair_id!r} not found")
        status = correction["gold_status"]
        item["gold_status"] = status

        if pair_id == "pair-S-1200" and status in POSITIVE_PAIR_STATUSES and item.get("gold_quote") is None:
            item["gold_quote"] = resolve_quote(AGILE_QUOTE, item["evidence"])
        if pair_id == "pair-S-1592" and status == "not_evidenced":
            item["gold_quote"] = None

        quote = item.get("gold_quote")
        if status in POSITIVE_PAIR_STATUSES and quote is not None and quote not in item["evidence"]:
            raise ReviewCorrectionError(f"pair {pair_id!r} quote is not an exact substring of its evidence")

    return payload, len(corrections)


def run(
    corrections_path: str | Path,
    *,
    data_dir: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    target_dir = Path(data_dir) if data_dir is not None else DATA_DIR
    corrections = load_json(corrections_path)
    sentence_corrections = corrections.get("sentence_labels") or []
    pair_corrections = corrections.get("adjudication_pairs") or []

    label_payloads, corrected_labels = _apply_sentence_corrections(sentence_corrections, target_dir)
    pairs_payload, corrected_pairs = _apply_pair_corrections(pair_corrections, target_dir)

    validation = "all_passed"
    try:
        _validate_corrected_labels(corrected_labels, target_dir)
    except ReviewCorrectionError as error:
        summary = {
            "corrected_sentence_labels": len(corrected_labels),
            "corrected_pairs": corrected_pairs,
            "validation": "FAILED",
            "files": [],
        }
        raise ReviewCorrectionError(str(error), summary=summary) from error

    files: list[str] = sorted(
        str(target_dir / SENTENCE_LABEL_FILES[split])
        for split in {split for split, _ in corrected_labels}
    )
    if pair_corrections:
        files.append(str(target_dir / PAIRS_FILE))
        files.sort()

    summary = {
        "corrected_sentence_labels": len(corrected_labels),
        "corrected_pairs": corrected_pairs,
        "validation": validation,
        "files": files,
    }
    if dry_run:
        summary["dry_run"] = True

    if not dry_run:
        for split in {split for split, _ in corrected_labels}:
            write_json(target_dir / SENTENCE_LABEL_FILES[split], label_payloads[split])
        if pair_corrections:
            write_json(target_dir / PAIRS_FILE, pairs_payload)

    return summary


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="apply-review-corrections",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--corrections",
        default=DEFAULT_CORRECTIONS,
        help="review corrections overlay JSON",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the changes without writing any files",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        summary = run(args.corrections, dry_run=args.dry_run)
    except ReviewCorrectionError as error:
        if error.summary is not None:
            print(json.dumps(error.summary, ensure_ascii=False, separators=(",", ":")))
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
