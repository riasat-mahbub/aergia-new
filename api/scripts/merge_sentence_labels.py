"""Merge accepted sentence-label batches into one scanner2 corpus file.

The accepted batch files are envelopes produced by the teacher/validator run.
This CLI concatenates their items in batch order, refuses duplicate sentence
ids, and writes a single envelope suitable for the scanner2 corpus.

Usage, from ``api/``:

    python scripts/merge_sentence_labels.py \
        --inputs "data/scanner2_corpus/accepted_labels_batch*.json"
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

CORPUS_VERSION = "scanner2-corpus-v1"
LABELS_KIND = "sentence_labels"
SOURCE = "deepseek-v4.1-flash-teacher+validator-v1"
DEFAULT_OUT = "data/scanner2_corpus/corpus_sentence_labels.json"

_BATCH_NUMBER = re.compile(r"batch(\d+)")


def _batch_sort_key(path: Path) -> tuple[int, int | str]:
    match = _BATCH_NUMBER.search(path.name)
    if match is None:
        return (1, path.name)
    return (0, int(match.group(1)))


def expand_inputs(patterns: Sequence[str]) -> list[Path]:
    """Expand glob patterns into files, sorting each group by batch number."""

    paths: list[Path] = []
    seen: set[Path] = set()
    for pattern in patterns:
        if glob.has_magic(pattern):
            matches = glob.glob(pattern)
        else:
            matches = [pattern]
        for raw in sorted((Path(match) for match in matches), key=_batch_sort_key):
            path = raw.resolve()
            if not path.is_file():
                raise FileNotFoundError(f"input file not found: {raw}")
            if path not in seen:
                seen.add(path)
                paths.append(path)
    if not paths:
        raise FileNotFoundError("no input files matched")
    return paths


def load_items(path: Path) -> list[Any]:
    """Read a label envelope and return its items."""

    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError(f"{path}: expected an object with an items list")
    return payload["items"]


def summarize(items: Sequence[dict[str, Any]]) -> dict[str, Any]:
    families = Counter(str(item.get("family")) for item in items)
    importances = Counter(str(item.get("importance")) for item in items)
    return {
        "count": len(items),
        "candidate_facing_true": sum(
            1 for item in items if item.get("candidate_facing") is True
        ),
        "candidate_facing_false": sum(
            1 for item in items if item.get("candidate_facing") is False
        ),
        "family_counts": dict(sorted(families.items())),
        "importance_counts": dict(sorted(importances.items())),
        "concept_span_count": sum(
            len(item.get("concept_spans") or []) for item in items
        ),
        "constraint_span_count": sum(
            len(item.get("constraint_spans") or []) for item in items
        ),
    }


def merge(paths: Sequence[Path]) -> list[dict[str, Any]]:
    """Concatenate batch items and reject duplicate sentence ids."""

    items: list[dict[str, Any]] = []
    first_seen: dict[str, Path] = {}
    duplicates: dict[str, list[str]] = {}
    for path in paths:
        for item in load_items(path):
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                raise ValueError(f"{path}: item is missing a string id")
            item_id = item["id"]
            previous = first_seen.get(item_id)
            if previous is not None:
                duplicates.setdefault(item_id, [str(previous)]).append(str(path))
                continue
            first_seen[item_id] = path
            items.append(item)
    if duplicates:
        lines = [
            f"{item_id}: {', '.join(origins)}"
            for item_id, origins in sorted(duplicates.items())
        ]
        raise ValueError(
            "duplicate ids across input batches:\n" + "\n".join(lines)
        )
    return items


def write_json(path: str | Path, payload: object) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def run(
    inputs: Sequence[str],
    out_path: str | Path = DEFAULT_OUT,
) -> dict[str, Any]:
    paths = expand_inputs(inputs)
    try:
        items = merge(paths)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1) from error

    summary = summarize(items)
    write_json(
        out_path,
        {
            "version": CORPUS_VERSION,
            "kind": LABELS_KIND,
            "source": SOURCE,
            "count": len(items),
            "items": items,
        },
    )
    print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return summary


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="merge-sentence-labels",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--inputs",
        action="append",
        required=True,
        metavar="PATH",
        help="accepted batch file or glob; repeat for multiple inputs",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT,
        help=f"merged corpus file (default: {DEFAULT_OUT})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    run(args.inputs, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
