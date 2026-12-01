"""Run a live scanner2 scan against an application and its linked CV.

The database is opened read-only. Model loading happens only through the
production runtime; this CLI writes no files and never touches model weights.

Usage, from ``api/``:

    .venv/bin/python scripts/scanner_live_scan.py
    .venv/bin/python scripts/scanner_live_scan.py --application-id <id> --library
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

_API_ROOT = Path(__file__).resolve().parents[1]
if str(_API_ROOT) not in sys.path:
    sys.path.insert(0, str(_API_ROOT))

from app.config import Settings  # noqa: E402
from app.scanner.requirements import ExamplesExpression, RequirementLeaf  # noqa: E402
from app.scanner.engine.pipeline import PipelineResult  # noqa: E402
from app.scanner.engine.runtime import build_scanner2_pipeline  # noqa: E402
from scripts.build_adjudication_pairs import (  # noqa: E402
    _connect_readonly,
    _parse_json_value,
    _unwrap_cv_payload,
    load_library_entries,
)

DEFAULT_DB = "data/aergia.db"
DEFAULT_MAX_PRINT = 12
_APPLICATION_COLUMNS = "id, job_description, cv_id"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scanner-live-scan",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--db",
        default=DEFAULT_DB,
        help=f"read-only SQLite database (default: {DEFAULT_DB})",
    )
    parser.add_argument(
        "--application-id",
        default=None,
        help="application to scan (default: newest with a job_description)",
    )
    parser.add_argument("--device", default="cpu", help="torch device (default: cpu)")
    parser.add_argument(
        "--library",
        action="store_true",
        help="include library_entries as evidence",
    )
    parser.add_argument(
        "--max-print",
        type=int,
        default=DEFAULT_MAX_PRINT,
        help=f"requirements to print (default: {DEFAULT_MAX_PRINT}; negative prints all)",
    )
    return parser


def _load_application(
    connection: sqlite3.Connection, application_id: str | None
) -> sqlite3.Row | None:
    if application_id is not None:
        return connection.execute(
            f"SELECT {_APPLICATION_COLUMNS} FROM applications WHERE id = ?",
            (application_id,),
        ).fetchone()
    return connection.execute(
        f"SELECT {_APPLICATION_COLUMNS} FROM applications "
        "WHERE job_description IS NOT NULL AND TRIM(job_description) <> '' "
        "ORDER BY created_at DESC LIMIT 1"
    ).fetchone()


def _load_cv(connection: sqlite3.Connection, cv_id: object) -> object:
    if cv_id is None or str(cv_id).strip() == "":
        return {"sections": []}
    row = connection.execute(
        "SELECT sections FROM cvs WHERE id = ?", (str(cv_id),)
    ).fetchone()
    if row is None:
        return {"sections": []}
    cv, _shape = _unwrap_cv_payload(_parse_json_value(row["sections"]))
    return cv if cv is not None else {"sections": []}


def _first_leaf(node: object) -> RequirementLeaf | None:
    if isinstance(node, RequirementLeaf):
        return node
    if isinstance(node, ExamplesExpression):
        return _first_leaf(node.subject)
    for child in getattr(node, "children", ()) or ():
        return _first_leaf(child)
    return None


def _format_report(
    *,
    application_id: str,
    result: PipelineResult,
    elapsed_seconds: float,
    max_print: int,
) -> str:
    extraction = result.extraction
    statuses = {
        evaluation.requirement_id: evaluation.status.value
        for evaluation in result.semantic.requirements
    }
    lines = [
        f"application: {application_id}",
        f"extraction: status={extraction.status} "
        f"requirements={len(extraction.requirements)} warnings={len(result.warnings)}",
        "requirements:",
    ]

    shown = extraction.requirements if max_print < 0 else extraction.requirements[:max_print]
    for requirement in shown:
        leaf = _first_leaf(requirement.expression)
        concept = leaf.concept.name if leaf is not None else "-"
        lines.append(
            f"  {requirement.id} {requirement.importance.value} "
            f"{requirement.family.value} {statuses.get(requirement.id, '-')} {concept}"
        )
    hidden = len(extraction.requirements) - len(shown)
    if hidden > 0:
        lines.append(f"  ... (+{hidden} more)")

    summary = result.semantic.summary
    if summary is None:
        lines.append(f"semantic: status={result.semantic.status.value} summary=none")
    else:
        job_fit = "None" if summary.job_fit is None else f"{summary.job_fit:.4f}"
        lines.append(
            f"semantic: status={summary.status.value} job_fit={job_fit} "
            f"scorable_fraction={summary.scorable_fraction:.4f}"
        )
        lines.append(
            f"  supported={summary.supported_count} partial={summary.partial_count} "
            f"not_evidenced={summary.not_evidenced_count} "
            f"conflicting={summary.conflicting_count} "
            f"unverifiable={summary.unverifiable_count}"
        )

    lines.append(f"evidence: {len(result.semantic.evidence)}")
    lines.append(f"elapsed_seconds: {elapsed_seconds:.3f}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    try:
        connection = _connect_readonly(args.db)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    try:
        row = _load_application(connection, args.application_id)
        if row is None:
            target = args.application_id or "an application with a job_description"
            print(f"no application found for {target}", file=sys.stderr)
            return 1
        application_id = str(row["id"])
        job_description = row["job_description"] or ""
        cv = _load_cv(connection, row["cv_id"])
        library_entries: list[dict[str, Any]] = (
            load_library_entries(args.db) if args.library else []
        )
    finally:
        connection.close()

    pipeline = build_scanner2_pipeline(Settings(), device=args.device)
    started = time.perf_counter()
    result = pipeline.scan(
        job_description, cv, library_entries=library_entries or None
    )
    elapsed_seconds = time.perf_counter() - started

    print(
        _format_report(
            application_id=application_id,
            result=result,
            elapsed_seconds=elapsed_seconds,
            max_print=args.max_print,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
