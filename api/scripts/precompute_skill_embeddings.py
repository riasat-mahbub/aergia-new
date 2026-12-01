"""Precompute normalized ESCO alias embeddings for the scanner2 pivot.

Run this only where the pinned model is already fetched; the CLI loads the
sentence-transformers model lazily and writes both the vector archive and a
sibling manifest describing the model, revision, count, and digest.

Usage, from ``api/``:

    python scripts/precompute_skill_embeddings.py [--vocab PATH] [--out PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

API_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VOCAB = "data/esco_skills.json"
DEFAULT_OUT = "data/esco_skill_embeddings.npz"
BATCH_SIZE = 256


def _parser(default_model: str, default_revision: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="precompute-skill-embeddings",
        description=__doc__,
    )
    parser.add_argument("--vocab", default=DEFAULT_VOCAB, help="ESCO skill vocabulary JSON")
    parser.add_argument("--out", default=DEFAULT_OUT, help="output .npz path")
    parser.add_argument("--model", default=default_model, help="embedding model name")
    parser.add_argument("--revision", default=default_revision, help="pinned model revision")
    parser.add_argument("--device", default=None, help="optional device passthrough")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    if str(API_ROOT) not in sys.path:
        sys.path.insert(0, str(API_ROOT))

    from app.config import Settings
    from app.scanner.engine.embeddings import SentenceTransformerEmbeddingFunction
    from app.scanner.engine.esco_pivot import load_skill_vocab, normalize_phrase

    settings = Settings()
    args = _parser(
        settings.scanner2_embedding_model,
        settings.scanner2_embedding_revision,
    ).parse_args(argv)

    entries = load_skill_vocab(args.vocab)

    alias_texts: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        for alias in (entry.label, *entry.alt_labels):
            normalized = normalize_phrase(alias)
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            alias_texts.append(normalized)

    embedding_fn = SentenceTransformerEmbeddingFunction(
        args.model,
        args.revision,
        device=args.device,
    )

    batches: list[np.ndarray] = []
    for start in range(0, len(alias_texts), BATCH_SIZE):
        batch = alias_texts[start : start + BATCH_SIZE]
        batches.append(np.asarray(embedding_fn.embed(batch), dtype=np.float32))

    vectors = np.vstack(batches) if batches else np.empty((0, 0), dtype=np.float32)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out_path,
        texts=np.array(alias_texts),
        vectors=vectors,
    )

    summary = {
        "model": args.model,
        "revision": args.revision,
        "alias_count": len(alias_texts),
        "sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
    }
    manifest_path = out_path.with_suffix(".json")
    manifest_path.write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
