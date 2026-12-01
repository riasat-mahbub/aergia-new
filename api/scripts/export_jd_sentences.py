"""Export segmented job-description sentences from the applications database.

This is the mechanical first half of the scanner2 Stage B corpus build. It
reads only ``applications.job_description`` and ``applications.created_at``
through a read-only SQLite connection and writes deterministic train/eval
splits. Scanner-derived columns (relevance, scanner_result, keywords) are never
read: the trust boundary is that the corpus contains raw job-description text
and nothing the scanner inferred from it.

Outputs, under ``--out-dir``:

- ``jd_sentences_train.json`` / ``jd_sentences_eval.json`` — sentence items with
  offsets into the corresponding full JD text.
- ``jd_texts_train.json`` / ``jd_texts_eval.json`` — full JD texts used by the
  label validator to verify offsets. These are internal corpus artifacts.

These are generated artifacts. Do not edit them by hand; rerun this CLI.

Usage, from ``api/``:

    python scripts/export_jd_sentences.py [--db PATH] [--out-dir PATH] [--holdout N]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

API_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = "data/aergia.db"
DEFAULT_OUT_DIR = "data/scanner2_corpus"
DEFAULT_HOLDOUT = 12

CORPUS_VERSION = "scanner2-corpus-v1"
CORPUS_SOURCE = "applications-db-v1"
SENTENCES_KIND = "jd_sentences"
TEXTS_KIND = "jd_texts"
TEXTS_NOTE = "raw job_description text only; no scanner-derived fields"

MAX_SENTENCES_PER_JD = 120

_SELECT_SQL = """
SELECT id, job_description, created_at
FROM applications
WHERE job_description IS NOT NULL AND TRIM(job_description) != ''
ORDER BY created_at, id
"""


def _load_segment():
    """Import the shared segmenter after making the api root importable."""

    if str(API_ROOT) not in sys.path:
        sys.path.insert(0, str(API_ROOT))

    from app.scanner.engine.extractor import segment

    return segment


def read_job_descriptions(db_path: str | Path) -> tuple[list[str], int]:
    """Return ordered unique JD texts and the number of duplicate rows dropped.

    The connection is opened read-only so the export can never mutate user
    data. Only the three columns named in ``_SELECT_SQL`` are ever read.
    """

    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        rows = connection.execute(_SELECT_SQL).fetchall()
    finally:
        connection.close()

    texts: list[str] = []
    seen: set[str] = set()
    duplicates = 0
    for _row_id, job_description, _created_at in rows:
        if job_description in seen:
            duplicates += 1
            continue
        seen.add(job_description)
        texts.append(job_description)
    return texts, duplicates


def split_job_descriptions(texts: Sequence[str], holdout: int) -> tuple[list[str], list[str]]:
    """Split ordered texts into train (first) and eval (last) deterministically."""

    if holdout < 0:
        raise ValueError("holdout must be non-negative")
    eval_count = min(holdout, len(texts))
    split_at = len(texts) - eval_count
    return list(texts[:split_at]), list(texts[split_at:])


def build_sentence_items(texts: Sequence[str]) -> tuple[list[dict[str, Any]], int]:
    """Segment each JD and return corpus items capped per JD plus truncation count."""

    segment = _load_segment()
    items: list[dict[str, Any]] = []
    truncated = 0

    for jd_index, text in enumerate(texts, start=1):
        units = segment(text)
        for sentence_index, unit in enumerate(units[:MAX_SENTENCES_PER_JD], start=1):
            items.append(
                {
                    "id": f"jd-{jd_index:04d}-{sentence_index:02d}",
                    "jd_index": jd_index,
                    "sentence": unit.text,
                    "start": unit.start,
                    "end": unit.end,
                    "section_heading": unit.section_heading,
                    "section_hint": unit.section_hint,
                }
            )
        truncated += max(0, len(units) - MAX_SENTENCES_PER_JD)

    return items, truncated


def build_text_items(texts: Sequence[str]) -> list[dict[str, Any]]:
    """Return the full-JD text items keyed by the same 1-based JD ordinal."""

    return [{"jd_index": index, "text": text} for index, text in enumerate(texts, start=1)]


def write_json(path: str | Path, payload: object) -> None:
    """Write compact, UTF-8 JSON and create parent directories."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def _sentences_envelope(items: Sequence[dict[str, Any]]) -> dict[str, Any]:
    return {
        "version": CORPUS_VERSION,
        "kind": SENTENCES_KIND,
        "source": CORPUS_SOURCE,
        "count": len(items),
        "items": list(items),
    }


def _texts_envelope(items: Sequence[dict[str, Any]]) -> dict[str, Any]:
    return {
        "version": CORPUS_VERSION,
        "kind": TEXTS_KIND,
        "source": CORPUS_SOURCE,
        "note": TEXTS_NOTE,
        "count": len(items),
        "items": list(items),
    }


def export_corpus(
    db_path: str | Path = DEFAULT_DB,
    out_dir: str | Path = DEFAULT_OUT_DIR,
    holdout: int = DEFAULT_HOLDOUT,
) -> dict[str, int]:
    """Read the database, build both splits, write four files, return the summary."""

    texts, duplicate_jds = read_job_descriptions(db_path)
    train_texts, eval_texts = split_job_descriptions(texts, holdout)

    train_sentences, train_truncated = build_sentence_items(train_texts)
    eval_sentences, eval_truncated = build_sentence_items(eval_texts)

    out = Path(out_dir)
    write_json(out / "jd_sentences_train.json", _sentences_envelope(train_sentences))
    write_json(out / "jd_sentences_eval.json", _sentences_envelope(eval_sentences))
    write_json(out / "jd_texts_train.json", _texts_envelope(build_text_items(train_texts)))
    write_json(out / "jd_texts_eval.json", _texts_envelope(build_text_items(eval_texts)))

    return {
        "train_jds": len(train_texts),
        "eval_jds": len(eval_texts),
        "train_sentences": len(train_sentences),
        "eval_sentences": len(eval_sentences),
        "duplicate_jds": duplicate_jds,
        "truncated_sentences": train_truncated + eval_truncated,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="export-jd-sentences",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite database path (read-only)")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="corpus output directory")
    parser.add_argument(
        "--holdout",
        type=int,
        default=DEFAULT_HOLDOUT,
        help="number of last JDs reserved for the eval split (default: 12)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    summary = export_corpus(args.db, args.out_dir, args.holdout)
    print(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
