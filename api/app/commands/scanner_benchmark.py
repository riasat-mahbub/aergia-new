"""Run the synthetic scanner evidence-matching benchmark."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from app.scanner.benchmark import (
    DEFAULT_CORPUS,
    existing_scanner_assessor,
    format_benchmark_report,
    judge_assessor,
    lexical_overlap_assessor,
    load_assessor,
    load_cases,
    run_benchmark,
)

_DEFAULT_NLI_MODEL = "cross-encoder/nli-deberta-v3-small"
_DEFAULT_NLI_REVISION = "fa2804872c3b4bd748f38c0185cc85775361e735"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scanner-benchmark",
        description="Evaluate status, abstention, and cited evidence on synthetic scanner cases.",
    )
    parser.add_argument(
        "--backend",
        choices=("scanner", "lexical", "nli", "local-json", "plugin"),
        default="scanner",
        help="Deterministic production scanner, lexical comparison, local NLI, local JSON, or plugin.",
    )
    parser.add_argument(
        "--assessor",
        help="Plugin callable in package.module:callable form; required with --backend plugin.",
    )
    parser.add_argument(
        "--max-seconds-per-case",
        type=float,
        default=30.0,
        help="Stop starting new judge calls after this per-case budget (default: 30).",
    )
    parser.add_argument(
        "--nli-model",
        default=_DEFAULT_NLI_MODEL,
        help="Local-only Hugging Face model id for --backend nli.",
    )
    parser.add_argument(
        "--nli-revision",
        default=_DEFAULT_NLI_REVISION,
        help="Immutable 40-character model revision for --backend nli.",
    )
    parser.add_argument("--nli-threshold", type=float, default=0.9)
    parser.add_argument(
        "--model-cache",
        type=Path,
        help="Optional offline Hugging Face cache path; otherwise use the standard cache.",
    )
    parser.add_argument(
        "--local-json-endpoint",
        default="http://127.0.0.1:11434",
        help="Numeric loopback Ollama origin for --backend local-json.",
    )
    parser.add_argument("--local-json-model", help="Installed model name for --backend local-json.")
    parser.add_argument("--local-json-digest", help="Expected installed SHA256 digest for --backend local-json.")
    parser.add_argument("--judge-timeout", type=float, default=10.0)
    parser.add_argument(
        "--json-output",
        type=Path,
        help="Write the aggregate report to this path; report output omits CV/JD text.",
    )
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="Print only the aggregate JSON report to stdout.",
    )
    return parser


def _select_assessor(args: argparse.Namespace) -> tuple[Any, str]:
    if args.max_seconds_per_case <= 0:
        raise ValueError("--max-seconds-per-case must be positive")
    if args.backend == "scanner":
        if args.assessor:
            raise ValueError("--assessor is only valid with --backend plugin")
        return existing_scanner_assessor, "existing-scanner"
    if args.backend == "lexical":
        if args.assessor:
            raise ValueError("--assessor is only valid with --backend plugin")
        return lexical_overlap_assessor, "lexical-token-overlap"
    if args.backend == "plugin":
        if not args.assessor:
            raise ValueError("--backend plugin requires --assessor package.module:callable")
        return load_assessor(args.assessor), args.assessor

    from app.scanner.semantic_evidence import LocalJSONJudge, LocalNLIJudge

    if args.backend == "nli":
        # The judge uses local_files_only. These settings also prevent optional
        # Transformers/Hugging Face helpers from trying to fetch metadata.
        if args.model_cache is not None:
            os.environ["HF_HUB_CACHE"] = str(args.model_cache)
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        judge = LocalNLIJudge(args.nli_model, args.nli_revision, threshold=args.nli_threshold)
        return judge_assessor(judge, max_seconds_per_case=args.max_seconds_per_case), (
            f"local-nli:{args.nli_model}@{args.nli_revision[:12]}:threshold={args.nli_threshold}"
        )

    if not args.local_json_model or not args.local_json_digest:
        raise ValueError("--backend local-json requires --local-json-model and --local-json-digest")
    judge = LocalJSONJudge(
        args.local_json_endpoint,
        args.local_json_model,
        args.local_json_digest,
        timeout=args.judge_timeout,
    )
    return judge_assessor(judge, max_seconds_per_case=args.max_seconds_per_case), (
        f"local-json:{args.local_json_model}:{args.local_json_digest[:12]}"
    )


def run_from_args(args: argparse.Namespace) -> dict[str, Any]:
    assessor, assessor_name = _select_assessor(args)
    cases = load_cases(DEFAULT_CORPUS)
    return run_benchmark(cases, assessor, assessor_name=assessor_name)


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        report = run_from_args(args)
    except (ImportError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    serialized = json.dumps(report, indent=2, sort_keys=True)
    if args.json_output is not None:
        args.json_output.write_text(serialized + "\n", encoding="utf-8")
    if args.json_only:
        print(serialized)
    else:
        print(format_benchmark_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
