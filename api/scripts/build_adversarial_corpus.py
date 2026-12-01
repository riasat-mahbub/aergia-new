"""Build the deterministic Stage A adversarial adjudication corpus.

This script is a generated-artifact producer. Regenerating it with the same
count must be byte-identical: the generator has no randomness, so do not edit
``data/scanner2_corpus/adversarial_pairs.json`` by hand. Run this CLI instead.

Usage, from ``api/``:

    python scripts/build_adversarial_corpus.py [--count 3000] [--out PATH]
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = "data/scanner2_corpus/adversarial_pairs.json"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=3000, help="number of pairs to generate")
    parser.add_argument("--out", default=DEFAULT_OUT, help="output JSON path")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    if str(API_ROOT) not in sys.path:
        sys.path.insert(0, str(API_ROOT))

    from app.scanner.engine.adversarial import write_corpus

    summary = write_corpus(args.out, count=args.count)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
