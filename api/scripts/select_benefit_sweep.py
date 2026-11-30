"""Select corpus sentences that mention benefits, perks, compensation, or flexibility.

The sweep is a deterministic pre-filter for a teacher relabel pass. It reads the
canonical sentence labels and the sentence texts, keeps every sentence whose
casefolded text matches a benefit/perk/compensation indicator, and writes one
task envelope with the current labels attached.

Usage, from ``api/``:

    python scripts/select_benefit_sweep.py
    python scripts/select_benefit_sweep.py --corpus <labels.json> --sentences <sentences.json> --out <out.json>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

DEFAULT_CORPUS = "data/scanner2_corpus/corpus_sentence_labels.json"
DEFAULT_SENTENCES = "data/scanner2_corpus/jd_sentences_train.json"
DEFAULT_OUT = "data/scanner2_corpus/benefit_sweep_tasks.json"

VERSION = "scanner2-corpus-v1"
KIND = "benefit_sweep_tasks"
SOURCE = "indicator-sweep-v1"
TARGET_FAMILIES = frozenset({"benefit", "company_info", "process"})

INDICATOR_PATTERNS: tuple[str, ...] = (
    r"\bwe offer\b",
    r"\bwe provide\b",
    r"\bwe're proud to offer\b",
    r"\bwhat you'?ll get\b",
    r"\bwhat we offer\b",
    r"\bbenefits?\b",
    r"\bperks?\b",
    r"\bhybrid\b",
    r"\bremote work\b",
    r"\bwork from home\b",
    r"\bflexible\b",
    r"\bcompetitive (salary|compensation|pay)\b",
    r"\bsalary range\b",
    r"\bbase pay\b",
    r"\bpaid time off\b",
    r"\bvacation\b",
    r"\bholidays\b",
    r"\binsurance\b",
    r"\bdental\b",
    r"\bretirement\b",
    r"\bpension\b",
    r"\brrsp\b",
    r"\bwell-?being\b",
    r"\bmentorship\b",
    r"\bgrowth opportunit\b",
    r"\broom to grow\b",
    r"\btuition\b",
    r"\bstock options?\b",
    r"\bbonus(es)?\b",
    r"\bpto\b",
    r"\bdeadline\b",
    r"\bapply by\b",
    r"\bapplications? (close|due)\b",
    r"\bmission\b",
    r"\bwe help organizations\b",
    r"\bour passion\b",
    r"\bheadquartered\b",
)

INDICATOR_RE = re.compile("|".join(f"(?:{pattern})" for pattern in INDICATOR_PATTERNS))


def load_envelope(path: str | Path) -> dict[str, Any]:
    """Load a scanner2 corpus envelope from disk."""
    with Path(path).open(encoding="utf-8") as handle:
        return json.load(handle)


def sentences_by_id(envelope: Mapping[str, Any]) -> dict[str, str]:
    """Map sentence id to sentence text, ignoring items without usable text."""
    sentences: dict[str, str] = {}
    for item in envelope.get("items", ()):
        sentence_id = item.get("id")
        sentence = item.get("sentence")
        if isinstance(sentence_id, str) and isinstance(sentence, str) and sentence.strip():
            sentences[sentence_id] = sentence
    return sentences


def matches_indicators(sentence: str) -> bool:
    """Return true when the casefolded sentence hits any indicator pattern."""
    return INDICATOR_RE.search(sentence.casefold()) is not None


def select_items(
    corpus_items: Iterable[Mapping[str, Any]],
    sentences: Mapping[str, str],
) -> tuple[list[dict[str, Any]], int]:
    """Select matching corpus items in file order and count missing sentences."""
    selected: list[dict[str, Any]] = []
    missing = 0
    for item in corpus_items:
        sentence_id = item.get("id")
        sentence = sentences.get(sentence_id) if isinstance(sentence_id, str) else None
        if sentence is None:
            missing += 1
            continue
        if not matches_indicators(sentence):
            continue
        selected.append(
            {
                "id": sentence_id,
                "sentence": sentence,
                "current_family": item.get("family", "other"),
                "current_facing": item.get("candidate_facing", False),
            }
        )
    return selected, missing


def build_envelope(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Wrap sweep tasks in the scanner2 corpus envelope."""
    return {
        "version": VERSION,
        "kind": KIND,
        "source": SOURCE,
        "count": len(items),
        "items": list(items),
    }


def summarize(items: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Summarize a sweep selection for the CLI."""
    items = list(items)
    return {
        "sweep_items": len(items),
        "already_new_family": sum(
            1 for item in items if item.get("current_family") in TARGET_FAMILIES
        ),
        "candidate_facing_in_sweep": sum(
            1 for item in items if item.get("current_facing")
        ),
    }


def write_envelope(path: str | Path, envelope: Mapping[str, Any]) -> None:
    """Write the envelope deterministically."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(envelope, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="select-benefit-sweep",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--corpus",
        default=DEFAULT_CORPUS,
        help=f"corpus sentence labels (default: {DEFAULT_CORPUS})",
    )
    parser.add_argument(
        "--sentences",
        default=DEFAULT_SENTENCES,
        help=f"sentence texts keyed by id (default: {DEFAULT_SENTENCES})",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT,
        help=f"output task envelope (default: {DEFAULT_OUT})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    corpus = load_envelope(args.corpus)
    sentences = sentences_by_id(load_envelope(args.sentences))
    items, missing = select_items(corpus.get("items", ()), sentences)

    write_envelope(args.out, build_envelope(items))

    if missing:
        print(
            f"warning: skipped {missing} corpus item(s) without a sentence",
            file=sys.stderr,
        )
    print(json.dumps(summarize(items), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
