"""Merge the benefit-sweep labels back into the scanner2 sentence corpus.

The sweep file is an overlay: each item names a corpus sentence id plus the
four label fields the sweep re-decided (``candidate_facing``, ``importance``,
``family``, ``confidence``). This CLI applies those fields in memory and leaves
spans, constraint spans, and relation hints untouched, except for the corpus
contract rule that a non-candidate item must carry no spans: whenever a sweep
label sets ``candidate_facing`` to false, that item's concept and constraint
spans are dropped.

Every updated item is then validated with the same mechanics as
``validate_sentence_labels.py`` against the train sentence/text files. If any
item fails, the CLI reports the failing ids and writes nothing.

Usage, from ``api/``:

    python scripts/merge_benefit_sweep.py
    python scripts/merge_benefit_sweep.py --dry-run
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import tempfile
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import validate_sentence_labels as sentence_validator  # noqa: E402

API_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = API_ROOT / "data" / "scanner2_corpus"
DEFAULT_LABELS = "data/scanner2_corpus/benefit_sweep_labels.json"
DEFAULT_CORPUS = "data/scanner2_corpus/corpus_sentence_labels.json"
TRAIN_SENTENCES = "jd_sentences_train.json"
TRAIN_TEXTS = "jd_texts_train.json"

LABEL_FIELDS = ("candidate_facing", "importance", "family", "confidence")


class MergeError(Exception):
    """The sweep overlay could not be applied safely."""

    def __init__(self, message: str, summary: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.summary = summary


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: str | Path, payload: object) -> None:
    """Write compact UTF-8 JSON, replacing the target file atomically."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
            )
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _corpus_items(payload: object) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise MergeError("corpus payload must be an object with an items list")
    return payload["items"]


def _sweep_items(payload: object) -> list[dict[str, Any]]:
    items = sentence_validator.extract_items(payload)
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise MergeError("every sweep label must be an object with a string id")
    return items


def apply_overlay(
    corpus_items: Sequence[dict[str, Any]],
    sweep_items: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Apply sweep fields in place and return ``(updated_items, spans_dropped)``."""

    items_by_id = {
        item["id"]: item
        for item in corpus_items
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }

    updated: list[dict[str, Any]] = []
    seen: set[str] = set()
    spans_dropped = 0
    for label in sweep_items:
        sentence_id = label["id"]
        if sentence_id in seen:
            raise MergeError(f"sweep label id {sentence_id!r} appears more than once")
        seen.add(sentence_id)

        item = items_by_id.get(sentence_id)
        if item is None:
            raise MergeError(f"sweep label id {sentence_id!r} not found in corpus")

        for field in LABEL_FIELDS:
            if field in label:
                item[field] = label[field]

        if label.get("candidate_facing") is False:
            spans_dropped += len(item.get("concept_spans") or [])
            spans_dropped += len(item.get("constraint_spans") or [])
            item["concept_spans"] = []
            item["constraint_spans"] = []

        updated.append(item)

    return updated, spans_dropped


def validate_updated(
    updated_items: Sequence[dict[str, Any]],
    sentences_payload: object,
    texts_payload: object,
) -> dict[str, str]:
    """Return ``{sentence_id: rejection_code}`` for items that fail the gate."""

    deps = sentence_validator._load_dependencies()
    sentences_by_id = {
        item["id"]: item
        for item in sentence_validator.extract_items(sentences_payload)
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    texts_by_jd = {
        item["jd_index"]: item["text"]
        for item in sentence_validator.extract_items(texts_payload)
        if isinstance(item, dict) and "jd_index" in item and "text" in item
    }

    failures: dict[str, str] = {}
    for item in updated_items:
        code = sentence_validator.evaluate_item(
            copy.deepcopy(item), sentences_by_id, texts_by_jd, deps
        )
        if code is not None:
            failures[item["id"]] = code
    return failures


def summarize(
    updated_items: Sequence[dict[str, Any]], spans_dropped: int
) -> dict[str, Any]:
    families = Counter(str(item.get("family")) for item in updated_items)
    return {
        "updated": len(updated_items),
        "spans_dropped_on_exclusion": spans_dropped,
        "now_benefit": families.get("benefit", 0),
        "now_company_info": families.get("company_info", 0),
        "now_process": families.get("process", 0),
        "still_candidate_facing": sum(
            1 for item in updated_items if item.get("candidate_facing") is True
        ),
        "validation": "all_passed",
    }


def run(
    labels_path: str | Path,
    corpus_path: str | Path,
    *,
    sentences_path: str | Path | None = None,
    texts_path: str | Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    corpus = load_json(corpus_path)
    corpus_items = _corpus_items(corpus)
    sweep_items = _sweep_items(load_json(labels_path))

    updated_items, spans_dropped = apply_overlay(corpus_items, sweep_items)

    corpus_dir = Path(corpus_path).parent
    sentences_file = (
        Path(sentences_path) if sentences_path is not None else corpus_dir / TRAIN_SENTENCES
    )
    texts_file = Path(texts_path) if texts_path is not None else corpus_dir / TRAIN_TEXTS

    failures = validate_updated(
        updated_items, load_json(sentences_file), load_json(texts_file)
    )
    if failures:
        summary = summarize(updated_items, spans_dropped)
        summary["validation"] = "FAILED"
        summary["failures"] = dict(sorted(failures.items()))
        raise MergeError(
            f"benefit sweep validation failed for {len(failures)} item(s)", summary
        )

    summary = summarize(updated_items, spans_dropped)
    if dry_run:
        summary["dry_run"] = True
    else:
        write_json(corpus_path, corpus)
    return summary


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="merge-benefit-sweep",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--labels",
        default=DEFAULT_LABELS,
        help=f"benefit sweep labels JSON (default: {DEFAULT_LABELS})",
    )
    parser.add_argument(
        "--corpus",
        default=DEFAULT_CORPUS,
        help=f"corpus file to rewrite in place (default: {DEFAULT_CORPUS})",
    )
    parser.add_argument(
        "--sentences",
        default=None,
        help=f"train sentence file (default: next to the corpus, {TRAIN_SENTENCES})",
    )
    parser.add_argument(
        "--texts",
        default=None,
        help=f"train JD text file (default: next to the corpus, {TRAIN_TEXTS})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate and report without writing any files",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        summary = run(
            args.labels,
            args.corpus,
            sentences_path=args.sentences,
            texts_path=args.texts,
            dry_run=args.dry_run,
        )
    except MergeError as error:
        if error.summary is not None:
            print(json.dumps(error.summary, ensure_ascii=False, separators=(",", ":")))
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
