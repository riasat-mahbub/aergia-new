"""Merge adversarial, real, and synthetic adjudication pairs into one corpus.

The output is a single envelope ``{"version", "kind", "source", "count",
"items"}``.  Every item carries ``id``, ``hypothesis``, ``evidence``,
``gold_status``, ``gold_quote``, and ``category``.  Adversarial items keep
their template category; real and synthetic items are tagged ``real`` and
``synth`` respectively.

Usage, from ``api/``:

    python scripts/merge_adjudication_corpus.py
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

CORPUS_VERSION = "scanner2-corpus-v1"
KIND = "adjudication_pairs_labeled"
SOURCE = "merged-adversarial+real+synth-v1"

CORPUS_DIR = "data/scanner2_corpus"
DEFAULT_ADVERSARIAL = f"{CORPUS_DIR}/adversarial_pairs.json"
DEFAULT_REAL = f"{CORPUS_DIR}/accepted_verdicts_real_*.json"
DEFAULT_SYNTH = f"{CORPUS_DIR}/accepted_synth_*.json"
DEFAULT_OUT = f"{CORPUS_DIR}/corpus_adjudication_pairs.json"


def load_items(path: str | Path) -> list[dict[str, Any]]:
    """Read an envelope and return its items."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError(f"{path}: expected an object with an items list")
    return payload["items"]


def expand_patterns(patterns: Sequence[str]) -> list[Path]:
    """Expand one or more glob patterns into a sorted, de-duplicated list."""

    paths: list[Path] = []
    seen: set[Path] = set()
    for pattern in patterns:
        matches = glob.glob(pattern)
        if not matches and not glob.has_magic(pattern):
            matches = [pattern]
        for raw in sorted(matches):
            path = Path(raw)
            if not path.is_file():
                raise FileNotFoundError(f"input file not found: {raw}")
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                paths.append(resolved)
    if not paths:
        raise FileNotFoundError(f"no input files matched: {list(patterns)}")
    return paths


def _pair_item(item: dict[str, Any], category: str, origin: Path) -> dict[str, Any]:
    item_id = item.get("id")
    if not isinstance(item_id, str) or not item_id:
        raise ValueError(f"{origin}: item is missing a string id")
    hypothesis = item.get("hypothesis")
    evidence = item.get("evidence")
    status = item.get("gold_status")
    if not isinstance(hypothesis, str) or not isinstance(evidence, str):
        raise ValueError(f"{origin}: item {item_id} is missing hypothesis/evidence")
    if not isinstance(status, str) or not status:
        raise ValueError(f"{origin}: item {item_id} is missing gold_status")
    quote = item.get("gold_quote")
    if quote is not None and not isinstance(quote, str):
        raise ValueError(f"{origin}: item {item_id} has a non-string gold_quote")
    return {
        "id": item_id,
        "hypothesis": hypothesis,
        "evidence": evidence,
        "gold_status": status,
        "gold_quote": quote,
        "category": category,
    }


def merge_sources(
    adversarial: str | Path,
    real: Sequence[str | Path],
    synth: Sequence[str | Path],
) -> list[dict[str, Any]]:
    """Merge the three sources, tagging each item with its category."""

    items: list[dict[str, Any]] = []
    seen: dict[str, Path] = {}
    duplicates: list[str] = []

    inputs: list[tuple[Path, str, bool]] = []
    adversarial_path = Path(adversarial)
    inputs.append((adversarial_path, "", True))
    inputs.extend((Path(path), "real", False) for path in real)
    inputs.extend((Path(path), "synth", False) for path in synth)

    for path, fallback_category, keep_category in inputs:
        for item in load_items(path):
            if not isinstance(item, dict):
                raise ValueError(f"{path}: item is not an object")
            if keep_category:
                category = item.get("category")
                if not isinstance(category, str) or not category:
                    raise ValueError(f"{path}: adversarial item is missing category")
            else:
                category = fallback_category
            merged = _pair_item(item, category, path)
            item_id = merged["id"]
            if item_id in seen:
                duplicates.append(f"{item_id} ({seen[item_id]} and {path})")
                continue
            seen[item_id] = path
            items.append(merged)

    if duplicates:
        raise ValueError("duplicate ids across inputs:\n" + "\n".join(duplicates))
    return items


def summarize(items: Sequence[dict[str, Any]]) -> dict[str, Any]:
    by_category = Counter(str(item["category"]) for item in items)
    by_status = Counter(str(item["gold_status"]) for item in items)
    return {
        "count": len(items),
        "by_category": dict(sorted(by_category.items())),
        "by_status": dict(sorted(by_status.items())),
    }


def write_json(path: str | Path, payload: object) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def run(
    adversarial: str | Path = DEFAULT_ADVERSARIAL,
    real: Sequence[str] = (DEFAULT_REAL,),
    synth: Sequence[str] = (DEFAULT_SYNTH,),
    out: str | Path = DEFAULT_OUT,
) -> dict[str, Any]:
    adversarial_paths = expand_patterns([str(adversarial)])
    if len(adversarial_paths) != 1:
        raise ValueError(f"expected exactly one adversarial file, got {len(adversarial_paths)}")
    items = merge_sources(
        adversarial_paths[0],
        expand_patterns(list(real)),
        expand_patterns(list(synth)),
    )
    summary = summarize(items)
    write_json(
        out,
        {
            "version": CORPUS_VERSION,
            "kind": KIND,
            "source": SOURCE,
            "count": len(items),
            "items": items,
        },
    )
    print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    return summary


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="merge-adjudication-corpus",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--adversarial", default=DEFAULT_ADVERSARIAL, help="adversarial pair file")
    parser.add_argument(
        "--real",
        action="append",
        default=None,
        metavar="PATH",
        help=f"real verdict file or glob (default: {DEFAULT_REAL})",
    )
    parser.add_argument(
        "--synth",
        action="append",
        default=None,
        metavar="PATH",
        help=f"synthetic verdict file or glob (default: {DEFAULT_SYNTH})",
    )
    parser.add_argument("--out", default=DEFAULT_OUT, help=f"output corpus (default: {DEFAULT_OUT})")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    real = args.real if args.real is not None else [DEFAULT_REAL]
    synth = args.synth if args.synth is not None else [DEFAULT_SYNTH]
    try:
        run(args.adversarial, real, synth, args.out)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
