"""Build adjudication pairs and synthetic teacher tasks for scanner2.

Two independent modes:

* ``--real`` retrieves real candidate prose for every labeled obligation span
  and emits one unlabeled pair per retrieved claim. The database is opened
  read-only and the most recent CV supplies the document corpus.
* ``--synthetic-tasks`` emits teacher tasks whose hypotheses come from the same
  obligation-span pool. It needs neither the database nor an embedding model.

The generated JSON is a training artifact. Do not edit it by hand; rerun this
CLI. Usage, from ``api/``:

    python scripts/build_adjudication_pairs.py --synthetic-tasks
    python scripts/build_adjudication_pairs.py --real
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.config import Settings
    from app.scanner.engine.contracts import (
        CandidateEvidenceIndex,
        EvidenceRetriever,
    )

CORPUS_VERSION = "scanner2-corpus-v1"
REAL_KIND = "adjudication_pairs_unlabeled"
REAL_SOURCE = "real-jd-obligations-x-candidate-prose-v1"
SYNTH_KIND = "adjudication_synth_tasks"
SYNTH_SOURCE = "obligation-span-synth-tasks-v1"

DEFAULT_LABELS = "data/scanner2_corpus/corpus_sentence_labels.json"
DEFAULT_DB = "data/aergia.db"
DEFAULT_OUT = "data/scanner2_corpus/real_pairs_unlabeled.json"
DEFAULT_TASKS_OUT = "data/scanner2_corpus/synth_tasks.json"
DEFAULT_TOP_K = 2
DEFAULT_MAX_PAIRS = 2000
DEFAULT_MAX_TASKS = 2000

STATUS_CYCLE: tuple[str, ...] = (
    "supported",
    "partial",
    "not_evidenced",
    "conflicting",
    "unverifiable",
)

_HYPOTHESIS_PREFIX = "The candidate has demonstrated experience with "
_MAX_HYPOTHESIS_LENGTH = 2000
_DB_COLUMN_CANDIDATES = ("payload", "sections", "document", "data", "content", "cv")


@dataclass(frozen=True, slots=True)
class ObligationSpan:
    """One concept span from a candidate-facing labeled obligation."""

    sentence_id: str
    text: str


def load_obligation_spans(path: str | Path) -> list[ObligationSpan]:
    """Return candidate-facing concept spans in corpus file order."""

    payload = _read_json(path)
    raw_items = payload.get("items") if isinstance(payload, Mapping) else payload
    if not isinstance(raw_items, Sequence) or isinstance(raw_items, (str, bytes, bytearray)):
        return []

    spans: list[ObligationSpan] = []
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        if item.get("candidate_facing") is not True:
            continue
        sentence_id = str(item.get("id") or "")
        concept_spans = item.get("concept_spans")
        if not isinstance(concept_spans, Sequence) or isinstance(
            concept_spans, (str, bytes, bytearray)
        ):
            continue
        for span in concept_spans:
            if not isinstance(span, Mapping):
                continue
            text = span.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            spans.append(ObligationSpan(sentence_id=sentence_id, text=text))
    return spans


def hypothesis_for_span(span_text: str) -> str:
    """Build the fixed hypothesis sentence for one obligation span."""

    cleaned = span_text.strip()
    if cleaned.endswith("."):
        cleaned = cleaned[:-1].rstrip()
    hypothesis = f"{_HYPOTHESIS_PREFIX}{cleaned}."
    return hypothesis[:_MAX_HYPOTHESIS_LENGTH]


def build_real_pairs(
    spans: Sequence[ObligationSpan],
    index: CandidateEvidenceIndex,
    retriever: EvidenceRetriever,
    *,
    top_k: int = DEFAULT_TOP_K,
    max_pairs: int = DEFAULT_MAX_PAIRS,
) -> list[dict[str, object]]:
    """Retrieve claims for each span and emit deterministic unlabeled pairs."""

    if max_pairs < 0:
        raise ValueError("max_pairs must be non-negative")

    claim_by_id = {claim.id: claim for claim in index.claims}
    pairs: list[dict[str, object]] = []

    for span in spans:
        if len(pairs) >= max_pairs:
            break
        hypothesis = hypothesis_for_span(span.text)
        hits = retriever.retrieve(hypothesis, index, top_k=top_k)
        for hit in hits:
            if len(pairs) >= max_pairs:
                break
            claim = claim_by_id.get(hit.claim_id)
            if claim is None:
                continue
            pairs.append(
                {
                    "id": f"pair-R-{len(pairs) + 1:04d}",
                    "hypothesis": hypothesis,
                    "evidence": claim.statement,
                    "claim_id": claim.id,
                    "corpus": claim.corpus,
                    "origin": {
                        "sentence_id": span.sentence_id,
                        "span_text": span.text,
                    },
                }
            )
    return pairs


def build_synth_tasks(
    spans: Sequence[ObligationSpan],
    *,
    max_tasks: int = DEFAULT_MAX_TASKS,
) -> list[dict[str, object]]:
    """Emit teacher tasks by cycling the span pool and the five target statuses."""

    if max_tasks < 0:
        raise ValueError("max_tasks must be non-negative")
    if not spans:
        return []

    tasks: list[dict[str, object]] = []
    for index in range(max_tasks):
        span = spans[index % len(spans)]
        tasks.append(
            {
                "id": f"pair-S-{index + 1:04d}",
                "hypothesis": hypothesis_for_span(span.text),
                "target_status": STATUS_CYCLE[index % len(STATUS_CYCLE)],
            }
        )
    return tasks


def load_library_entries(db_path: str | Path) -> list[dict[str, object]]:
    """Read library payloads from a read-only SQLite connection."""

    connection = _connect_readonly(db_path)
    try:
        rows = connection.execute(
            "SELECT id, payload FROM library_entries ORDER BY id"
        ).fetchall()
    finally:
        connection.close()

    entries: list[dict[str, object]] = []
    for row in rows:
        payload = _parse_json_value(row["payload"])
        entries.append(
            {
                "id": row["id"],
                "kind": "library",
                "payload": [] if payload is None else payload,
            }
        )
    return entries


def load_latest_cv_wire(db_path: str | Path) -> tuple[object | None, str]:
    """Return the most recent CV wire object plus a description of its shape."""

    connection = _connect_readonly(db_path)
    try:
        columns = [
            str(row["name"])
            for row in connection.execute("PRAGMA table_info(cvs)").fetchall()
        ]
        if not columns:
            return None, "cvs table is missing"

        order_column = (
            "updated_at"
            if "updated_at" in columns
            else "created_at"
            if "created_at" in columns
            else "rowid"
        )
        selected = next(
            (column for column in _DB_COLUMN_CANDIDATES if column in columns),
            None,
        )
        if selected is None:
            return None, f"cvs columns are {columns!r}; no payload-like column found"

        row = connection.execute(
            f"SELECT {selected} FROM cvs ORDER BY {order_column} DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None, f"cvs has no rows; inspected columns {columns!r}"

        raw = _parse_json_value(row[selected])
        if selected == "sections" and not isinstance(raw, Mapping):
            sections = raw if isinstance(raw, list) else []
            return (
                {"sections": sections},
                "cvs table has no payload column; used the sections JSON column "
                "directly as the CV wire 'sections' list",
            )
        cv, shape = _unwrap_cv_payload(raw)
        return cv, f"cvs.{selected}: {shape}"
    finally:
        connection.close()


def merge_indexes(
    document: CandidateEvidenceIndex,
    library: CandidateEvidenceIndex,
) -> CandidateEvidenceIndex:
    """Merge document and library indexes with the documented combined hash."""

    from app.scanner.engine.contracts import CandidateEvidenceIndex

    combined_hash = hashlib.sha256(
        f"{document.library_hash}:{library.library_hash}".encode("utf-8")
    ).hexdigest()
    return CandidateEvidenceIndex(
        library_hash=combined_hash,
        sources=[*document.sources, *library.sources],
        claims=[*document.claims, *library.claims],
    )


def build_retriever(
    settings: Settings,
) -> tuple[EvidenceRetriever, str, str | None]:
    """Return a HybridRetriever, its backend label, and an optional warning."""

    from app.scanner.engine.embeddings import configured_embedding_fn
    from app.scanner.engine.retrieval import HybridRetriever

    embedding_fn = configured_embedding_fn(settings)
    warning: str | None = None
    backend = "bm25-only"

    if embedding_fn is not None:
        try:
            embedding_fn.embed(["aergia scanner2 embedding probe"])
        except Exception as exc:  # pragma: no cover - depends on local weights
            warning = f"embedding_unavailable:{type(exc).__name__}: {exc}"
            embedding_fn = None
        else:
            backend = "bge-small"

    retriever = HybridRetriever(
        embedding_fn,
        bm25_weight=settings.scanner2_bm25_weight,
        embedding_weight=settings.scanner2_embedding_weight,
    )
    return retriever, backend, warning


def build_index_from_db(
    db_path: str | Path,
) -> tuple[CandidateEvidenceIndex, int, int, str, list[str]]:
    """Build the merged document + library index and its shape metadata."""

    from app.scanner.engine.evidence_index import build_evidence_index
    from app.scanner.engine.matcher import document_index

    entries = load_library_entries(db_path)
    library_result = build_evidence_index(entries)
    cv, cv_shape = load_latest_cv_wire(db_path)
    document = document_index(cv if cv is not None else {"sections": []})
    merged = merge_indexes(document, library_result.index)
    return (
        merged,
        len(document.claims),
        len(library_result.index.claims),
        cv_shape,
        list(library_result.warnings),
    )


def real_envelope(pairs: Sequence[Mapping[str, object]]) -> dict[str, object]:
    return {
        "version": CORPUS_VERSION,
        "kind": REAL_KIND,
        "source": REAL_SOURCE,
        "count": len(pairs),
        "items": list(pairs),
    }


def synth_envelope(tasks: Sequence[Mapping[str, object]]) -> dict[str, object]:
    return {
        "version": CORPUS_VERSION,
        "kind": SYNTH_KIND,
        "source": SYNTH_SOURCE,
        "count": len(tasks),
        "items": list(tasks),
    }


def write_json(path: str | Path, payload: object) -> None:
    """Write UTF-8 JSON and create parent directories."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _read_json(path: str | Path) -> object:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _parse_json_value(value: object) -> object | None:
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return value


def _connect_readonly(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"database not found: {path}")
    connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _unwrap_cv_payload(raw: object) -> tuple[object | None, str]:
    if isinstance(raw, Mapping):
        if "sections" in raw:
            return raw, "payload is a CV wire object with a sections key"
        for key in _DB_COLUMN_CANDIDATES:
            nested = raw.get(key)
            if isinstance(nested, Mapping) and "sections" in nested:
                return nested, f"payload nests the CV wire object under {key!r}"
            if isinstance(nested, Sequence) and not isinstance(
                nested, (str, bytes, bytearray)
            ):
                return (
                    {"sections": list(nested)},
                    f"payload nests the CV sections list under {key!r}",
                )
        return raw, "payload is a mapping without a sections key; passed through"
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray)):
        return {"sections": list(raw)}, "payload is a bare CV sections list"
    if raw is None:
        return None, "payload is missing or is not valid JSON"
    return None, f"payload has unsupported type {type(raw).__name__}"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="build-adjudication-pairs",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--real", action="store_true", help="build real-evidence pairs")
    parser.add_argument(
        "--synthetic-tasks",
        action="store_true",
        help="emit synthesized-evidence teacher tasks",
    )
    parser.add_argument(
        "--labels",
        default=DEFAULT_LABELS,
        help=f"labeled obligation corpus (default: {DEFAULT_LABELS})",
    )
    parser.add_argument(
        "--db",
        default=DEFAULT_DB,
        help=f"read-only SQLite database (default: {DEFAULT_DB})",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT,
        help=f"real pairs output (default: {DEFAULT_OUT})",
    )
    parser.add_argument(
        "--tasks-out",
        default=DEFAULT_TASKS_OUT,
        help=f"synthetic tasks output (default: {DEFAULT_TASKS_OUT})",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=DEFAULT_TOP_K,
        help=f"claims retrieved per span (default: {DEFAULT_TOP_K})",
    )
    parser.add_argument(
        "--max-pairs",
        type=int,
        default=DEFAULT_MAX_PAIRS,
        help=f"maximum real pairs (default: {DEFAULT_MAX_PAIRS})",
    )
    parser.add_argument(
        "--max-tasks",
        type=int,
        default=DEFAULT_MAX_TASKS,
        help=f"maximum synthetic tasks (default: {DEFAULT_MAX_TASKS})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)

    if not args.real and not args.synthetic_tasks:
        parser.error("at least one of --real or --synthetic-tasks is required")
    if args.max_pairs < 0:
        parser.error("--max-pairs must be non-negative")
    if args.max_tasks < 0:
        parser.error("--max-tasks must be non-negative")
    if args.top_k < 1:
        parser.error("--top-k must be at least 1")

    spans = load_obligation_spans(args.labels)

    if args.real:
        if str(Path(__file__).resolve().parents[1]) not in sys.path:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from app.config import Settings

        settings = Settings()
        index, document_claims, library_claims, cv_shape, index_warnings = (
            build_index_from_db(args.db)
        )
        retriever, backend, warning = build_retriever(settings)
        pairs = build_real_pairs(
            spans,
            index,
            retriever,
            top_k=args.top_k,
            max_pairs=args.max_pairs,
        )
        write_json(args.out, real_envelope(pairs))
        summary: dict[str, object] = {
            "pairs": len(pairs),
            "document_claims": document_claims,
            "library_claims": library_claims,
            "embedding_backend": backend,
            "cv_payload_shape": cv_shape,
        }
        warnings = [*index_warnings]
        if warning is not None:
            warnings.append(warning)
        if warnings:
            summary["warnings"] = warnings
        print(summary)

    if args.synthetic_tasks:
        tasks = build_synth_tasks(spans, max_tasks=args.max_tasks)
        write_json(args.tasks_out, synth_envelope(tasks))
        print(
            {
                "tasks": len(tasks),
                "spans": len(spans),
                "statuses": list(STATUS_CYCLE),
            }
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
